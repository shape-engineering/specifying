"""Check the published baggage quote example and its two offline views."""

import json
import re
from html import unescape
from pathlib import Path

import yaml

if __package__:
    from .model_checks import Domain, context_types
else:
    from model_checks import Domain, context_types

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "examples" / "baggage-quote"
BOOK = ROOT / "docs" / "behavior-specification-modeling-handbook.v1.2.html"
FIELDS = ("before", "input", "expectedNextContext", "expectedResponse")


def check(ok, item):
    if not ok:
        raise ValueError(f"Inconsistent reference: {item}")


def index(items):
    result = {row["id"]: row for row in items}
    check(len(result) == len(items), f"duplicate ID in {list(result)}")
    return result


def script(document, name):
    match = re.search(r'<script\b[^>]* id="' + name + r'"[^>]*>(.*?)</script>', document, re.S)
    check(match, name)
    return match.group(1)


def blocks(book, name):
    card = book.split(f'<details id="{name}"', 1)
    check(len(card) == 2, name)
    body = card[1].split("</details>", 1)[0]
    return [unescape(s) for s in re.findall(r"<pre>(.*?)</pre>", body, re.S)]


def check_views(source, model):
    workspace = (CASE / "workspace.html").read_bytes().decode()
    book = BOOK.read_bytes().decode()
    check(script(workspace, "yamlData") == source, "workspace YAML")
    check(json.loads(script(workspace, "model")) == model, "workspace model")
    check(json.loads(script(book, "workspaceSource")) == workspace, "handbook workspace")
    check(json.loads(blocks(book, "originalData")[0]) == model, "handbook model")
    for row in model["rules"]:
        check(blocks(book, row["id"]) == [row["condition"], row["constraint"]], row["id"])
    for row in model["examples"]:
        values = [json.loads(text) for text in blocks(book, row["id"])]
        check(values == [row[k] for k in FIELDS], row["id"])
    for row in model["analysis"]["exercises"]:
        data = json.loads(blocks(book, row["id"])[0])
        check(data == {k: row[k] for k in ("behavior", *FIELDS)}, row["id"])


def check_bindings(model, examples):
    spec, ux = model["specification"], model["uxBindings"]
    behaviors, rules = index(model["behaviors"]), index(model["rules"])
    decisions = index(model["decisions"])
    policies, questions = index(spec["assumptions"]), index(spec["openQuestions"])
    scenes, transitions, paths = (index(ux[k]) for k in ("scenes", "transitions", "scenarios"))
    anchors = index(ux["anchors"])
    check(set(model["intent"]["behaviors"]) == behaviors.keys(), "intent")
    for key, row in decisions.items():
        check(row["intentRef"] == model["intent"]["id"], key)
        check(set(row["policyRefs"]) <= policies.keys(), key)
        check(set(row["questionRefs"]) <= questions.keys(), key)
    for row in [*rules.values(), *model["temporalContracts"]]:
        check(row["decisionRefs"] and set(row["decisionRefs"]) <= decisions.keys(), row["id"])
    check({r for b in behaviors.values() for r in b["ruleRefs"]} == rules.keys(), "ruleRefs")
    for key, row in transitions.items():
        check({row["source"], row["target"]} <= scenes.keys(), key)
        refs = {i for i, e in examples.items() if e["ux"]["transition"] == key}
        check(refs and refs == set(row["exampleRefs"]), key)
    for key, e in examples.items():
        link = e["ux"]
        t, b = transitions[link["transition"]], behaviors[e["behavior"]]
        check(t["behavior"] == b["id"] == anchors[link["anchor"]]["behavior"], key)
        check(link["anchor"] in t["anchors"], key)
        check(link["beforeScenes"] == [t["source"]] and link["afterScenes"] == [t["target"]], key)
        check(set(e["focusRules"]) <= set(b["ruleRefs"]), key)
        check(set(e["input"]) == set(b["signature"]["input"]), key)
    domain = Domain(model["domainModel"])
    used = set()
    steps = 0
    for key, path in paths.items():
        previous, scene = None, path["initialScene"]
        for step in path["steps"]:
            e, t = examples[step["example"]], transitions[step["transition"]]
            check(e["ux"]["transition"] == t["id"] and scene == t["source"], step["id"])
            before, after = context_types(behaviors[e["behavior"]])
            current = domain.scalar(before, e["before"], step["id"])
            check(previous is None or previous == (before, current), step["id"])
            previous = after, domain.scalar(after, e["expectedNextContext"], step["id"])
            scene = t["target"]
            used.add(e["id"])
            steps += 1
    counts = dict(behaviors=len(behaviors), decisions=len(decisions), rules=len(rules),
                  examples=len(examples), scenes=len(scenes), transitions=len(transitions),
                  scenarios=len(paths), steps=steps, frames=steps + len(paths))
    check(counts == model["validation"]["counts"], counts)
    return used


def matches(e, target):
    if e["behavior"] != "B03" or e["input"]["kind"] != "Normal":
        return False
    before, after = e["before"]["current"], e["expectedNextContext"]["current"]
    if not before or not after or before[0]["phase"] != "Pending":
        return False
    submission = before[0]["submission"]
    return (submission["identity"] == e["input"]["submissionIdentity"]
            and submission["conditions"] == target["conditions"]
            and after[0]["submission"] == submission
            and all(after[0][k] == target[k] for k in ("feeFen", "phase")))


def check_evidence(analysis, examples, used):
    targets = index(analysis["boundary"]["targets"])
    exercises = index(analysis["exercises"])
    check(not exercises.keys() & examples.keys(), "exercise IDs")
    check({t["exerciseRef"] for t in targets.values() if "exerciseRef" in t} == exercises.keys(),
          "exercise references")
    total = in_paths = 0
    for key, target in targets.items():
        hits = {i for i, e in examples.items() if matches(e, target)}
        check(hits == set(target["evidence"]), key)
        if "exerciseRef" in target:
            check(matches(exercises[target["exerciseRef"]], target), key)
        total += bool(hits)
        in_paths += bool(hits & used)
    print(f"AC01: {total}/{len(targets)} targets in {len(examples)} examples, "
          f"{in_paths}/{len(targets)} in {len(used)} distinct path examples")


if __name__ == "__main__":
    source = (CASE / "specification.yaml").read_bytes().decode()
    model = yaml.safe_load(source)
    check_views(source, model)
    examples = index(model["examples"])
    used = check_bindings(model, examples)
    check_evidence(model["analysis"], examples, used)
    print("OK: embedded files, handbook entries, references and scenario continuity")
