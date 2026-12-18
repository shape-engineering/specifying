"""Language 0.6 vectors, typed round trips and evidence from the three quote behaviors."""

import copy
import json
from pathlib import Path
import unittest

from tools import baggage_b02, check_expressions, check_spec, expressions as lang, quote_language as quote, semantics
from tools.model_checks import Domain, Field


LANGUAGE = Path(__file__).resolve().parents[1] / "expression-language"
DATA = json.loads((LANGUAGE / "conformance.json").read_text(encoding="utf-8"))
QUOTE = DATA["baggageQuote"]


def shape(tree):
    node = tree.export()
    def remove_positions(item):
        item.pop("span")
        for a in item["args"]:
            if isinstance(a, dict):
                remove_positions(a)
    remove_positions(node)
    return node


def normalized(source, program, behavior="B02"):
    """Render just the inspected expressions into an in-memory copy."""
    m = copy.deepcopy(source)
    if quote.legacy_quote(m["specification"]):
        m["specification"].update(expressionLanguage=lang.LANGUAGE, semanticsVersion=semantics.VERSION)
    b = next(b for b in m["behaviors"] if b["id"] == behavior)
    for k, binding in b["bindings"].items():
        text = lang.render(program.trees["bindings." + k])
        if isinstance(binding, dict):
            binding["expression"] = text
        else:
            b["bindings"][k] = text
    for d in m["domainModel"]["definitions"]:
        if d["id"] in b["domainDefinitions"]:
            if "expression" in d:
                d["expression"] = lang.render(program.trees[d["id"]])
            if "requires" in d:
                d["requires"] = lang.render(program.trees[d["id"] + ".requires"])
            for name in d.get("fields", {}):
                d["fields"][name] = lang.render(program.trees[d["id"] + "." + name])
    for r in m["rules"]:
        if r["id"] in b["ruleRefs"] or r["id"] in quote.state_rules(m, b):
            for key in ("condition", "constraint"):
                r[key] = lang.render(program.trees[r["id"] + "." + key])
    for inv in m["domainModel"].get("invariants", []):
        inv["expression"] = lang.render(program.trees["invariants." + inv["id"]])
    constraints = m["domainModel"]["structuralViews"].get("constraints", [])
    for i in range(len(constraints)):
        constraints[i] = lang.render(program.trees[f"constraints[{i}]"])
    return m


class ExpressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = check_spec.load(quote.ROOT / "specification.yaml")
        cls.model["examples"].append(check_spec.load(quote.ROOT / "review/b02-duplicate.yaml"))
        cls.examples = {e["id"]: e for e in cls.model["examples"] if e["behavior"] == "B02"}
        check_spec.validate(cls.model)

    def test_language_versions(self):
        self.assertEqual(DATA["expressionLanguage"], lang.LANGUAGE)
        self.assertEqual(DATA["semanticsVersion"], semantics.VERSION)
        self.assertEqual(quote.legacy_profile()["expressionLanguage"], lang.LANGUAGE)
        self.assertEqual(quote.legacy_profile()["semanticsVersion"], semantics.VERSION)

    def test_typed_domain_definitions_survive_normalization_in_each_behavior(self):
        for native in (QUOTE["native"], QUOTE["ruleScopes"], QUOTE["derivedRecords"]):
            self.check_native(native)

    def check_native(self, native):
        model = check_spec.load(LANGUAGE / native["specification"])
        for scope, expected in native["typedSites"].items():
            def compile_scope(source):
                check_spec.validate(source)
                b = next(b for b in source["behaviors"] if b["id"] == scope)
                rules = {r["id"]: r for r in source["rules"] if r["id"] in b["ruleRefs"]}
                program, _, gaps = quote.compile_program(source, b, rules)
                self.assertFalse(gaps)
                return program

            original = compile_scope(model)
            current = compile_scope(normalized(model, original, scope))
            self.assertEqual(len(original.trees), sum(expected.values()))
            self.assertEqual(current.trees.keys(), original.trees.keys())
            for site, tree in original.trees.items():
                with self.subTest(scope=scope, site=site):
                    self.assertTrue(all(n.type for n in tree.walk()))
                    self.assertEqual(shape(tree), shape(current.trees[site]))

    def test_valid_expressions(self):
        checker = lang.TypeCheck(Domain(self.model["domainModel"]))
        for case in DATA["valid"]:
            with self.subTest(case=case):
                node = lang.parse(case["text"])
                checker.check(node, {}, "probe", expected=Field.parse(case["type"], "probe"))
                self.assertEqual(lang.describe(node.type), case["type"])
                self.assertEqual(lang.evaluate(node, {}), case["value"])
                if "canonical" in case:
                    self.assertEqual(lang.render(node), case["canonical"])

    def test_invalid_expressions(self):
        checker = lang.TypeCheck(Domain(self.model["domainModel"]))
        for case in DATA["invalid"]:
            with self.subTest(case=case), self.assertRaisesRegex(ValueError, case["error"]):
                checker.check(lang.parse(case["text"]), {"xs": Field("Count", 0, 1)}, "probe")

    def test_legacy_and_canonical_b02_have_identical_typed_trees_and_verdicts(self):
        _, original, invs, gaps = baggage_b02.prepare(self.model)
        self.assertFalse(gaps)
        native = normalized(self.model, original)
        check_spec.validate(native)
        _, current, native_invs, gaps = baggage_b02.prepare(native)
        self.assertFalse(gaps)
        self.assertEqual(len(original.trees), sum(QUOTE["typedSites"].values()))
        self.assertEqual(current.trees.keys(), original.trees.keys())
        for key, tree in original.trees.items():
            with self.subTest(key=key):
                self.assertEqual(shape(tree), shape(current.trees[key]))
                for node in tree.walk():
                    self.assertIsNotNone(node.type)
                    self.assertTrue(0 <= node.start < node.end <= len(tree.source))
        self.assertEqual(len(self.examples), 12)
        for key, example in self.examples.items():
            with self.subTest(key=key):
                step = baggage_b02.assess(example, original, invs)
                self.assertEqual(len(step.results), 12)
                self.assertEqual(step, baggage_b02.assess(example, current, native_invs))
                self.assertEqual(step.verdict, "violated" if key == "X-B02-duplicate" else "satisfied")

    def test_signature_and_read_guarantees(self):
        _, p, _, _ = baggage_b02.prepare(self.model)
        reads = {n.args[0]: n.requires for n in p.trees["bindings.reusable"].walk() if n.requires}
        self.assertEqual(reads["before.current[1].phase"], ("before.current",))
        self.assertEqual(reads["beforeCheck.conditions[1]"], ("beforeCheck.conditions",))
        model = normalized(self.model, p)
        b = next(b for b in model["behaviors"] if b["id"] == "B02")
        b["bindings"]["checks"] = "[interpretDraft(before.current)]"
        with self.assertRaisesRegex(ValueError, "M03.*expected QuoteDraft"):
            baggage_b02.prepare(model)

    def test_precision_and_validity_are_derived_from_the_source(self):
        _, program, _, _ = baggage_b02.prepare(self.model)
        functions = program.functions(baggage_b02.integer_grams)
        for text, grams in [("1.001", 1001), ("25.300", 25300), ("32.001", 32001)]:
            check = functions["interpretDraft"]({"membership": "Regular", "weightText": text})
            self.assertEqual(check["conditions"][0]["weightG"], grams)
            self.assertIs(type(check["conditions"][0]["weightG"]), int)
        self.assertEqual(functions["interpretDraft"]({"membership": "x", "weightText": "0"})["invalidFields"],
                         ["membership", "weightText"])
        for key, old, new in [("AR-V01", '"Regular"', '"Silver"'), ("AR-V02", "> 0", "> 30")]:
            model = copy.deepcopy(self.model)
            rule = next(r for r in model["rules"] if r["id"] == key)
            rule["constraint"] = rule["constraint"].replace(old, new)
            _, changed, invs, gaps = baggage_b02.prepare(model)
            self.assertFalse(gaps)
            self.assertEqual(changed.rules[key][1].op, "every")
            step = baggage_b02.assess(self.examples["E07"], changed, invs)
            self.assertFalse(step.reusable)
            self.assertEqual(step.results["AR07"], "violated")
            self.assertEqual(step.results["AR08"], "not-applicable")

    def test_definition_changes_affect_results_and_proofs(self):
        m = copy.deepcopy(self.model)
        defs = {d["id"]: d for d in m["domainModel"]["definitions"]}
        defs["DD04"]["expression"] = "false"
        _, p, invs, _ = baggage_b02.prepare(m)
        step = baggage_b02.assess(self.examples["E07"], p, invs)
        self.assertEqual(step.results["AR09"], "violated")
        defs["DD02"]["expression"] = "check.conditions = []"
        with self.assertRaisesRegex(ValueError, "M06.*beforeCheck.conditions"):
            baggage_b02.prepare(m)
        defs["DD01"]["expression"] = "check.admissible = check.admissible"
        with self.assertRaisesRegex(ValueError, "M06 DD01.*cyclic"):
            baggage_b02.prepare(m)

    def test_b01_b03_boundary_is_syntax_only(self):
        for b in self.model["behaviors"]:
            if b["id"] in QUOTE["syntaxOnly"]:
                expected = QUOTE["syntaxOnly"][b["id"]]
                total, failures = check_expressions.syntax_probe(self.model, b)
                self.assertEqual(total, expected["total"])
                self.assertEqual(list(failures), expected["outside"])

    def test_unknown_filter_and_legacy_scope(self):
        tree = lang.parse("filter x in xs satisfies x.ok")
        unknown = semantics.Unknown("missing-evidence")
        self.assertEqual(lang.evaluate(tree, {"xs": [{"ok": unknown}]}), unknown)
        with self.assertRaisesRegex(ValueError, "M03"):
            lang.parse("[DraftInterpretation of before.draft]")

    def test_unsupported_binding_cannot_silently_use_legacy_policy(self):
        model = copy.deepcopy(self.model)
        b = next(b for b in model["behaviors"] if b["id"] == "B02")
        b["bindings"]["reusable"] = "unavailable()"
        _, p, invs, gaps = baggage_b02.prepare(model)
        self.assertIn("B02.bindings.reusable", gaps[0])
        step = baggage_b02.assess(self.examples["E07"], p, invs)
        self.assertEqual(step.results["AR08"], "undecided")
        self.assertEqual(step.results["AR09"], "undecided")

    def test_native_profile_requires_version_and_declared_functions(self):
        _, p, _, _ = baggage_b02.prepare(self.model)
        native = normalized(self.model, p)
        del native["specification"]["semanticsVersion"]
        with self.assertRaisesRegex(ValueError, "semanticsVersion"):
            baggage_b02.prepare(native)
        native["specification"]["semanticsVersion"] = semantics.VERSION
        rule = next(r for r in native["rules"] if r["id"] == "AR08")
        rule["constraint"] = "if true then true else missingFunction()"
        with self.assertRaisesRegex(ValueError, "M03.*undeclared function"):
            baggage_b02.prepare(native)
