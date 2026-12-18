import copy
import io
from contextlib import redirect_stdout
from pathlib import Path
import subprocess
import sys
import unittest

from tools import baggage_b02, check_spec


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples" / "baggage-quote" / "specification.yaml"
NEGATIVE = SOURCE.parent / "review" / "b02-duplicate.yaml"


class SubmitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = check_spec.load(SOURCE)

    def setUp(self):
        self.model = copy.deepcopy(self.source)
        self.submit = next(b for b in self.model["behaviors"] if b["id"] == "B02")
        self.rules = {r["id"]: r for r in self.model["rules"] if r["id"] in self.submit["ruleRefs"]}
        self.examples = {e["id"]: e for e in self.model["examples"] if e["behavior"] == "B02"}

    def test_all_submit_examples(self):
        self.assertEqual(len(self.examples), 11)
        with redirect_stdout(io.StringIO()):
            self.assertTrue(baggage_b02.review(self.model))

    def test_same_click_different_phase(self):
        waiting, completed = self.examples["E07"], self.examples["E17"]
        self.assertEqual(waiting["input"], completed["input"])
        reusable, results = baggage_b02.judge(waiting, self.rules)
        self.assertTrue(reusable)
        self.assertEqual(results["AR08"], "satisfied")
        self.assertEqual(results["AR09"], "not-applicable")
        reusable, results = baggage_b02.judge(completed, self.rules)
        self.assertFalse(reusable)
        self.assertEqual(results["AR08"], "not-applicable")
        for rid in ("AR09", "AR10", "AR11"):
            self.assertEqual(results[rid], "satisfied")

    def test_new_identity_is_not_a_literal(self):
        e = self.examples["E17"]
        after = e["expectedNextContext"]
        for item in (after["accepted"][1], after["current"][0]["submission"]):
            item["identity"] = "any-fresh-id"
        check_spec.validate(self.model)
        self.assertEqual(baggage_b02.judge(e, self.rules)[1]["AR09"], "satisfied")
        after["current"][0]["submission"] = after["accepted"][0]
        self.assertEqual(baggage_b02.judge(e, self.rules)[1]["AR09"], "violated")

    def test_counterexample_rejects_only_ar08(self):
        candidate = check_spec.load(NEGATIVE)
        self.assertEqual(candidate["before"], self.examples["E07"]["before"])
        self.assertEqual(candidate["input"], self.examples["E07"]["input"])
        self.model["examples"].append(candidate)
        check_spec.validate(self.model)
        reusable, results = baggage_b02.judge(candidate, self.rules)
        self.assertTrue(reusable)
        self.assertEqual([r for r, v in results.items() if v == "violated"], ["AR08"])
        self.assertNotIn("undecided", results.values())

    def test_previous_accepted_record_must_survive_even_if_count_is_unchanged(self):
        e = self.examples["E07"]
        for key, identity in (("before", "historical"), ("expectedNextContext", "replacement")):
            item = copy.deepcopy(e[key]["accepted"][0])
            item["identity"] = identity
            e[key]["accepted"].append(item)
        _, results = baggage_b02.judge(e, self.rules)
        self.assertEqual(results["AR08"], "satisfied")
        self.assertEqual(results["AR-S01"], "violated")

    def test_equivalent_draft_and_broken_reference(self):
        e = self.examples["E07"]
        e["before"]["draft"]["weightText"] = "25.300"
        self.assertTrue(baggage_b02.judge(e, self.rules)[0])
        e["before"]["current"][0]["submission"]["identity"] = "missing"
        with self.assertRaisesRegex(ValueError, "M03 E07.before"):
            baggage_b02.judge(e, self.rules)

    def test_mutated_rule_and_unrecognized_expression(self):
        e = self.examples["E07"]
        self.rules["AR08"]["constraint"] += " + 1"
        self.assertEqual(baggage_b02.judge(e, self.rules)[1]["AR08"], "violated")
        self.rules["AR08"]["constraint"] = "otherPredicate()"
        self.assertEqual(baggage_b02.judge(e, self.rules)[1]["AR08"], "undecided")
        with redirect_stdout(io.StringIO()):
            self.assertFalse(baggage_b02.review(self.model))

    def test_changed_binding_is_executed_without_falling_back_to_v06(self):
        self.submit["bindings"]["reusable"] = "false"
        _, program, invariants, gaps = baggage_b02.prepare(self.model)
        self.assertFalse(gaps)
        step = baggage_b02.assess(self.examples["E07"], program, invariants)
        self.assertFalse(step.reusable)
        self.assertEqual(step.results["AR08"], "not-applicable")
        self.assertEqual(step.results["AR09"], "violated")

    def test_cli_rejects_candidate(self):
        result = subprocess.run([sys.executable, str(ROOT / "tools/check_spec.py"), str(SOURCE),
                                 "--b02", "--candidate", str(NEGATIVE)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("X-B02-duplicate", result.stdout)
        self.assertIn("violated AR08 [D04,D05]", result.stdout)
        self.assertEqual(result.stderr, "")
