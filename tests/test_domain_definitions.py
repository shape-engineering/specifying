"""Metamodel 0.3 declarations, domain evaluation and v0.6 -> v0.7 migration evidence."""

from contextlib import redirect_stdout
from copy import deepcopy
import io
import unittest
from unittest.mock import patch

from tools import baggage_b02 as b02, check_spec, compare_b02, quote_language as quote, semantics


class DomainDefinitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = check_spec.load(quote.ROOT / "specification.v0.7.yaml")
        cls.old = check_spec.load(quote.ROOT / "specification.yaml")

    def setUp(self):
        self.model = deepcopy(self.source)
        self.defs = {d["id"]: d for d in self.model["domainModel"]["definitions"]}
        self.b = next(b for b in self.model["behaviors"] if b["id"] == "B02")
        self.e = next(e for e in self.model["examples"] if e["id"] == "E07")

    def program(self):
        check_spec.validate(self.model)
        _, program, invs, gaps = b02.prepare(self.model)
        self.assertEqual(gaps, [])
        return program, invs

    def test_migration(self):
        with redirect_stdout(io.StringIO()) as report:
            compare_b02.compare(self.old, self.model)
        self.assertIn("12 steps matched, 120 common rule verdicts", report.getvalue())
        self.assertIn("6 mutation cases matched", report.getvalue())
        self.assertIn("5 partial draft interpretations matched", report.getvalue())
        self.assertIn("22 before/edited interpretations matched", report.getvalue())

    def test_migration_detects_semantic_drift(self):
        self.defs["DD07"]["expression"] = self.defs["DD07"]["expression"].replace("> 0", "> 30")
        with self.assertRaisesRegex(ValueError, "before_check"):
            compare_b02.compare(self.old, self.model)
        step = b02.assess(self.e, *self.program())
        self.assertEqual(step.before_check["invalidFields"], ["weightText"])
        self.assertEqual([k for k, v in step.results.items() if v == "violated"], ["AR07"])
        self.e["expectedNextContext"]["issues"] = ["weightText"]
        self.assertEqual(b02.assess(self.e, *self.program()).verdict, "satisfied")

    def test_decision_trace_and_no_rule_as_field_source(self):
        for key in ("DD06", "DD07"):
            self.assertEqual(self.defs[key]["decisionRefs"], ["D02"])
        self.assertFalse({"AR-V01", "AR-V02"} & {r["id"] for r in self.model["rules"]})
        for b in self.model["behaviors"]:
            self.assertNotIn("checks", b["bindings"])
            self.assertIn("DD08", b["domainDefinitions"])
        self.defs["DD06"]["decisionRefs"] = ["AR08"]
        with self.assertRaisesRegex(ValueError, "M03 DD06.decisionRefs.*AR08"):
            check_spec.validate(self.model)

    def test_schema_rejects_mixed_or_undefined_sources(self):
        for extra in ({"source": "AR08"}, {"ruleRefs": ["AR08"]}, {"fields": {"x": "true"}},
                      {"primitive": "checkedTier", "contract": "bad"}):
            with self.subTest(extra=extra):
                d = deepcopy(self.model)
                d["domainModel"]["definitions"][0].update(extra)
                with self.assertRaisesRegex(ValueError, "schema"):
                    check_spec.validate(d)
        del self.defs["P01"]["contract"]
        with self.assertRaisesRegex(ValueError, "schema"):
            check_spec.validate(self.model)

    def test_constructor_is_complete_and_typed(self):
        fields = self.defs["DD08"]["fields"]
        fields["weightValid"] = "draft.weightText"
        with self.assertRaisesRegex(ValueError, "M03 DD08.weightValid.*Boolean"):
            self.program()
        del fields["weightValid"]
        with self.assertRaisesRegex(ValueError, "M06 DD08"):
            check_spec.validate(self.model)

    def test_no_implicit_rule_or_behavior_environment(self):
        for text in ("before.draft.membership", "after.issues", "beforeCheck.admissible", "AR08", "AR08()"):
            with self.subTest(text=text):
                self.defs["DD06"]["expression"] = text
                with self.assertRaisesRegex(ValueError, "M03 DD06.*(unresolved|undeclared)"):
                    self.program()

    def test_name_and_signature_checks(self):
        for key, attr, value, message in (
            ("DD06", "name", "isWeightValid", "duplicate function"),
            ("DD06", "name", "not", "reserved name"),
            ("DD01", "parameters", self.defs["DD01"]["parameters"][:1] * 2, "duplicate parameter"),
            ("DD01", "resultType", "Missing", "unresolved reference Missing"),
            ("DD01", "requires", '"bad"', "expected Boolean"),
            ("P04", "primitive", "eval", "unregistered primitive"),
            ("P04", "resultType", "MoneyFen", "wrong signature"),
        ):
            with self.subTest(key=key, attr=attr):
                original = self.defs[key].copy()
                self.defs[key][attr] = value
                with self.assertRaisesRegex(ValueError, message):
                    self.program()
                self.defs[key].clear()
                self.defs[key].update(original)

    def test_declaration_order_is_irrelevant_and_profile_is_legacy_only(self):
        baseline = b02.assess(self.e, *self.program())
        self.model["domainModel"]["definitions"].reverse()
        self.defs["DD08"]["fields"] = dict(reversed(self.defs["DD08"]["fields"].items()))
        self.b["bindings"] = dict(reversed(self.b["bindings"].items()))
        with patch.object(quote, "legacy_profile", side_effect=AssertionError):
            self.assertEqual(b02.assess(self.e, *self.program()), baseline)

    def test_dependency_cycles_and_guard_erasure(self):
        for decl, key, expr, expected in (
            (self.defs["DD08"]["fields"], "weightValid", "self.admissible", "M06 DD08.*cyclic"),
            (self.defs["DD06"], "expression", "isMembershipValid(membership)", "M06 definitions.*cyclic"),
            (self.b["bindings"]["beforeCheck"], "expression", "beforeCheck", "M06 B02.bindings.*cyclic"),
            (self.defs["DD02"], "expression", "[]", "M06 .*unguarded index"),
        ):
            with self.subTest(expr=expr):
                old = decl[key]
                decl[key] = expr
                with self.assertRaisesRegex(ValueError, expected):
                    self.program()
                decl[key] = old

    def test_scope_includes_transitive_dependencies(self):
        self.b["domainDefinitions"].remove("DD07")
        with self.assertRaisesRegex(ValueError, "M06 B02.*isWeightValid"):
            self.program()

    def test_zero_policy_mutation_is_a_contract_error(self):
        self.defs["DD07"]["expression"] = self.defs["DD07"]["expression"].replace("> 0", ">= 0")
        f = self.program()[0].functions(b02.integer_grams)
        with self.assertRaisesRegex(ValueError, "M06.*positive whole grams"):
            f["interpretDraft"]({"membership": "Gold", "weightText": "0"})

    def test_precondition_and_dynamic_range(self):
        f = self.program()[0].functions(b02.integer_grams)
        with self.assertRaisesRegex(ValueError, "M06 DD02.*requires"):
            f["interpretConditions"](self.e["before"]["draft"], False)
        self.model["domainModel"]["valueTypes"]["WeightG"]["minimum"] = 2
        f = self.program()[0].functions(b02.integer_grams)
        with self.assertRaisesRegex(ValueError, "M06 P04.*WeightG"):
            f["interpretDraft"]({"membership": "Regular", "weightText": "0.001"})

    def test_precondition_guards_a_definition_read(self):
        first = {"id": "DD09", "name": "onlyIssue", "resultType": "FieldName",
                 "parameters": [{"name": "issues", "type": "FieldName[0..2]"}],
                 "requires": "count(issues) = 1", "expression": "issues[1]"}
        self.model["domainModel"]["definitions"].append(first)
        self.b["domainDefinitions"].append(first["id"])
        f = self.program()[0].functions(b02.integer_grams)
        self.assertEqual(f["onlyIssue"](["membership"]), "membership")
        with self.assertRaisesRegex(ValueError, "M06 DD09.*requires"):
            f["onlyIssue"]([])
        del first["requires"]
        with self.assertRaisesRegex(ValueError, "M06 DD09.*unguarded"):
            self.program()

    def test_unknown_is_not_invalid_or_an_empty_collection(self):
        program, invs = self.program()
        with patch.object(b02, "int", side_effect=ValueError, create=True):
            step = b02.assess(self.e, program, invs)
        self.assertEqual((step.verdict, step.coverage), ("undecided", "undecided"))
        self.assertIs(step.before_check["admissible"], True)
        self.assertEqual(step.results["AR05"], "not-applicable")
        self.assertIn("evaluation-limit DD02", step.reasons["AR08"])
        unknown = semantics.Unknown("missing-evidence")
        draft = {"membership": "Gold", "weightText": unknown}
        result = program.functions(b02.integer_grams)["interpretDraft"](draft)
        self.assertEqual(result["conditions"], unknown)
        self.assertEqual(result["weightValid"], unknown)

    def test_legacy_namespaces_do_not_shadow_a_rule(self):
        legacy = deepcopy(self.old)
        b = next(b for b in legacy["behaviors"] if b["id"] == "B02")
        b["domainDefinitions"].append("AR-V01")
        legacy["domainModel"]["definitions"].append({"id": "AR-V01", "expression": "check.membershipValid = false"})
        _, program, _, gaps = b02.prepare(legacy)
        self.assertTrue(gaps)
        self.assertTrue(program.functions(b02.integer_grams)["interpretDraft"](self.e["before"]["draft"])["membershipValid"])

    def test_definition_ids_cannot_override_a_rule_or_inject_an_invariant(self):
        defs = self.model["domainModel"]["definitions"]
        defs.append({"id": "AR08.condition", "name": "unrelated", "parameters": [],
                     "resultType": "Boolean", "expression": "false"})
        defs.append({"id": "invariants.extra", "name": "another", "parameters": [],
                     "resultType": "Boolean", "expression": "false"})
        self.b["domainDefinitions"].append("invariants.extra")
        self.assertEqual(b02.assess(self.e, *self.program()).results["AR08"], "satisfied")
        self.b["domainDefinitions"].append("AR08.condition")
        with self.assertRaisesRegex(ValueError, "M03.*ambiguous expression location"):
            self.program()
