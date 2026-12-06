"""ILMU API adapter for the shared daily review proposal interface."""

import json
import os

from openai import OpenAI

from backend.review_model import validate_proposal

DEFAULT_BASE_URL = "https://api.ilmu.ai/v1"
DEFAULT_MODEL = os.getenv("ILMU_MODEL", "ilmu-glm-5.3-flash")


class IlmuReviewModel:
    """Same proposal contract as OpenAIReviewModel, over ILMU's Chat Completions API."""

    def __init__(self, model: str | None = None, *, client: OpenAI | None = None):
        self.model = model or DEFAULT_MODEL
        if client is not None:
            self.client = client
        else:
            base_url = os.getenv("ILMU_API_BASE_URL", DEFAULT_BASE_URL)
            self.client = OpenAI(
                api_key=os.environ.get("ILMU_API_KEY"),
                base_url=base_url,
            )

    def request(self, prompt: str, context: dict, *, max_output_tokens: int | None = None,
                reasoning_effort: str | None = None, service_tier: str | None = None):
        options = {}
        if max_output_tokens is not None:
            options["max_tokens"] = max_output_tokens
        return self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(context, allow_nan=False)},
            ],
            response_format={"type": "json_object"},
            **options,
        )

    def __call__(self, prompt: str, context: dict) -> dict:
        return parse_proposal(self.request(prompt, context))


def parse_proposal(response) -> dict:
    content = response.choices[0].message.content if response.choices else None
    if not content:
        raise ValueError("The review model did not return a completed JSON proposal.")
    # ilmu-glm-5.3 sometimes ignores JSON mode and adds a ```json fence or trailing prose; read the first object.
    start = content.find("{")
    if start == -1:
        raise json.JSONDecodeError("No JSON object in model output", content, 0)
    proposal, _ = json.JSONDecoder().raw_decode(content, start)
    return validate_proposal(proposal, require_fields=True)
