import json
import unittest
from types import SimpleNamespace

import httpx
from openai import OpenAI

from backend.ilmu_review import IlmuReviewModel, parse_proposal


class IlmuReviewModelTests(unittest.TestCase):
    def test_proposal_parsed_from_chat_completions_content(self):
        def respond(request):
            body = json.loads(request.content)
            self.assertEqual(body["response_format"], {"type": "json_object"})
            self.assertEqual(body["messages"][0]["role"], "system")
            message = {"role": "assistant",
                       "content": json.dumps({"records": [], "cited_records": [], "question": None})}
            return httpx.Response(200, json={"id": "chatcmpl_1", "object": "chat.completion",
                                  "created": 1, "model": body["model"],
                                  "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                                  "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})

        with httpx.Client(transport=httpx.MockTransport(respond)) as http:
            model = IlmuReviewModel("fixture-model", client=OpenAI(api_key="fixture", http_client=http))
            proposal = model("review prompt", {"day": "2026-12-01", "sku": "A"})
        self.assertEqual(proposal, {"records": [], "cited_records": [], "question": None})

    def test_proposal_parsed_despite_fence_and_trailing_prose(self):
        # Captured shapes from ilmu-glm-5.3, which does not always honour JSON mode.
        proposal = {"records": [], "cited_records": [], "question": None}
        for content in ['```json\n{\n  "records": [],\n  "cited_records": [],\n  "question": null\n}\n```\n\nThe day sold out.',
                        json.dumps(proposal) + "\n\nThe only visible day sold out, so demand is a lower bound."]:
            message = SimpleNamespace(content=content)
            response = SimpleNamespace(choices=[SimpleNamespace(message=message)])
            self.assertEqual(parse_proposal(response), proposal)

    def test_content_without_json_object_raises_decode_error(self):
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="No proposal today."))])
        with self.assertRaises(json.JSONDecodeError):
            parse_proposal(response)

    def test_empty_content_raises_value_error(self):
        def respond(request):
            message = {"role": "assistant", "content": ""}
            return httpx.Response(200, json={"id": "chatcmpl_2", "object": "chat.completion", "created": 1,
                                  "model": "fixture-model",
                                  "choices": [{"index": 0, "message": message, "finish_reason": "length"}]})

        with httpx.Client(transport=httpx.MockTransport(respond)) as http:
            model = IlmuReviewModel("fixture-model", client=OpenAI(api_key="fixture", http_client=http))
            with self.assertRaises(ValueError):
                model("review prompt", {"day": "2026-12-01", "sku": "A"})


if __name__ == "__main__":
    unittest.main()
