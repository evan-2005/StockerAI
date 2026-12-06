import json
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from openai import OpenAI

from backend.openai_review import OpenAIReviewModel
from backend.stock_review import StockReviewSimulator


class ModelBackedStockReviewTests(unittest.TestCase):
    def test_both_arms_review_visible_inputs_using_the_same_model_and_prompt(self):
        requests = []

        def respond(request):
            body = json.loads(request.content)
            requests.append(body)
            if "json" not in json.dumps(body["input"]).lower():
                return httpx.Response(400, json={"error": {
                    "message": "Input messages must mention JSON for json_object mode.",
                    "type": "invalid_request_error", "param": "input"}})
            message = {"id": "msg_1", "type": "message", "role": "assistant",
                       "status": "completed", "content": [{"type": "output_text", "annotations": [],
                       "text": json.dumps({"records": [], "cited_records": [], "question": None})}]}
            return httpx.Response(200, json={"id": "resp_1", "object": "response", "created_at": 1,
                                  "model": body["model"], "status": "completed", "output": [message],
                                  "parallel_tool_calls": False, "tool_choice": "none", "tools": []})

        with TemporaryDirectory() as folder, httpx.Client(transport=httpx.MockTransport(respond)) as http:
            model = OpenAIReviewModel("fixture-model", client=OpenAI(api_key="fixture", http_client=http))
            for arm in ("control", "context"):
                simulator = StockReviewSimulator(
                    sku="A", first_day=date(2026, 12, 1), initial_stock=10, authorized_units=0,
                    supplier=lambda day, sku, units: units, holding_cost_per_unit_day=Decimal(".05"),
                    order_fixed_cost=Decimal(3), arm=arm, model=model, run_id=arm,
                    record_path=Path(folder) / "records.sqlite",
                )
                review = simulator.run_day(demand=703)
                self.assertEqual(review.units_sold, 10)

        self.assertGreaterEqual(len(requests), 2)
        self.assertEqual({r["model"] for r in requests}, {"fixture-model"})
        self.assertEqual(len({r["input"][0]["content"] for r in requests}), 1)
        for request in requests:
            self.assertFalse(request["store"])
            self.assertEqual([m["role"] for m in request["input"]], ["developer", "user"])
            self.assertNotIn("703", request["input"][1]["content"])
            self.assertNotIn("previous_response_id", request)
