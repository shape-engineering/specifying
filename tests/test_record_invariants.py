"""Metamodel 0.4: compare both declaration forms and distinguish failed and open proofs."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest

from tools import baggage_b02 as b02, check_expressions, check_spec, compare_b02 as replay
from tools import quote_language as quote, semantics


class RecordInvariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = check_spec.load(quote.ROOT / "specification.v0.8.yaml")
        cls.previous = check_spec.load(quote.ROOT / "specification.v0.7.yaml")
        cls.vectors = replay.CASE["derivedRecords"]

    def setUp(self):
        self.m = deepcopy(self.source)
        self.d = {d["id"]: d for d in self.m["domainModel"]["definitions"]}
        self.invs = self.m["domainModel"]["invariants"]
        self.b = next(b for b in self.m["behaviors"] if b["id"] == "B02")
        self.e = {e["id"]: e for e in self.m["examples"]}

    def compile(self, model=None):
        m = model or self.m
        check_spec.validate(m)
        _, p, invs, gaps = b02.prepare(m)
        self.assertEqual(gaps, [])
        return p, invs

    def test_migration_and_review_vectors(self):
        with redirect_stdout(StringIO()) as out:
            replay.compare(self.previous, self.m)
            replay.review_records(self.m)
        self.assertIn("120 common rule verdicts matched", out.getvalue())
        for row in self.vectors["equivalent"] + self.vectors["mutations"]:
            self.assertIn(row["id"] + ":", out.getvalue())
        self.assertEqual(out.getvalue().count("26 draft interpretations matched"), 3)

    def test_versions_are_explicit(self):
        for key, version in (("semanticsVersion", "0.3"), ("expressionLanguage", "behavior-expressions/0.2"),
                             ("metamodelVersion", "0.3")):
            m = deepcopy(self.m)
            m["specification"][key] = version
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "undecided"):
                b02.prepare(m)

    def test_previous_optional_conditions_allow_explicit_true(self):
        previous = deepcopy(self.previous)
        dd02 = next(d for d in previous["domainModel"]["definitions"] if d["id"] == "DD02")
        dd02["expression"] = dd02["expression"].replace("if admissible then", "if admissible = true then")
        with redirect_stdout(StringIO()):
            replay.compare(previous, self.m)

    def test_partial_definition_and_total_constructor(self):
        p, _ = self.compile()
        f = p.functions(b02.integer_grams)
        valid = self.e["E07"]["before"]["draft"]
        invalid = self.e["E04"]["before"]["draft"]
        self.assertEqual(f["interpretConditions"](valid), {"membership": "Regular", "weightG": 25300})
        with self.assertRaisesRegex(ValueError, "M06 DD02.*requires"):
            f["interpretConditions"](invalid)
        self.assertEqual(f["interpretDraft"](invalid)["conditions"], [])
        self.assertFalse(f.pending)
        self.b["bindings"]["beforeCheck"]["expression"] = "interpretConditions(before.draft, true)"
        with self.assertRaisesRegex(ValueError, "M03.*wrong arity"):
            self.compile()

    def test_invariant_is_scoped_to_the_derived_type(self):
        p, invs = self.compile()
        self.assertNotIn("INV05", invs)
        self.assertIn("invariants.INV05", p.trees)
        self.assertEqual(check_expressions.record_guards(p, p.trees["AR10.constraint"]), [
            {"invariant": "INV05", "when": "beforeCheck.admissible",
             "guarantee": "count(beforeCheck.conditions) = 1"}])
        for bad in ("after.draft.membership", "self.admissible", "beforeCheck.admissible", "draft.weightText"):
            self.invs[-1]["expression"] = bad
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "M03 invariants.INV05"):
                self.compile()

    def test_renaming_id_does_not_change_guarantee(self):
        self.invs[-1]["id"] = "INDIRECT"
        self.invs.reverse()
        self.d["DD08"]["fields"] = dict(reversed(self.d["DD08"]["fields"].items()))
        p, invs = self.compile()
        self.assertTrue(b02.assess(self.e["E07"], p, invs).reusable)
        self.assertEqual(check_expressions.record_guards(p, p.trees["bindings.reusable"])[0]["invariant"],
                         "INDIRECT")

    def test_record_expression_also_checked_before_consumption(self):
        row = next(r for r in self.vectors["equivalent"] if r["site"] == "DD08")
        m = replay.change_site(self.m, row)
        d = next(d for d in m["domainModel"]["definitions"] if d["id"] == "DD08")
        d["expression"] = d["expression"].replace("[interpretConditions(draft)]", "[]")
        p, invs = self.compile(m)
        with self.assertRaisesRegex(ValueError, "M06 derived invariant.*DD08.INV05"):
            b02.assess(self.e["E07"], p, invs)

    def test_direct_binding_cannot_bypass_invariant(self):
        self.b["bindings"]["beforeCheck"]["expression"] = (
            "{draft: before.draft, membershipValid: true, weightValid: true, admissible: true,"
            " conditions: [], invalidFields: []}")
        with self.assertRaisesRegex(ValueError, r"M06 derived invariant.*bindings.beforeCheck.INV05"):
            b02.assess(self.e["E07"], *self.compile())
        self.b["bindings"]["beforeCheck"]["expression"] = (
            '{draft: before.draft, membershipValid: false, weightValid: false, admissible: false,'
            ' conditions: [], invalidFields: ["membership", "membership"]}')
        with self.assertRaisesRegex(ValueError, r"M06 record B02.bindings.beforeCheck.*unique"):
            b02.assess(self.e["E04"], *self.compile())

    def test_same_type_checked_at_both_state_and_definition_boundaries(self):
        self.m["domainModel"]["definitions"].append(dict(
            id="DD09", name="copyContext", parameters=[dict(name="value", type="QuoteContext")],
            resultType="QuoteContext", expression="value"))
        self.b["domainDefinitions"].append("DD09")
        p, invs = self.compile()
        self.e["E07"]["expectedNextContext"]["accepted"] = []
        with self.assertRaisesRegex(ValueError, "violated invariant.*INV3"):
            b02.assess(self.e["E07"], p, invs)
        with self.assertRaisesRegex(ValueError, "M06 derived invariant.*DD09.parameters.value.INV3"):
            p.functions(b02.integer_grams)["copyContext"](self.e["E07"]["expectedNextContext"])

    def test_nested_invariants_keep_state_and_derived_diagnostics_separate(self):
        self.invs.append(dict(id="tier", contextType="QuoteConditions", expression='membership = "Gold"'))
        p, invs = self.compile()
        with self.assertRaisesRegex(ValueError, "M03 E07.before.*tier"):
            b02.assess(self.e["E07"], p, invs)
        with self.assertRaisesRegex(ValueError, "M06 derived invariant.*DD02.tier"):
            p.functions(b02.integer_grams)["interpretDraft"](self.e["E07"]["before"]["draft"])

    def test_unknown_invariant_retains_fields_and_blocks_witness(self):
        self.invs.append(dict(id="unknown", contextType="DraftInterpretation",
                              expression='matches(draft.weightText, "unsupported")'))
        step = b02.assess(self.e["E07"], *self.compile())
        self.assertIs(step.reusable, True)
        self.assertEqual(step.before_check["conditions"][0]["weightG"], 25300)
        self.assertEqual((step.verdict, step.consistency), ("undecided", "undecided"))
        self.assertIn("DD08.unknown undecided unsupported-expression", step.pending[0])
        self.invs.append(dict(id="bad", contextType="DraftInterpretation", expression="false"))
        for _ in range(2):
            self.invs.reverse()
            with self.assertRaisesRegex(ValueError, "M06.*DD08.bad false.*DD08.unknown undecided"):
                b02.assess(self.e["E07"], *self.compile())

    def test_partial_input_keeps_decisive_false_and_unknown_obligations_separate(self):
        p, _ = self.compile()
        missing = semantics.Unknown("weight")
        for member, valid in (("Gold", missing), ("Silver", False)):
            f = p.functions(b02.integer_grams)
            draft = {"membership": member, "weightText": missing}
            result = f["interpretDraft"](draft)
            self.assertEqual(result["admissible"], valid)
            self.assertEqual(result["conditions"], [] if valid is False else missing)
            self.assertEqual(bool(f.pending), valid is not False)

    def test_unknown_arg_does_not_hide_a_known_false_requires(self):
        self.d["P01"]["requires"] = 'pattern = "other"'
        f = self.compile()[0].functions(b02.integer_grams)
        with self.assertRaisesRegex(ValueError, "M06 P01.*requires"):
            f["isWeightValid"](semantics.Unknown("weight"))

    def test_invariant_recursion_is_a_definition_cycle(self):
        self.invs.append(dict(id="cycle", contextType="DraftInterpretation",
                              expression="interpretDraft(draft) = interpretDraft(draft)"))
        with self.assertRaisesRegex(ValueError, "M06.*cyclic.*interpretDraft"):
            self.compile()

    def test_missing_proof_is_not_a_counterexample_or_a_pass(self):
        self.invs.pop()
        with redirect_stdout(StringIO()) as report:
            self.assertFalse(b02.review(self.m))
        text = report.getvalue()
        self.assertIn("undecided: B02.bindings.reusable: unproven read", text)
        self.assertIn("need count(beforeCheck.conditions) = 1", text)
        self.assertIn("E07 step=satisfied", text)
        self.assertNotIn("M06", text)

    def test_actual_counterexample_is_an_integrity_fault(self):
        self.b["bindings"]["reusable"]["expression"] = 'beforeCheck.conditions[1].membership = "Gold"'
        with redirect_stdout(StringIO()) as report, self.assertRaisesRegex(
                ValueError, "B02 E04: M06 undefined index.*observed count=0"):
            b02.review(self.m)
        self.assertIn("unproven read", report.getvalue())

    def test_wrong_raw_copy_requires_independent_evidence(self):
        self.d["DD08"]["fields"]["draft"] = '{membership: "Gold", weightText: "1"}'
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "before_check"):
            replay.compare(self.previous, self.m)
