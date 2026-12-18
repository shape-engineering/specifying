"""Language-independent evaluation and verdicts from semantics/ (v0.7)."""

from dataclasses import dataclass
import json
from pathlib import Path


PROFILE = json.loads((Path(__file__).resolve().parents[1] / "semantics/profile.json").read_text(encoding="utf-8"))
VERSION = PROFILE["semanticsVersion"]


# Published slices retain their explicit semantics and surface-language versions.
QUOTE_VERSIONS = {
    ("0.7", "0.3"): ("0.3", "behavior-expressions/0.2"),
    ("0.8", "0.4"): ("0.4", "behavior-expressions/0.3"),
    ("0.9", "0.5"): ("0.5", "behavior-expressions/0.4"),
    ("0.10", "0.6"): ("0.6", "behavior-expressions/0.5"),
    ("0.11", "0.7"): (VERSION, "behavior-expressions/0.6"),
}


def quote_versions(spec):
    if spec.get("id") == "baggage-quote":
        return QUOTE_VERSIONS.get((spec.get("version"), spec.get("metamodelVersion")))


def require_profile(spec):
    # Only this published, unversioned example has a defined migration.
    legacy = (spec.get("id"), spec.get("version")) == ("baggage-quote", "0.6")
    version = spec.get("semanticsVersion", VERSION if legacy else None)
    selected = quote_versions(spec)
    if version != (selected[0] if selected else VERSION):
        raise ValueError(f"undecided: unsupported or missing semanticsVersion {version!r}")
    for name, expected in PROFILE["ruleSemantics"].items():
        actual = spec.get("ruleSemantics", {}).get(name)
        if legacy and name == "unknownOrEvaluationError" and actual == "not-decided":
            actual = "undecided"
        if actual != expected:
            raise ValueError(f"undecided: ruleSemantics.{name} expected {expected!r}, got {actual!r}")


@dataclass(frozen=True)
class Unknown:
    """Known values use their ordinary representation. Unknown is never a domain value."""
    reason: str

    def __bool__(self):
        raise TypeError("an unknown value cannot be coerced to Boolean")


def truth(value):
    if type(value) is bool or isinstance(value, Unknown):
        return value
    raise ValueError(f"M03 expected Boolean, got {value!r}")


def negate(value):
    return value if isinstance(value, Unknown) else not truth(value)


def combine(values, *, every):
    """Conjunction/every or disjunction/some, including the empty collection."""
    if isinstance(values, Unknown):
        return values
    reasons = set()
    for value in values:
        if isinstance(truth(value), Unknown):
            reasons.add(value.reason)
        elif value is not every:
            return value
    return Unknown(", ".join(sorted(reasons))) if reasons else every


def choose(condition, then, otherwise):
    if isinstance(truth(condition), Unknown):
        return condition
    return then() if condition else otherwise()


def rule_verdict(condition, evaluate_constraint):
    if isinstance(truth(condition), Unknown):
        return "undecided"
    if not condition:
        return "not-applicable"
    value = truth(evaluate_constraint())
    if isinstance(value, Unknown):
        return "undecided"
    return "satisfied" if value else "violated"


def aggregate(verdicts):
    """Summarize a nonempty conjunction. Callers retain the individual results."""
    values = set(verdicts)
    priority = ("violated", "undecided", "satisfied", "not-applicable")
    if not values or values.difference(priority):
        raise ValueError(f"invalid or empty set of rule verdicts: {values}")
    return next((v for v in priority[:-1] if v in values), "no-applicable-rule")


def coverage(conditions):
    """Only the conditions answering the question contribute to coverage."""
    applies = combine(conditions, every=False)
    if isinstance(applies, Unknown):
        return "undecided"
    return "covered" if applies else "gap"
