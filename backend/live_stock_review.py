"""One opt-in Responses generation per arm on the same closing stock review."""

import argparse
import json
import logging
import os
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from openai import APIConnectionError, APIStatusError, OpenAI, OpenAIError

from backend.ilmu_review import IlmuReviewModel, DEFAULT_BASE_URL, parse_proposal
from backend.seller_review import SellerAnswer
from backend.stock_review import StockReviewSimulator


class LiveReviewError(RuntimeError):
    """A diagnostic safe to print to the operator."""


def review_arm(arm, model, record_path, result):
    simulator = StockReviewSimulator(
        sku="A", first_day=date(2026, 12, 1), initial_stock=10, authorized_units=0,
        supplier=lambda day, sku, units: units, unit_margin=Decimal("4.00"),
        holding_cost_per_unit_day=Decimal(".05"), order_fixed_cost=Decimal("3"),
        arm=arm, record_path=record_path, history_days=0,
    )
    # Both arms receive the same dated statement in an offline setup review.
    simulator.run_day(demand=0, seller_notice=SellerAnswer("standing_moq", 12))

    def generate(prompt, context):
        if result:
            raise LiveReviewError("The fixture requested a second generation for this arm.")
        # A short proposal must fit alongside reasoning in the smoke test's output budget.
        response = model.request(prompt, context, max_output_tokens=1024)
        result.update(response_status="completed", response_id=response.id, response_model=response.model)
        usage = response.usage
        if usage is not None:
            result["api_usage"] = {
                "input_tokens": usage.prompt_tokens,
                "output_tokens": usage.completion_tokens,
                "total_tokens": usage.total_tokens,
            }
        if not response.choices:
            raise LiveReviewError("Generation was incomplete. Check the response status and model output limit.")
        if response.choices[0].finish_reason not in (None, "stop"):
            raise LiveReviewError(
                f"Generation was incomplete (finish_reason={response.choices[0].finish_reason}). "
                "Check the response status and model output limit.")
        usage = result.get("api_usage", {})
        if (not response.id or not response.model
                or not all(type(usage.get(k)) is int and usage[k] >= 0
                           for k in ("input_tokens", "output_tokens", "total_tokens"))):
            raise LiveReviewError("The response lacks its ID, model or API-reported token counts.")
        try:
            proposal = parse_proposal(response)
        except json.JSONDecodeError:
            raise LiveReviewError("The model did not return a completed JSON proposal.") from None
        except ValueError as exc:
            raise LiveReviewError(str(exc)) from None
        result["proposal"] = proposal
        return proposal

    simulator.model = generate
    review = simulator.run_day(demand=713)
    profit = review.units_sold * simulator.unit_margin - review.holding_cost - review.restock_fee
    result["simulated_seller_profit_rm"] = str(profit)
    if review.discarded_proposals:
        result["proposal_status"] = "rejected"
        raise LiveReviewError("The stock review discarded a proposal. " + " ".join(review.discarded_proposals))
    result.update(status="completed", proposal_status="accepted")


def failure_hint(exc):
    if isinstance(exc, LiveReviewError):
        return str(exc)
    if isinstance(exc, APIStatusError):
        if exc.status_code == 401:
            return "Check the project's ILMU_API_KEY in this Terminal."
        if exc.status_code in (403, 404) or exc.code == "model_not_found":
            return "Check model access and the ILMU model ID for this project."
        if exc.status_code == 400:
            return "ILMU API returned HTTP 400. Check the request parameters for the selected model."
        if exc.status_code == 429:
            if exc.code == "insufficient_quota":
                return "Check the project's credit balance and quota."
            return "The API rate limit was reached. Check the project's limits."
        return f"ILMU API returned HTTP {exc.status_code}. Check the project's model and API status."
    if isinstance(exc, APIConnectionError):
        return "Check the connection to api.ilmu.ai and the API status."
    return "The API request could not be completed. Check the SDK and project settings."


def main(argv=None, *, http_client=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=None,
                        help="ILMU model ID (defaults to ILMU_MODEL env var, then ilmu-glm-5.3-flash)")
    args = parser.parse_args(argv)
    key = os.environ.get("ILMU_API_KEY")
    if not key:
        print("Export the project's ILMU_API_KEY in this Terminal.", file=sys.stderr)
        return 1
    # The SDK's debug logs can include the body of an authentication error.
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    report = {"source": "ilmu_chat_completions", "requested_model": args.model or "default", "arms": {}}
    with (OpenAI(api_key=key, base_url=os.environ.get("ILMU_API_BASE_URL", DEFAULT_BASE_URL),
                 max_retries=0, http_client=http_client) as client,
          TemporaryDirectory() as folder):
        model = IlmuReviewModel(args.model, client=client)
        for arm in ("control", "context"):
            result = report["arms"][arm] = {}
            try:
                review_arm(arm, model, Path(folder) / "records.sqlite", result)
            except (LiveReviewError, OpenAIError) as exc:
                hint = failure_hint(exc)
                result.update(status="failed", failure_hint=hint)
                if isinstance(exc, APIStatusError):
                    result["http_status"] = exc.status_code
                    if exc.code in ("invalid_api_key", "permission_denied", "model_not_found", "insufficient_quota",
                                    "rate_limit_exceeded", "unsupported_parameter", "unsupported_value",
                                    "invalid_value", "invalid_request_error", "context_length_exceeded"):
                        result["api_error_code"] = exc.code
                print(f"{arm} review failed. {hint}", file=sys.stderr)
                if result.get("proposal_status") == "rejected":
                    continue
                result["proposal_status"] = "not_reviewed"
                break
    completed = all(r["status"] == "completed" for r in report["arms"].values())
    report["status"] = "completed" if completed else "failed"
    print(json.dumps(report, indent=2).replace(key, "[redacted]"))
    return 0 if completed else 1


if __name__ == "__main__":
    raise SystemExit(main())
