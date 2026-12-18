"""Metamodel 0.6. State validity, behavior obligations and guarded calls are distinct."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import unittest
from unittest.mock import patch

from tools import baggage_b02 as quote_step, check_expressions, check_spec, compare_b02 as replay
from tools import quote_language as quote, semantics


class RuleScopes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = check_spec.load(replay.ROOT / replay.SCOPES["specification"])
        cls.old = check_spec.load(replay.ROOT / replay.CASE["readProofs"]["specification"])

    def setUp(self):
        self.m = deepcopy(self.original)
        self.domain = self.m["domainModel"]
        self.rules = {r["id"]: r for r in self.m["rules"]}
        self.b = {a["id"]: a for a in self.m["behaviors"]}
        self.examples = {e["id"]: e for e in self.m["examples"]}

    def compile(self, scope="B02", *, gaps=False):
        check_spec.validate(self.m)
        _, p, invs, issues = quote_step.prepare(self.m, scope)
        if not gaps:
            self.assertEqual(issues, [])
        return p, invs, issues

    def run_step(self, key, *, gaps=False):
        e = self.examples[key]
        p, invs, _ = self.compile(e["behavior"], gaps=gaps)
        return quote_step.assess(e, p, invs)

    def report(self, *args, status=0):
        with patch.object(check_spec, "load", return_value=self.m), \
                patch("sys.argv", ["check_expressions", "model", *args]), redirect_stdout(StringIO()) as out:
            self.assertEqual(check_expressions.main(), status)
        return json.loads(out.getvalue())

    def test_migration_and_mutations(self):
        with redirect_stdout(StringIO()) as out:
            replay.compare(self.old, self.m)
        for marker in ("120 common rule verdicts", "77 common rule verdicts", "6 mutation cases",
                       "9 independent draft", "5 partial draft", "same Q2 outcome after E17: satisfied",
                       "same Q2 outcome after E07: violated", "same Q2 outcome after E20: satisfied",
                       "submit after E03 with issues=[]: violated", "submit after E03 with issues=['weightText']: satisfied"):
            self.assertIn(marker, out.getvalue())
        for row in replay.SCOPES["stateMutations"]:
            self.assertIn(row["id"], out.getvalue())

    def test_no_intermediate_record_or_duplicated_context_predicates(self):
        for name in ("DD08", "interpretDraft", "DraftInterpretation", "INV05", "beforeCheck", "editedCheck"):
            self.assertNotIn(name, str(self.m))
        self.assertNotIn("invariants", self.domain)
        self.assertEqual(self.m["examples"], self.old["examples"])
        for key, n in (("E07", 10), ("E03", 7)):
            step = self.run_step(key)
            self.assertIsNone(step.before_check)
            self.assertEqual(len(step.results), n)
            self.assertEqual(step.states, {s: {"SR01": "satisfied", "SR02": "satisfied"}
                                           for s in ("before", "expectedNextContext")})
            self.assertFalse(step.results.keys() & {"SR01", "SR02"})

    def test_explicit_kinds_and_compatible_versions(self):
        for key, change in (("SR01", "contextType"), ("AR08", "kind")):
            m = deepcopy(self.m)
            del next(r for r in m["rules"] if r["id"] == key)[change]
            with self.assertRaisesRegex(ValueError, "schema"):
                check_spec.validate(m)
        self.rules["AR08"]["contextType"] = "QuoteContext"
        with self.assertRaisesRegex(ValueError, "schema"):
            check_spec.validate(self.m)
        for attr, value in (("semanticsVersion", "0.5"), ("expressionLanguage", "behavior-expressions/0.4"),
                            ("metamodelVersion", "0.5")):
            m = deepcopy(self.original)
            m["specification"][attr] = value
            with self.assertRaisesRegex(ValueError, "undecided"):
                quote_step.prepare(m)

    def test_context_scope_required_and_no_double_authority(self):
        for typ, message in (("Other", "M03 SR01.contextType"), ("QuoteDraft", "M02 SR01")):
            self.rules["SR01"]["contextType"] = typ
            with self.assertRaisesRegex(ValueError, message):
                check_spec.validate(self.m)
        self.rules["SR01"]["contextType"] = "QuoteContext"
        self.domain["invariants"] = [dict(id="again", contextType="QuoteContext", expression="true")]
        with self.assertRaisesRegex(ValueError, "M09"):
            check_spec.validate(self.m)
        del self.domain["invariants"]
        self.domain["structuralViews"]["constraints"] = ["true"]
        with self.assertRaisesRegex(ValueError, "M09"):
            check_spec.validate(self.m)

    def test_state_rules_apply_by_type_not_via_rule_refs(self):
        self.examples["E07"]["focusRules"] = ["SR01"]
        self.assertEqual(len(self.run_step("E07").results), 10)
        self.b["B02"]["ruleRefs"].append("SR01")
        with self.assertRaisesRegex(ValueError, "M02 B02.ruleRefs.*SR01"):
            check_spec.validate(self.m)
        self.b["B02"]["ruleRefs"].remove("SR01")
        self.b["B02"]["ruleRefs"].remove("AR08")
        with self.assertRaisesRegex(ValueError, "M02 AR08"):
            check_spec.validate(self.m)

    def test_no_state_rule_leakage_between_types(self):
        self.domain["structuralViews"]["EditContext"] = deepcopy(self.domain["structuralViews"]["QuoteContext"])
        sig = self.b["B01"]["signature"]
        sig["context"]["before"] = "EditContext"
        sig["outcome"]["nextContext"] = "after: EditContext"
        self.rules["SR01"].update(contextType="EditContext", constraint="false")
        self.assertEqual(self.run_step("E07").states["before"], {"SR02": "satisfied"})
        edit = self.b["B01"]
        p, invs, gaps = quote.compile_program(self.m, edit, {rid: self.rules[rid] for rid in edit["ruleRefs"]})
        self.assertFalse(gaps)
        self.assertEqual(set(p.state_rules), {"EditContext"})
        self.assertNotIn("SR02.constraint", p.trees)
        with self.assertRaisesRegex(ValueError, "E03.before: invalid precondition state rule SR01"):
            quote_step.assess(self.examples["E03"], p, invs)

    def test_state_expression_cannot_access_step_or_bindings(self):
        for text in ("before.current = []", "after.current = []", "input.event = input.event",
                     "draftOK", "reusable", "draft.weightText"):
            self.rules["SR01"]["constraint"] = text
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "M03 QuoteContext.SR01"):
                self.compile()

    def test_state_rules_do_not_depend_on_old_ids_or_local_names(self):
        self.rules["SR02"]["id"] = "FeePolicy"
        self.rules["SR01"]["id"] = "Link"
        b = self.b["B02"]["bindings"]
        b["canReuse"] = b.pop("reusable")
        sources = self.b["B02"]["bindingSources"]
        sources["canReuse"] = sources.pop("reusable")
        for r in self.rules.values():
            r["condition"] = r["condition"].replace("reusable", "canReuse")
        self.assertTrue(self.run_step("E07").reusable)
        self.examples["E07"]["before"]["current"][0]["feeFen"] = [0]
        with self.assertRaisesRegex(ValueError, "invalid precondition state rule FeePolicy"):
            self.run_step("E07")

    def test_state_condition_protects_its_own_constraint_only(self):
        self.rules["SR01"].update(condition="count(current) = 1", constraint='current[1].phase = "Pending"')
        z = self.run_step("E06")
        self.assertEqual(z.states["before"]["SR01"], "not-applicable")
        self.assertEqual(z.states["expectedNextContext"]["SR01"], "satisfied")
        self.rules["SR02"]["constraint"] = 'current[1].phase = "Pending"'
        _, _, gaps = self.compile(gaps=True)
        self.assertTrue(any("QuoteContext.SR02.constraint: unproven read" in x for x in gaps))

    def test_unknown_state_condition_does_not_execute_constraint(self):
        self.rules["SR01"].update(condition='matches(draft.weightText, "unsupported")', constraint="false")
        with self.assertRaisesRegex(ValueError, "E07.before: undecided state rule SR01.*condition"):
            self.run_step("E07")
        self.rules["SR02"]["constraint"] = "false"
        for _ in range(2):
            self.m["rules"].reverse()
            with self.assertRaisesRegex(ValueError, "invalid precondition.*SR01 undecided.*SR02 violated"):
                self.run_step("E07")

    def test_state_failure_before_and_after_and_separate_diagnostics(self):
        e = self.examples["E06"]
        e["expectedNextContext"]["current"][0]["feeFen"] = [0]
        e["expectedNextContext"]["accepted"][0]["conditions"]["weightG"] = 26000
        report = self.report("--example", "E06", status=1)
        self.assertEqual(report["stateResults"]["expectedNextContext"], {"SR01": "violated", "SR02": "violated"})
        self.assertIn("E06.expectedNextContext: violated state rule", report["runtimeError"])
        self.assertNotIn("behaviorResults", report)
        # Removing the two state constraints leaves a witness for all behavior rules.
        self.m["rules"] = [r for r in self.m["rules"] if r["kind"] == "behavior"]
        self.assertEqual(self.run_step("E06").verdict, "satisfied")

    def test_call_proofs_for_both_scopes(self):
        for key, sites in (("E02", ["B01.bindings.stillApplicable"]), ("E03", []), ("E04", []),
                           ("E07", ["B02.bindings.reusable"]), ("E17", ["B02.AR10.constraint"])):
            with self.subTest(key=key):
                report = self.report("--proofs", "--example", key)
                self.assertEqual([item["site"] for item in report["executedCalls"]], sites)
                for proof in report["callProofs"]:
                    self.assertEqual((proof["definition"], proof["status"]), ("DD02", "proven"))
                    self.assertEqual(proof["evidence"][0]["kind"],
                                     "rule-condition" if "AR10" in proof["site"] else "branch-condition")
                    self.assertEqual(len(proof["evidence"]), 4)
                    self.assertIn("editedDraft" if report["behavior"] == "B01" else "before.draft", proof["required"])
                self.assertTrue(all(p["outcome"] == "verified" for p in report["executedCalls"]))

    def test_precondition_cannot_be_borrowed_from_other_draft(self):
        b = self.b["B01"]["bindings"]
        b["weightOK"]["expression"] = "isWeightValid(before.draft.weightText)"
        report = self.report("--example", "E03", status=1)
        self.assertIn("unproven call interpretConditions(editedDraft)", report["gaps"][0])
        self.assertEqual(report["executedCalls"][0]["outcome"], "refuted")
        self.assertIn("M06 DD02", report["runtimeError"])
        self.assertIn("requires", report["runtimeError"])

    def test_satisfied_sample_does_not_prove_unguarded_call(self):
        self.rules["AR10"]["condition"] = "not(reusable)"
        report = self.report("--example", "E06", status=1)
        self.assertEqual(report["verdict"], "satisfied")
        self.assertIn("B02.AR10.constraint: unproven call", report["gaps"][0])
        self.assertEqual(report["executedCalls"][0]["status"], "unproven")

    def test_binding_bypass_and_unrelated_guard_do_not_prove_partial_call(self):
        binding = self.b["B02"]["bindings"]["reusable"]
        binding["expression"] = "interpretConditions(before.draft) = interpretConditions(before.draft)"
        report = self.report("--example", "E04", status=1)
        self.assertEqual(len(report["gaps"]), 2)
        self.assertIn("M06 DD02", report["runtimeError"])

    def test_requires_unknown_retains_reason_and_does_not_run_body(self):
        dd = next(d for d in self.domain["definitions"] if d["id"] == "DD02")
        dd["requires"] = 'matches(draft.weightText, "unsupported")'
        p, _, gaps = self.compile(gaps=True)
        self.assertEqual(len(gaps), 2)
        f = p.functions(quote_step.integer_grams)
        result = f["interpretConditions"](self.examples["E04"]["before"]["draft"])
        self.assertIsInstance(result, semantics.Unknown)
        self.assertIn("unsupported-expression", result.reason)
        report = self.report("--example", "E07", status=1)
        self.assertEqual(report["executedCalls"][0]["outcome"], "undecided")
        self.assertEqual(report["verdict"], "undecided")

    def test_independent_weight_expectation_catches_shared_definition_error(self):
        dd = next(d for d in self.domain["definitions"] if d["id"] == "DD07")
        dd["expression"] = 'if weightText = "0.001" then false else (' + dd["expression"] + ')'
        self.assertTrue(self.run_step("E07").reusable)
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "0.001"):
            replay.compare(self.old, self.m)
