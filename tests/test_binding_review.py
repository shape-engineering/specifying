"""Check binding provenance, impact, guard identity and drift against v0.10."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import unittest
from unittest.mock import patch

from tools import baggage_b02, binding_analysis, check_expressions, check_spec, compare_b02 as replay


class BindingReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = check_spec.load(replay.ROOT / replay.SCOPES["specification"])
        cls.current = check_spec.load(replay.ROOT / replay.BINDINGS["specification"])

    def setUp(self):
        self.model = deepcopy(self.current)
        self.behaviors = {b["id"]: b for b in self.model["behaviors"]}
        self.name = "hasMatchingPendingQuote"
        self.submit = self.behaviors["B02"]

    def review(self, scope="B02", **kwargs):
        check_spec.validate(self.model)
        _, program, _, gaps = baggage_b02.prepare(self.model, scope)
        self.assertFalse(gaps)
        return binding_analysis.review(self.model, program, **kwargs)

    def report(self, *args, status=0):
        with patch.object(check_spec, "load", return_value=self.model), \
                patch("sys.argv", ["check_expressions", "model", *args]), redirect_stdout(StringIO()) as out:
            self.assertEqual(check_expressions.main(), status)
        return json.loads(out.getvalue())

    def test_migration_and_discriminating_cases(self):
        self.assertEqual(self.old["examples"], self.current["examples"])
        with redirect_stdout(StringIO()) as log:
            replay.compare(self.old, self.model)
            replay.review_bindings(self.old, self.model)
        for marker in ("120 common", "77 common", "E02-Pending", "E07-Gold", "X-B02-duplicate-Gold",
                       "removed Pending", "partial AR08", "wrong draft"):
            self.assertIn(marker, log.getvalue())

    def test_exact_calls_not_available_or_transitive_definitions(self):
        for refs in (["DD03"], ["DD02"], ["DD02", "DD04", "DD01"], []):
            with self.subTest(refs=refs), self.assertRaisesRegex(ValueError, r"M06 B02.bindingSources.*missing.*extra"):
                self.submit["bindingSources"][self.name]["definitionRefs"] = refs
                self.review()
        self.submit["bindingSources"].pop(self.name)
        with self.assertRaisesRegex(ValueError, "missing .*DD02.*DD04"):
            self.review()

    def test_dead_calls_count_but_builtins_do_not(self):
        b = self.submit["bindings"]["memberOK"]
        b["expression"] = "if true then isMembershipValid(before.draft.membership) else not(isWeightValid(before.draft.weightText))"
        with self.assertRaisesRegex(ValueError, "missing .*DD07"):
            self.review()
        self.submit["bindingSources"]["memberOK"]["definitionRefs"].append("DD07")
        refs = self.review()["bindings"]["memberOK"]["dependencies"]
        self.assertEqual(refs["directDefinitions"], ["DD06", "DD07"])
        self.assertIn("DD06", refs["definitions"])

    def test_direct_and_transitive_edges_are_scoped_and_separate(self):
        view = self.report("--binding", "draftOK")["review"]
        impacts = view["bindings"]["draftOK"]["affectedRules"]
        self.assertEqual(set(impacts), {"AR05", "AR07", "AR08", "AR09", "AR10", "AR11", "AR20", "AR23"})
        self.assertEqual(impacts["AR08"]["condition"], {"direct": False, "via": [self.name]})
        self.assertEqual(impacts["AR10"]["condition"], {"direct": True, "via": [self.name]})
        self.assertEqual(len(view["candidateExamples"]), 11)
        self.assertIn("E07", view["bindings"]["draftOK"]["focusExamples"])
        self.assertEqual(view["definitions"]["DD01"]["directDefinitions"], ["DD06", "DD07"])
        self.assertEqual(view["bindings"]["memberOK"]["affectedRules"],
                         {"AR07": {"constraint": {"direct": False, "via": ["invalidFields"]}}})
        self.assertFalse(self.review(rule="SR02")["bindings"])
        edit = self.review("B01", binding="editedDraft")
        self.assertEqual(set(edit["rules"]), {"AR03", "AR19"})
        self.assertEqual(set(edit["bindings"]), {"editedDraft", "draftOK", "currentMatchesEditedDraft"})

    def test_rule_expansion_does_not_change_runtime_or_inline_functions(self):
        report = self.report("--rule", "AR08", "--example", "E07")
        self.assertEqual(len(report["executedCalls"]), 1)
        view = report["review"]
        self.assertEqual(set(view["bindings"]), {"draftOK", self.name})
        row = view["rules"]["AR08"]
        self.assertEqual(row["condition"], self.name)
        self.assertEqual(row["expandedCondition"], '(if ((count(before.current) = 1) and '
                         'isDraftAdmissible(before.draft)) then ((before.current[1].phase = "Pending") and '
                         'equivalentConditions(interpretConditions(before.draft), '
                         'before.current[1].submission.conditions)) else false)')
        self.assertEqual(row["decisionRefs"], ["D04", "D05"])
        self.assertIn("Q04", view["decisions"]["D04"]["questionRefs"])

    def test_review_surfaces_policy_literals_and_suspect_decisions(self):
        b = self.submit["bindings"][self.name]
        b["expression"] = b["expression"].replace("then ", 'then before.draft.membership = "Regular" and ')
        src = self.submit["bindingSources"][self.name]
        src["decisionRefs"] = ["D06"]
        report = self.review()["bindings"][self.name]
        self.assertIn({"kind": "check-decision-source", "rule": "AR08"}, report["reviewNotes"])
        test = next(t for t in report["literalTests"] if "Regular" in t["expression"])
        self.assertEqual(b["expression"][slice(*test["span"])], 'before.draft.membership = "Regular"')
        del src["decisionRefs"]
        self.assertIn({"kind": "missing-decision"}, self.review()["bindings"][self.name]["reviewNotes"])

    def test_record_argument_identity_is_preserved_in_proofs(self):
        proof, = self.report("--example", "E02")["callProofs"]
        self.assertEqual(proof["required"], "isDraftAdmissible(editedDraft)")
        self.assertEqual([e["kind"] for e in proof["evidence"]], ["branch-condition", "binding"])
        self.assertEqual(proof["status"], "proven")
        edit = self.behaviors["B01"]["bindings"]
        edit["otherDraft"] = deepcopy(edit["editedDraft"])
        edit["draftOK"]["expression"] = "isDraftAdmissible(otherDraft)"
        report = self.report("--example", "E02", status=1)
        self.assertEqual(report["callProofs"][0]["status"], "unproven")
        self.assertEqual(report["executedCalls"][0]["outcome"], "verified")

    def test_wrong_input_reports_static_and_runtime_evidence(self):
        self.behaviors["B01"]["bindings"]["draftOK"]["expression"] = "isDraftAdmissible(before.draft)"
        report = self.report("--example", "E03", status=1)
        self.assertIn("need isDraftAdmissible(editedDraft)", report["gaps"][0])
        self.assertIn("M06 DD02", report["runtimeError"])
        self.assertEqual(report["executedCalls"][0]["outcome"], "refuted")
