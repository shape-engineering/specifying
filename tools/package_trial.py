"""Build the Tecith trial from local sources without a checkout, data files or a virtualenv."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
NAME = "specifying-tecith-v0.1"


def build():
    target = ROOT / "dist" / (NAME + ".zip")
    target.parent.mkdir(exist_ok=True)
    files = ["requirements.txt", "metamodel/specification.schema.json", "semantics/profile.json",
             "expression-language/grammar.ebnf", "examples/tecith/node-yaml.yaml",
             "examples/tecith/cleared-preview.yaml", "tests/test_trial.py"]
    files.extend(p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "tools").glob("*.py"))
                 if p.name not in {"check_reference.py", "compare_b02.py", "package_trial.py"})
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        archive.write(ROOT / "examples/tecith/README.md", NAME + "/README.md")
        for path in files:
            archive.write(ROOT / path, NAME + "/" + path)
    return target


if __name__ == "__main__":
    print(build())
