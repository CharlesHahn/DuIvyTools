"""Check the files a built wheel ships.

Two classes of defect reached the 0.7.0 wheel and neither shows up by importing
the package: a template deleted from the sources (``console.html``) and three
``.pyc`` files copied from a stale ``build/lib``. This script fails the build
when either returns, and when a data file the runtime reads is missing.

Usage: python scripts/check_wheel.py dist/duivytools-0.7.0-py3-none-any.whl
"""

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "DuIvyTools" / "DuIvyTools"
PREFIX = "DuIvyTools/DuIvyTools/"

DATA_DIRS = (
    "data/docs",
    "data/gnuplotstyle",
    "data/mdps",
    "data/mplstyle",
    "data/plotlystyle",
    "data/ramachandran",
    "web/templates",
    "web/static",
)

FORBIDDEN = ("templates/console.html",)


def expected_files():
    """Every file the running package reads, as wheel member names."""
    names = set()
    for relative in DATA_DIRS:
        for path in (PACKAGE / relative).rglob("*"):
            if path.is_file():
                names.add(PREFIX + path.relative_to(PACKAGE).as_posix())
    for path in (ROOT / "skills" / "duivytools-skills").rglob("*"):
        if not path.is_file() or path.suffix == ".pyc":
            continue
        relative = path.relative_to(ROOT / "skills" / "duivytools-skills")
        # setup.py deliberately keeps the behaviour evaluation set out of the
        # wheel: it is repository material, not something a user installs.
        if "evals" in relative.parts or "__pycache__" in relative.parts:
            continue
        names.add(PREFIX + "data/skills/duivytools-skills/" + relative.as_posix())
    return names


def check(wheel):
    with zipfile.ZipFile(wheel) as archive:
        members = set(archive.namelist())
    problems = []
    for name in sorted(members):
        if name.endswith(".pyc") or "__pycache__" in name:
            problems.append(f"compiled file shipped: {name}")
        if any(name.endswith(forbidden) for forbidden in FORBIDDEN):
            problems.append(f"deleted file shipped: {name}")
    for name in sorted(expected_files() - members):
        problems.append(f"missing data file: {name}")
    return problems


def main(argv):
    if len(argv) != 1:
        print("usage: python scripts/check_wheel.py <wheel>", file=sys.stderr)
        return 2
    problems = check(argv[0])
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1
    print(f"wheel ok: {argv[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
