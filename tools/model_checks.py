"""Metamodel 0.7 checks that need resolved IDs and the instance's domain types."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass


def require(condition, location, message):
    if not condition:
        raise ValueError(f"{location}: {message}")


def index(records, location):
    result = {}
    for row in records:
        key = row["id"]
        require(key not in result, location, f"duplicate ID {key}")
        result[key] = row
    return result


def references(ids, targets, location):
    for key in ids:
        require(key in targets, location, f"unresolved reference {key}")


@dataclass(frozen=True)
class Field:
    name: str
    minimum: int | None = None
    maximum: int | None = None
    unique: str | None = None
    unordered: bool = False

    @classmethod
    def parse(cls, text, location):
        # v0.6 structuralViews uses Type[min..max] followed by collection modifiers.
        type_expr, *options = text.split("; ")
        match = re.fullmatch(r"([^\s\[\];]+)(?:\[(\d+)\.\.(\d+|\*)\])?", type_expr)
        require(match, location, f"unsupported type {text!r}")
        name, lo, hi = match.groups()
        if lo is None:
            require(not options, location, "collection modifiers on a scalar")
            return cls(name)
        maximum = None if hi == "*" else int(hi)
        require(maximum is None or int(lo) <= maximum, location, "empty cardinality range")
        unique = None
        for option in options:
            if option == "order immaterial":
                continue
            require(unique is None and re.fullmatch(r"unique( \w+)?", option),
                    location, f"unsupported modifier {option!r}")
            unique = option.partition(" ")[2]  # empty string means whole-value uniqueness
        return cls(name, int(lo), maximum, unique, "order immaterial" in options)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


class Domain:
    def __init__(self, domain):
        self.values = domain["valueTypes"]
        self.views = {k: v for k, v in domain["structuralViews"].items()
                      if k not in {"note", "notes", "constraints"}}
        require(not self.views.keys() & self.values.keys(), "M03 domainModel", "ambiguous type")
        self.types = self.views.keys() | self.values.keys()
        concepts = index(domain.get("conceptTypes", []), "M03 conceptTypes")
        facts = index(domain.get("factTypes", []), "M03 factTypes")
        invariants = index(domain.get("invariants", []), "M03 invariants")
        for key, invariant in invariants.items():
            references([invariant["contextType"]], self.views, f"M03 {key}.contextType")
        for key, fact in facts.items():
            references(fact["roles"], self.types | concepts.keys(), f"M03 {key}.roles")
        for name, fields in self.views.items():
            for key, text in fields.items():
                # v0.6 also describes conditional assessment facts outside the step records.
                self.field(text.split(" when ")[0], f"{name}.{key}")

    def field(self, text, location):
        field = Field.parse(text, f"M03 {location}")
        references([field.name], self.types, f"M03 {location}")
        if field.unique:
            references([field.unique], self.views.get(field.name, {}), f"M03 {location}")
        return field

    def check_reads(self, behavior, expression, location):
        """Resolve explicit step paths, without inferring the meaning of local expressions."""
        before, after = context_types(behavior)
        roots = {"before": self.views[before], "after": self.views[after],
                 "input": behavior["signature"]["input"]}
        text = re.sub(r'"(?:\\.|[^"\\])*"', '""', expression)
        for path in re.findall(r"(?<![\w.])(?:before|after|input)(?:\.\w+(?:\[\d+\])?)+", text):
            root, *parts = path.split(".")
            fields = roots[root]
            for part in parts:
                name, _, subscript = part.partition("[")
                require(name in fields, f"M03 {location}", f"unresolved field in {path}")
                field = Field.parse(fields[name], f"M03 {location}")
                if subscript:
                    pos = int(subscript[:-1])
                    require(field.minimum is not None and pos > 0
                            and (field.maximum is None or pos <= field.maximum),
                            f"M03 {location}", f"invalid index in {path}")
                fields = self.views.get(field.name, {})

    def record(self, fields, value, path, *, is_input=False, unknown=()):
        """Validate a complete record and return a comparison key for path checks."""
        require(isinstance(value, dict), f"M05 {path}", "expected a record")
        require(value.keys() == fields.keys(), f"M05 {path}",
                f"missing {sorted(fields.keys() - value.keys())}, extra {sorted(value.keys() - fields.keys())}")
        result = {}
        for name, text in fields.items():
            location = f"{path}.{name}"
            data = value[name]
            # Only derived evidence can be partial. Samples use the strict default.
            if isinstance(data, unknown):
                result[name] = data
                continue
            if is_input and name == "event" and text not in self.types:
                require(data == text, f"M04 {location}", f"expected event {text}")
                result[name] = data
                continue
            field = self.field(text, location)
            if field.minimum is None:
                result[name] = self.scalar(field.name, data, location, unknown=unknown)
                continue
            require(isinstance(data, list) and len(data) >= field.minimum
                    and (field.maximum is None or len(data) <= field.maximum),
                    f"M03 {location}", f"expected {text}")
            items = [self.scalar(field.name, item, f"{location}[{i}]", unknown=unknown)
                     for i, item in enumerate(data)]
            if field.unique is not None:
                keys = []
                for item in items:
                    if isinstance(item, unknown):
                        continue
                    key = item[field.unique] if field.unique else item
                    if not isinstance(key, unknown):
                        keys.append(canonical(key))
                require(len(keys) == len(set(keys)), f"M03 {location}", f"expected {text}")
            result[name] = sorted(items, key=canonical) if field.unordered and not unknown else items
        return result

    def scalar(self, name, value, path, *, unknown=()):
        if isinstance(value, unknown):
            return value
        if name in self.views:
            return self.record(self.views[name], value, path, unknown=unknown)
        spec = self.values[name]
        kind = spec["kind"]
        if kind == "string":
            valid = isinstance(value, str)
        elif kind == "identity":
            valid = isinstance(value, str) and bool(value.strip())
        elif kind == "integer":
            valid = type(value) is int and value >= spec.get("minimum", value)
        elif kind == "boolean":
            valid = type(value) is bool
        elif kind == "enum":
            valid = value in spec["values"]
        else:
            raise ValueError(f"M03 {path}: unsupported kind {kind!r}")
        require(valid, f"M03 {path}", f"expected {name}, got {value!r}")
        return value


def context_types(behavior):
    signature = behavior["signature"]
    return (signature["context"]["before"],
            signature["outcome"]["nextContext"].split(":", 1)[1].strip())


def state_rules(model, behavior):
    types = context_types(behavior)
    return {r["id"]: r for r in model["rules"]
            if r.get("kind") == "state" and r["contextType"] in types}


def legacy_quote(spec):
    return (spec["id"], spec["version"]) == ("baggage-quote", "0.6") and "metamodelVersion" not in spec


def check_declarations(domain, definitions, decisions):
    names = set()
    for key, decl in definitions.items():
        loc = f"M03 {key}"
        name = decl["name"]
        require(name not in names, loc, f"duplicate function {name}")
        names.add(name)
        references(decl.get("decisionRefs", []), decisions, f"{loc}.decisionRefs")
        params = decl["parameters"]
        require(len({p["name"] for p in params}) == len(params), loc, "duplicate parameter")
        for text in [p["type"] for p in params] + [decl["resultType"]]:
            if text != "Decimal":
                domain.field(text, key)
        if "fields" in decl:
            view = domain.views.get(decl["resultType"])
            require(view and view.keys() == decl["fields"].keys(), f"M06 {key}",
                    "constructor must define exactly the result record fields")


def check_scope(model, behaviors, decisions, questions):
    spec = model["specification"]
    core = {"domainModel", "behaviors", "rules"}
    sections = set()
    for group in ("normativeScope", "nonNormativeViews", "upstream", "candidateExtensions"):
        names = set(spec.get(group, []))
        references(names, model, f"M03 specification.{group}")
        require(not sections & names, "M09 specification", f"conflicting roles {sorted(sections & names)}")
        if group != "normativeScope":
            require(not core & names, f"M09 {group}", f"misclassified core {sorted(core & names)}")
        sections.update(names)
    if "normativeScope" in spec:
        # v0.6 includes contextAdequacy here. Its target is the model, not a product step.
        declared = set(spec["normativeScope"])
        require(core <= declared, "M09 normativeScope", "missing a core section")
        references(declared, core | {"contextAdequacy", "temporalContracts"}, "M09 normativeScope")
    references(model.get("contextAdequacy", {}).get("behaviorScopes", {}),
               behaviors, "M03 contextAdequacy.behaviorScopes")
    contracts = index(model.get("temporalContracts", []), "M03 temporalContracts")
    if "temporalContracts" in spec.get("normativeScope", []):
        require(any(c["status"] == "ratified" for c in contracts.values()),
                "M09 temporalContracts", "no ratified contract in normative scope")
    for key, contract in contracts.items():
        start = contract["start"]
        references([start["behavior"]], behaviors, f"M03 {key}.start.behavior")
        if "rule" in start:
            references([start["rule"]], behaviors[start["behavior"]]["ruleRefs"], f"M02 {key}.start.rule")
        references(contract.get("decisionRefs", []), decisions, f"M03 {key}.decisionRefs")
        references(contract.get("questionRefs", []), questions, f"M03 {key}.questionRefs")
        if contract["status"] == "ratified":
            require("temporalContracts" not in sections or
                    "temporalContracts" in spec.get("normativeScope", []),
                    f"M09 {key}", "ratified contract marked as non-normative")
            if "normativeScope" in spec:
                references(["temporalContracts"], spec["normativeScope"], f"M09 {key}")


def check_model(model):
    spec = model["specification"]
    domain = Domain(model["domainModel"])
    definitions = index(model["domainModel"].get("definitions", []), "M03 definitions")
    behaviors = index(model["behaviors"], "M01 behaviors")
    rules = index(model["rules"], "M02 rules")
    decisions = index(model.get("decisions", []), "M03 decisions")
    if not legacy_quote(spec):
        check_declarations(domain, definitions, decisions)
    intent = model.get("intent")
    if intent:
        references(intent.get("behaviors", []), behaviors, "M03 intent.behaviors")
    policies = index(spec.get("assumptions", []), "M03 assumptions")
    questions = index(spec.get("openQuestions", []), "M03 openQuestions")
    check_scope(model, behaviors, decisions, questions)
    contexts = {name for behavior in behaviors.values() for name in context_types(behavior)}
    if spec.get("metamodelVersion") in ("0.6", "0.7"):
        domain_model = model["domainModel"]
        require(not domain_model["structuralViews"].get("constraints"),
                "M09 structuralViews.constraints", "declare context constraints as state rules")
        for inv in domain_model.get("invariants", []):
            require(inv["contextType"] not in contexts, f"M09 {inv['id']}",
                    "declare context constraints as state rules")
    for key, row in decisions.items():
        if "intentRef" in row:
            require(intent and row["intentRef"] == intent["id"], f"M03 {key}", "unknown intentRef")
        references(row.get("policyRefs", []), policies, f"M03 {key}.policyRefs")
        references(row.get("questionRefs", []), questions, f"M03 {key}.questionRefs")

    used = set()
    for key, b in behaviors.items():
        references(context_types(b), domain.views, f"M01 {key}.signature")
        for name, text in b["signature"]["input"].items():
            if name != "event" or text in domain.types:
                domain.field(text, f"{key}.input.{name}")
        references(b["ruleRefs"], rules, f"M02 {key}.ruleRefs")
        used.update(b["ruleRefs"])
        for rid in b["ruleRefs"]:
            require(rules[rid].get("kind") != "state", f"M02 {key}.ruleRefs",
                    f"state rule {rid} applies by context type")
            for attr in ("condition", "constraint"):
                domain.check_reads(b, rules[rid][attr], f"{key}.{rid}.{attr}")
        for name, binding in b.get("bindings", {}).items():
            location = f"{key}.bindings.{name}"
            require(name not in {"before", "input", "after"}, f"M06 {location}", "reserved step name")
            if isinstance(binding, dict):
                domain.field(binding["resultType"], location)
                binding = binding["expression"]
            domain.check_reads(b, binding, location)
        refs = b.get("domainDefinitions", [])
        references(refs, definitions, f"M03 {key}.domainDefinitions")
        for binding, source in b.get("bindingSources", {}).items():
            loc = f"M06 {key}.bindingSources.{binding}"
            references([binding], b.get("bindings", {}), loc)
            references(source.get("definitionRefs", []), refs, loc)
            references(source.get("decisionRefs", []), decisions, loc)
    for key, rule in rules.items():
        if rule.get("kind") == "state":
            references([rule["contextType"]], domain.views, f"M03 {key}.contextType")
            require(rule["contextType"] in contexts, f"M02 {key}", "state rule without a context scope")
        else:
            require(key in used, f"M02 {key}", "rule without a behavior scope")
        references(rule.get("decisionRefs", []), decisions, f"M03 {key}.decisionRefs")

    examples = index(model.get("examples", []), "M04 examples")
    steps = {}
    for key, e in examples.items():
        references([e["behavior"]], behaviors, f"M04 {key}.behavior")
        b = behaviors[e["behavior"]]
        references(e.get("focusRules", []), set(b["ruleRefs"]) | state_rules(model, b).keys(),
                   f"M02 {key}.focusRules")
        before, after = context_types(b)
        signature = b["signature"]
        domain.record(signature["input"], e["input"], f"{key}.input", is_input=True)
        if signature["outcome"]["independentResponses"] == "[]":
            require(e["expectedResponse"] == [], f"M05 {key}.expectedResponse", "expected []")
        steps[key] = (
            (before, domain.scalar(before, e["before"], f"{key}.before")),
            (after, domain.scalar(after, e["expectedNextContext"], f"{key}.expectedNextContext")),
        )
    check_paths(model.get("uxBindings", {}), behaviors, examples, steps)


def check_paths(ux, behaviors, examples, steps):
    scenes = index(ux.get("scenes", []), "M03 scenes")
    transitions = index(ux.get("transitions", []), "M03 transitions")
    scenarios = index(ux.get("scenarios", []), "M07 scenarios")
    for key, t in transitions.items():
        references([t["source"], t["target"]], scenes, f"M03 {key}")
        references([t["behavior"]], behaviors, f"M03 {key}.behavior")
        references(t.get("exampleRefs", []), examples, f"M03 {key}.exampleRefs")
        for eid in t.get("exampleRefs", []):
            require(examples[eid]["behavior"] == t["behavior"], f"M04 {key}", f"wrong behavior for {eid}")
    for key, path in scenarios.items():
        previous, scene = None, path["initialScene"]
        index(path["steps"], f"M07 {key}.steps")
        for step in path["steps"]:
            loc = f"M07 {step['id']}"
            eid = step["example"]
            references([eid], examples, loc)
            references([step["transition"]], transitions, loc)
            t = transitions[step["transition"]]
            require(scene == t["source"] and t["behavior"] == examples[eid]["behavior"]
                    and ("exampleRefs" not in t or eid in t["exampleRefs"]), loc, "inconsistent transition")
            before, after = steps[eid]
            require(previous is None or previous == before, loc, f"context mismatch before {eid}")
            previous, scene = after, t["target"]
