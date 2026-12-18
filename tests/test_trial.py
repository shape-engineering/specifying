"""The trial works from an external directory and has no fixed behavior or rule identifiers."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest

from tools import check_spec, step_checks


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/tecith/node-yaml.yaml"


class Trial(unittest.TestCase):
    def setUp(self):
        self.model = check_spec.load(EXAMPLE)

    def cli(self, tool, *args, code=0):
        result = subprocess.run([sys.executable, str(ROOT / "tools" / tool), str(EXAMPLE), *args],
                                cwd=EXAMPLE.parent, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return result.stdout

    def test_trial(self):
        ok = self.cli("check_spec.py", "--run")
        self.assertEqual(ok.count("step=satisfied"), 2)
        self.assertNotIn("AR08", ok)
        bad = self.cli("check_spec.py", "--run", "--candidate", "cleared-preview.yaml", code=1)
        self.assertEqual(bad.count("  violated "), 1)
        self.assertIn("violated KeepPreview", bad)
        self.assertIn("count(input.parsedText) = 0", bad)
        report = json.loads(self.cli("check_expressions.py", "--binding", "invalid", "--example", "Corrected"))
        self.assertEqual(set(report["review"]["rules"]), {"KeepDraft", "KeepPreview", "ShowError"})
        self.assertEqual(report["executedReads"][0]["outcome"], "verified")
        self.assertEqual(report["behaviorResults"]["KeepPreview"], "not-applicable")

    def test_empty_text_is_a_successful_parse(self):
        e = self.model["examples"][1]
        e["input"]["parsedText"] = [""]
        e["expectedNextContext"]["previewText"] = ""
        check_spec.validate(self.model)
        with redirect_stdout(StringIO()):
            self.assertTrue(step_checks.run(self.model))

    def test_fail_closed_on_missing_evidence_or_unsupported_features(self):
        for change, reason in ((lambda m: m.pop("examples"), "no examples"),
                               (lambda m: m["specification"].update(semanticsVersion="0.6"), "semanticsVersion"),
                               (lambda m: m["specification"].update(expressionLanguage="other"), "metamodel"),
                               (lambda m: m["behaviors"][0]["signature"]["outcome"].update(
                                   independentResponses="Alert"), "responses")):
            model = check_spec.load(EXAMPLE)
            change(model)
            with self.assertRaisesRegex(ValueError, reason):
                step_checks.run(model)

    def test_unordered_fields_cannot_be_compared_as_lists_through_a_record(self):
        self.model["domainModel"]["structuralViews"]["Editor"]["tags"] = "RawText[0..*]; order immaterial"
        for e in self.model["examples"]:
            e["before"]["tags"] = ["a", "b"]
            e["expectedNextContext"]["tags"] = ["b", "a"]
        self.model["rules"][0]["constraint"] = "after = before"
        check_spec.validate(self.model)
        with self.assertRaisesRegex(ValueError, "require ordered collections"):
            step_checks.run(self.model)

    def test_no_applicable_rule_is_reported(self):
        self.model["rules"] = self.model["rules"][:3]
        self.model["behaviors"][0]["ruleRefs"] = [r["id"] for r in self.model["rules"]]
        self.model["examples"][1].pop("focusRules")
        check_spec.validate(self.model)
        with redirect_stdout(StringIO()) as out:
            self.assertFalse(step_checks.run(self.model))
        self.assertIn("Corrected step=no-applicable-rule", out.getvalue())

    def test_state_rules_are_evaluated_outside_the_behavior_scope(self):
        self.model["rules"].append(dict(id="Visible", kind="state", contextType="Editor",
                                        condition="true", constraint="not(errorVisible)"))
        check_spec.validate(self.model)
        with redirect_stdout(StringIO()) as out:
            self.assertFalse(step_checks.run(self.model))
        self.assertIn("Invalid.expectedNextContext: violated state rule Visible", out.getvalue())
        self.assertIn("Corrected.before: invalid precondition state rule Visible", out.getvalue())
