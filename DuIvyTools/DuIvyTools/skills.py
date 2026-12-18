"""Install the agent skill bundled with DuIvyTools into a project directory.

``dit skills install`` copies the skill shipped with the package into
``<project>/.agents/skills/duivytools-skills``.  The target is always inside
the project the user points at, so the command never writes to the user's home
directory or to any global location.
"""

import argparse
import shutil
import sys
from pathlib import Path

SKILL_NAME = "duivytools-skills"
IGNORED_SKILL_NAMES = {"evals", "__pycache__"}
IGNORED_SKILL_SUFFIXES = (".pyc",)
INSTALL_HINT = (
    "DuIvyTools installation is incomplete: cannot find the bundled "
    f"'{SKILL_NAME}' skill, please reinstall DuIvyTools."
)


def find_skill_source() -> Path:
    """Return the directory holding the skill shipped with this code.

    A wheel carries the skill as package data; a source checkout keeps it at
    the repository root.  The packaged copy wins so an installed DuIvyTools
    always installs the skill that shipped with it.
    """
    package_source = Path(__file__).resolve().parent / "data" / "skills" / SKILL_NAME
    if package_source.is_dir():
        return package_source

    repository_source = (
        Path(__file__).resolve().parents[2] / "skills" / SKILL_NAME
    )
    if repository_source.is_dir():
        return repository_source

    raise FileNotFoundError(INSTALL_HINT)


def _ignore_skill_artifacts(directory: str, names: list) -> set:
    """Skip maintainer-only and cache entries while copying the skill."""
    return {
        name
        for name in names
        if name in IGNORED_SKILL_NAMES or name.endswith(IGNORED_SKILL_SUFFIXES)
    }


def _replace_target(target: Path, expected: Path) -> None:
    """Remove the existing target after proving it is the computed target."""
    if target != expected or target.name != SKILL_NAME:
        raise RuntimeError(
            f"refusing to replace an unexpected path: {target} (expected {expected})"
        )
    if target.is_symlink() or not target.is_dir():
        target.unlink()
    else:
        shutil.rmtree(target)


def install(project, force: bool = False) -> int:
    """Copy the bundled skill into ``<project>/.agents/skills``.

    Returns ``0`` on success and a non-zero code on any refusal, so the CLI
    entry point can forward it to the shell.
    """
    try:
        source = find_skill_source()
    except FileNotFoundError as error:
        print(f"Error -> {error}", file=sys.stderr)
        return 1

    project_path = Path(project).expanduser().resolve()
    if not project_path.is_dir():
        print(
            f"Error -> project directory does not exist: {project_path}",
            file=sys.stderr,
        )
        return 1

    expected = project_path / ".agents" / "skills" / SKILL_NAME
    target = expected
    exists = target.exists() or target.is_symlink()
    if exists and not force:
        print(
            f"Error -> {target} already exists, use `dit skills install --force` "
            "to replace it.",
            file=sys.stderr,
        )
        return 1

    target.parent.mkdir(parents=True, exist_ok=True)
    if exists:
        _replace_target(target, expected)
    shutil.copytree(source, target, ignore=_ignore_skill_artifacts)
    print(f"Installed agent skill to {target}")
    return 0


def main(argv=None) -> int:
    """Entry point for ``dit skills``."""
    parser = argparse.ArgumentParser(
        prog="dit skills",
        description="Manage the agent skill bundled with DuIvyTools.",
        allow_abbrev=False,
    )
    subparsers = parser.add_subparsers(dest="command")
    install_parser = subparsers.add_parser(
        "install",
        help="install the bundled skill into a project",
        description=(
            "Install the bundled skill into "
            "<project>/.agents/skills/duivytools-skills."
        ),
        allow_abbrev=False,
    )
    install_parser.add_argument(
        "--project",
        default=".",
        help="project directory that receives .agents/skills (default: .)",
    )
    install_parser.add_argument(
        "--force",
        action="store_true",
        help="replace an existing .agents/skills/duivytools-skills directory",
    )
    args = parser.parse_args(argv)

    if args.command != "install":
        parser.print_help()
        return 0
    return install(args.project, force=args.force)
