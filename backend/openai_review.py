"""OpenAI Responses adapter for the shared daily review proposal interface."""

import json

from openai import OpenAI
from openai.types.responses import Response

from backend.review_model import validate_proposal


class OpenAIReviewModel:
    def __init__(self, model: str, *, client: OpenAI | None = None):
        self.model = model
        self.client = client if client is not None else OpenAI()

    def request(self, prompt: str, context: dict, *, max_output_tokens: int | None = None,
                reasoning_effort: str | None = None, service_tier: str | None = None) -> Response:
        options = {} if max_output_tokens is None else {"max_output_tokens": max_output_tokens}
        if reasoning_effort is not None:
            options["reasoning"] = {"effort": reasoning_effort}
        if service_tier is not None:
            options["service_tier"] = service_tier
        return self.client.responses.create(
            model=self.model,
            input=[
                {"role": "developer", "content": prompt},
                {"role": "user", "content": json.dumps(context, allow_nan=False)},
            ],
            text={"format": {"type": "json_object"}},
            store=False,
            **options,
        )

    def __call__(self, prompt: str, context: dict) -> dict:
        return parse_proposal(self.request(prompt, context))


def parse_proposal(response: Response) -> dict:
    if response.status != "completed" or not response.output_text:
        raise ValueError("The review model did not return a completed JSON proposal.")
    return validate_proposal(json.loads(response.output_text), require_fields=True)
