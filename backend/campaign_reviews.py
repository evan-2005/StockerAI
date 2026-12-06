"""Connect the closing review to observations and supplier replies from the campaign simulator."""

import hashlib
import json
from datetime import date
from decimal import Decimal

from .comparison import LoggedDecision, PublicEntry
from .seller_review import SellerAnswer
from .stock_review import StockReviewSimulator
from .review_model import validate_proposal


def public_observation(observation):
    return dict(listing_stock_start=observation["opening_stock"], units_sold=observation["units_sold"],
                listing_paused=observation["listing_paused"])


class CampaignReviews:
    def __init__(self, config, seed, arm, model, folder, supplier, authorized):
        self.arm = arm
        self.model = model
        self.campaigns = tuple(map(date.fromisoformat, config["shop"]["campaigns"]))
        self.decisions = []
        self.stocks = {}
        self.view = None
        self.explicit_citations = set()
        caps = config["seller"]["supplier_cap"]
        run_id = hashlib.sha256(f"{config['id']}/{seed}/{arm}/next-day".encode()).hexdigest()

        def seller(day, sku, kind):
            return SellerAnswer("standing_cap", caps[sku]) if kind == "supplier_cap" else SellerAnswer("unknown")

        for item in config["skus"]:
            sku = item["id"]
            self.stocks[sku] = StockReviewSimulator(
                sku=sku, first_day=date.fromisoformat(config["horizon"]["start"]), initial_stock=item["initial_stock"],
                authorized_units=authorized, supplier=supplier, seller=seller, review_supplier_cap=True,
                unit_margin=Decimal(str(item["margin_per_unit"])), arm=arm, model=self.record_call,
                run_id=run_id, record_path=folder / f"{arm}.sqlite3",
                **{k: Decimal(str(v)) for k, v in config["cost_model"].items()})

    def record_call(self, prompt, context):
        if context["phase"] == "review":
            self.view = context
        output = validate_proposal(self.model(
            prompt + "\nExclude listed campaign dates from ordinary-demand Record evidence.", context))
        if context["phase"] in ("review", "demand_revision"):
            cited = output.get("cited_records", [])
            if set(cited) <= {r["ref"] for r in context["records"]}:
                self.explicit_citations.update(cited)
        return output

    def decide(self, message):
        stock = self.stocks[message["sku"]]
        if stock.day.isoformat() != message["date"]:
            raise ValueError("Review and simulator dates differ")
        self.view = None
        self.explicit_citations.clear()
        review = stock.review_close(opening_stock=message["opening"], sold=message["sold"],
                                    paused=message["paused"], campaign_dates=self.campaigns)
        # A forced marketplace pause overrides a request to reopen after a receipt.
        if review.decision.pauseListing and not message["paused"]:
            raise ValueError("The pinned simulator cannot apply a seller-initiated pause")
        if self.view is None or any(reason.startswith("Invalid model JSON") for reason in review.discarded_proposals):
            raise ValueError("Campaign review did not receive a valid model proposal")
        history = []
        for episode in self.view["episodes"]:
            observation = episode["observation"]
            history.append(PublicEntry(date=observation["day"], sku=observation["sku"], arm=self.arm,
                                       orderQty=episode["decision"]["orderQty"], **public_observation(observation)))
        records, cited = [], []
        for record in self.view["records"]:
            ref = dict(id=record["ref"].rsplit("@", 1)[0], version=record["version"])
            records.append(dict(**ref, claim=json.dumps(record["claim"], sort_keys=True)))
            if record["ref"] in self.explicit_citations and record["ref"] in review.cited_records:
                cited.append(ref)
        accepted = review.accepted_units or 0
        self.decisions.append(LoggedDecision(
            date=review.day, sku=review.sku, orderQty=accepted, proposed_order_qty=review.decision.orderQty,
            opening_receipts=review.delivered_units, requested_pause=review.decision.pauseListing, cited_records=cited,
            model_input=dict(**public_observation(self.view["observation"]), history=history, available_records=records)))
        return review.submitted_units or 0
