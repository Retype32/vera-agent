"""A checked plan put back into plain words: "number of orders, where Status is Cancelled".

A plan can pass every check and still answer a different question from the one asked:
counting orders when the person meant units, or sharing cancelled orders among
themselves. The checker cannot see that, but a person can, if told in words what was
computed. The words come from the plan that ran, never from the model.
"""

from __future__ import annotations

from typing import Any

from vera.profile import Profile

_FUNCTIONS = {"sum": "total", "avg": "average", "median": "median", "min": "smallest", "max": "largest"}
_COMPARISONS = {"eq": "is", "ne": "is not", "lt": "is under", "le": "is at most", "gt": "is over",
                "ge": "is at least", "contains": "contains", "starts_with": "starts with"}
_SIGNS = {"add": "+", "sub": "−", "mul": "×", "div": "÷"}


def plural(noun: str, count: int = 2) -> str:
    if count == 1:
        return noun
    if noun.endswith("y") and len(noun) >= 2 and noun[-2] not in "aeiou":
        return noun[:-1] + "ies"
    if noun.endswith(("s", "x", "z", "ch", "sh")):
        return noun + "es"
    return noun + "s"


def _all_of(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


class _Words:
    def __init__(self, profile: Profile) -> None:
        self.profile = profile
        #: What each name made by the plan stands for.
        self.made: dict[str, str] = {}

    def column(self, name: str) -> str:
        if name in self.made:
            return self.made[name]
        known = self.profile.column(name)
        return known.label if known and known.label else name.replace("_", " ")

    def condition(self, pred: dict[str, Any]) -> str:
        column, op, value = self.column(pred["col"]), pred["op"], pred.get("value")
        if op in ("is_null", "not_null"):
            return f"{column} is {'' if op == 'is_null' else 'not '}empty"
        if op == "between":
            return f"{column} is from {value[0]} to {value[1]}"
        if op == "in":
            return f"{column} is " + " or ".join(str(v) for v in value)
        return f"{column} {_COMPARISONS[op]} {value}"

    def conditions(self, preds: list[dict[str, Any]]) -> str:
        return _all_of([self.condition(p) for p in preds])

    def measure(self, measure: dict[str, Any], later: bool) -> str:
        column = measure.get("col")
        named = self.column(column) if column else ""
        if later and column in self.made:
            named = f"that {named}"
        if measure["fn"] == "count":
            text = f"number of {plural('result' if later else self.profile.row_label)}"
            if column:
                text += f" with a {named}"
        elif measure["fn"] == "count_distinct":
            text = f"number of different {named} values"
        else:
            size = "size of " if measure.get("abs") else ""
            text = f"{_FUNCTIONS[measure['fn']]}{' of' if later else ''} {size}{named}"
        if measure.get("filter"):
            text += f" where {self.conditions(measure['filter'])}"
        return text

    def operand(self, value: Any) -> str:
        return f"({self.column(value)})" if isinstance(value, str) else f"{value:g}"

    def step(self, step: dict[str, Any]) -> str:
        later = bool(step.get("from"))
        measures, computes, groups = (step.get(k) or [] for k in ("measures", "compute", "group_by"))
        # Conditions are on what the step reads, so they are worded before it names anything.
        where = self.conditions(step["filter"]) if step.get("filter") else ""
        made = {m["as"]: self.measure(m, later) for m in measures}
        self.made.update(made)
        shown = dict(made)
        for c in computes:
            text = f"{self.operand(c['left'])} {_SIGNS[c['op']]} {self.operand(c['right'])}"
            for side in (c["left"], c["right"]):
                if isinstance(side, str):
                    shown.pop(side, None)
            self.made[c["as"]] = shown[c["as"]] = text
        listing = not measures and not groups
        parts = []
        if listing and not (later and shown):
            parts.append("those results" if later else f"the {plural(self.profile.row_label)}")
            parts += [f"with {_all_of(list(shown.values()))}"] if shown else []
        elif shown:
            parts.append(_all_of(list(shown.values())))
        if groups:
            keys = [self.column(g) if isinstance(g, str) else f"{g['part']} of {self.column(g['col'])}" for g in groups]
            parts.append(("" if shown else "the list ") + "for each " + _all_of(keys))
            for g in groups:
                if not isinstance(g, str):
                    self.made[f"{g['col']}_{g['part']}"] = f"{g['part']} of {self.column(g['col'])}"
        if where:
            parts.insert(1, f"where {where}")
        columns = [c for c in step.get("select") or [] if c != "_row"]
        if columns:
            parts.append("showing " + _all_of([self.column(c) for c in columns]))
        orders = [f"{'highest' if o.get('dir') == 'desc' else 'lowest'} {self.column(o['by'])}"
                  for o in step.get("order_by") or []]
        limit = step.get("limit")
        if limit and len(orders) == 1:
            kept = "only the one" if limit == 1 else f"the {limit}"
            parts.append(f"keeping {kept} with the {orders[0]}")
        else:
            parts += [f"{order} first" for order in orders]
            if limit:
                parts.append("keeping only the first" + (f" {limit}" if limit > 1 else ""))
        return ", ".join(parts)


def restate(plan: dict[str, Any], profile: Profile) -> str:
    """What `plan` computes, in words. Steps the answer does not use are left out."""
    steps = {s["id"]: s for s in plan["steps"]}
    chain: list[dict[str, Any]] = []
    at = plan.get("answer") or plan["steps"][-1]["id"]
    while at in steps:
        chain.insert(0, steps[at])
        at = steps[at].get("from") or ""
    words = _Words(profile)
    return "; then ".join(words.step(s) for s in chain)


def measure_words(plan: dict[str, Any], profile: Profile) -> dict[str, str]:
    """Each figure of the answer in words, by the name the plan gave it. The plan's own names are
    a model's, so they are not used where one figure is set against another."""
    words = _Words(profile)
    for step in plan["steps"]:
        words.step(step)
    return words.made
