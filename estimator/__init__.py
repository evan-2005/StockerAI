"""Seller-visible demand estimation for one SKU at a time."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction


@dataclass(frozen=True)
class SalesDay:
    day: date
    units_sold: int
    available_all_day: bool
    reliable: bool = True


@dataclass(frozen=True)
class DemandEstimate:
    daily_mean: Fraction | None
    observed_range: tuple[int, int] | None
    sample_count: int

    def expected_units(self, *, campaign: bool, lift: Fraction | None) -> Fraction | None:
        """With unknown lift, use the ordinary-day estimate."""
        if self.daily_mean is None or not campaign or lift is None:
            return self.daily_mean
        return self.daily_mean * lift


def estimate(history: Sequence[SalesDay], day: date, campaigns: Collection[date], *,
             retained_dates: Collection[date] = ()) -> DemandEstimate:
    """Use completed days in the 14-day window or explicitly retained as applicable."""
    start = day - timedelta(days=14)
    sales = [
        obs.units_sold for obs in history
        if obs.day < day and (obs.day >= start or obs.day in retained_dates) and obs.day not in campaigns
        and obs.available_all_day and obs.reliable
    ]
    if not sales:
        return DemandEstimate(None, None, 0)
    observed_range = (min(sales), max(sales)) if len(sales) >= 2 else None
    return DemandEstimate(Fraction(sum(sales), len(sales)), observed_range, len(sales))


def learn_campaign_lift(
    history: Sequence[SalesDay], day: date, campaigns: Collection[date]
) -> Fraction | None:
    """Use the latest usable campaign and its contemporaneous ordinary-day estimate."""
    candidates = (obs for obs in history if obs.day < day and obs.day in campaigns
                  and obs.available_all_day and obs.reliable)
    for obs in sorted(candidates, key=lambda item: item.day, reverse=True):
        baseline = estimate(history, obs.day, campaigns).daily_mean
        if baseline is not None and baseline > 0:
            return obs.units_sold / baseline
    return None
