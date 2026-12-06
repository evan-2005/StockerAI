"""Discover demand rules in a run and test their predictions alongside the usual estimate's."""

from dataclasses import asdict, dataclass, field
from datetime import date
from fractions import Fraction
from math import ceil
from statistics import median


def exact_sales(days):
    return [row["units_sold"] if row["demand_type"] == "exact" else None for row in days]


def elapsed(first, last):
    return (date.fromisoformat(last["day"]) - date.fromisoformat(first["day"])).days


@dataclass(frozen=True)
class Rule:
    method: str
    period: int | None = None
    slope: Fraction = Fraction(0)
    sequence: tuple[int, ...] = ()
    outcome: int = 0

    @property
    def claim(self):
        if self.method == "cycle":
            return f"Sales follow a {self.period}-day cycle."
        if self.method == "trend":
            direction = "rise" if self.slope > 0 else "fall"
            return f"Sales {direction} by {float(abs(self.slope)):g} units per day."
        sequence = " then ".join(map(str, self.sequence))
        return f"After daily sales of {sequence}, expect {self.outcome} units the next day."

    def predict(self, days, growth):
        if self.method == "sequence":
            recent = days[-len(self.sequence):]
            if tuple(exact_sales(recent)) == self.sequence:
                return self.outcome, recent
        elif self.method == "trend":
            exact = [r for r in days if r["demand_type"] == "exact"][-3:]
            if len(exact) == 3 and all(daily_change(a, b) == self.slope for a, b in zip(exact, exact[1:])):
                ahead = elapsed(exact[-1], days[-1]) + 1
                if ahead <= elapsed(exact[0], exact[-1]) + 1:
                    return max(0, ceil(exact[-1]["units_sold"] + ahead * self.slope)), exact
        else:
            latest = days[-self.period]
            if latest["demand_type"] == "exact":
                return latest["units_sold"], [latest]
            if latest["demand_type"] == "lower_bound":
                sample = [latest]
                if len(days) >= 2 * self.period and days[-2 * self.period]["demand_type"] != "unknown":
                    sample.insert(0, days[-2 * self.period])
                units = max(ceil(Fraction(r["units_sold"] * (100 + growth), 100))
                            if r["demand_type"] == "lower_bound" else r["units_sold"] for r in sample)
                return units, sample


def daily_change(first, last):
    return Fraction(last["units_sold"] - first["units_sold"], elapsed(first, last))


def sequence_rule(days):
    """Find the shortest observed sales sequence that distinguishes today's outcome."""
    sales = exact_sales(days)
    target = sales[-1]
    if target is None or len(sales) < 3 or sales[-2] == target:
        return
    # Candidate outcome dates with a comparable preceding sequence. Extend the
    # sequence only when the shorter condition admits conflicting observations.
    matches = list(range(1, len(days) - 1))
    for length in range(1, len(days)):
        value = sales[-1-length]
        if value is None:
            return
        matches = [i for i in matches if i >= length and sales[i-length] == value]
        support = next((i for i in matches if sales[i] == target), None)
        if support is None:
            return
        if all(sales[i] == target or (sales[i] is None and days[i]["units_sold"] <= target) for i in matches):
            rule = Rule("sequence", sequence=tuple(sales[-1-length:-1]), outcome=target)
            first_match = range(support - length, support + 1)
            latest_match = range(len(days) - length - 1, len(days))
            return rule, [days[i] for i in sorted(set(first_match).union(latest_match))]


def discover(days):
    today = days[-1]
    exact = [r for r in days if r["demand_type"] == "exact"]
    if len(exact) >= 3 and exact[-1] is today:
        first, middle, last = exact[-3:]
        slope = daily_change(middle, last)
        if slope and slope == daily_change(first, middle):
            yield Rule("trend", slope=slope), exact[-3:]

    # Distances between distinct excursions suggest periods. Quiet days and
    # all-day unavailability alone cannot seed a recurrence.
    if exact:
        level = median(r["units_sold"] for r in exact)
        def side(row):
            if row["demand_type"] != "unknown" and row["units_sold"] > level:
                return 1
            if row["demand_type"] == "exact":
                return -1 if row["units_sold"] < level else 0
            return None
        direction = side(today)
        if direction and len(days) > 1 and side(days[-2]) not in (direction, None):
            for i in range(len(days) - 2, -1, -1):
                if side(days[i]) == direction and (i == 0 or side(days[i-1]) not in (direction, None)):
                    yield Rule("cycle", period=elapsed(days[i], today)), [days[i], today]
                    break
    sequence = sequence_rule(days)
    if sequence:
        yield sequence


@dataclass(frozen=True)
class Check:
    day: str
    exact: bool
    sold: int
    pattern: int
    usual: int

    def error(self, estimate):
        miss = self.sold - estimate
        return abs(miss) if self.exact else max(0, miss)


@dataclass
class Trial:
    origins: list
    scores: list = field(default_factory=list)


class AdaptiveDemand:
    def __init__(self):
        self.days = []
        self.trials = {}
        self.predictions = {}
        self.usual = 0

    def review(self, observation, usual, growth_percent):
        row = {key: observation[key] for key in ("day", "units_sold", "demand_type")}
        if row["demand_type"] != "unknown":
            for rule, units in self.predictions.items():
                check = Check(row["day"], row["demand_type"] == "exact", row["units_sold"], units, self.usual)
                self.trials[rule].scores.append(check)

        self.days.append(row)
        for rule, origins in discover(self.days):
            self.trials.setdefault(rule, Trial(origins))
        self.usual = ceil(usual or 0)
        self.predictions = {}
        best_rank = None
        best = None
        for rule, trial in self.trials.items():
            prediction = rule.predict(self.days, growth_percent)
            if prediction is None:
                continue
            units, evidence = prediction
            self.predictions[rule] = units
            # Judge sparse sequence rules on their latest matching predictions.
            # For a cycle include at least one full period of recent predictions.
            scores = trial.scores[-max(7, rule.period or 0):]
            pattern_error = sum(s.error(s.pattern) for s in scores)
            usual_error = sum(s.error(s.usual) for s in scores)
            gain = usual_error - pattern_error
            adopted = len(scores) >= 3 and sum(s.exact for s in scores) >= 2 and gain > 0
            rank = (adopted, Fraction(gain, len(scores) or 1), len(scores))
            if best_rank is None or rank > best_rank:
                best_rank = rank
                best = {"method": rule.method, "period": rule.period, "sequence": list(rule.sequence),
                        "claim": rule.claim, "proposedOn": trial.origins[-1]["day"],
                        "origins": [r["day"] for r in trial.origins], "adopted": adopted,
                        "firstChecked": scores[0].day if scores else None,
                        "lastChecked": scores[-1].day if scores else None,
                        "patternError": pattern_error, "usualError": usual_error,
                        "gain": gain, "checks": len(scores), "evidence": evidence,
                        "units": units, "usualUnits": self.usual, "comparisons": [asdict(s) for s in scores]}
        return best
