"""Tests for `dit skills install` and the bundled agent skill.

The installer must copy the repository skill into
``<project>/.agents/skills/duivytools-skills`` without touching the user's
home directory, and it must refuse to overwrite an existing target unless
``--force`` is given.
"""

import os
import sys
from pathlib import Path

import pytest

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

import skills

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_SOURCE = REPO_ROOT / "skills" / skills.SKILL_NAME
IGNORED_TOP_LEVEL = {"evals"}


def _target(project):
    return Path(project) / ".agents" / "skills" / skills.SKILL_NAME


def _files_under(root):
    root = Path(root)
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    }


def _expected_installed_files():
    return {
        relative
        for relative in _files_under(SKILL_SOURCE)
        if relative.split("/")[0] not in IGNORED_TOP_LEVEL
        and "__pycache__" not in relative.split("/")
        and not relative.endswith(".pyc")
    }


def test_find_skill_source_finds_repository_checkout():
    """A source checkout must resolve to the skill at the repository root."""
    source = skills.find_skill_source()

    assert source == SKILL_SOURCE
    assert (source / "SKILL.md").is_file()
    assert (source / "references" / "commands-reference.md").is_file()
    assert (source / "references" / "examples.md").is_file()


def test_install_copies_skill_without_evals(tmp_path, capsys):
    """Installing into a fresh project copies SKILL.md and references only."""
    project = tmp_path / "project"
    project.mkdir()

    assert skills.install(project) == 0

    target = _target(project)
    assert (target / "SKILL.md").is_file()
    assert (target / "references" / "commands-reference.md").is_file()
    assert (target / "references" / "examples.md").is_file()
    assert not (target / "evals").exists()
    assert (target / "SKILL.md").read_bytes() == (
        SKILL_SOURCE / "SKILL.md"
    ).read_bytes()
    assert _files_under(target) == _expected_installed_files()
    assert str(target) in capsys.readouterr().out


def test_install_refuses_existing_target_without_force(tmp_path, capsys):
    """An existing installation is kept intact unless --force is used."""
    project = tmp_path / "project"
    project.mkdir()
    assert skills.install(project) == 0
    target = _target(project)
    (target / "SKILL.md").write_text("local change", encoding="utf-8")
    (target / "local.txt").write_text("keep me", encoding="utf-8")

    assert skills.install(project) != 0

    assert (target / "SKILL.md").read_text(encoding="utf-8") == "local change"
    assert (target / "local.txt").read_text(encoding="utf-8") == "keep me"
    err = capsys.readouterr().err
    assert err.startswith("Error -> ")
    assert "already exists" in err


def test_force_replaces_existing_target(tmp_path):
    """--force replaces exactly the computed target directory."""
    project = tmp_path / "project"
    project.mkdir()
    assert skills.install(project) == 0
    target = _target(project)
    (target / "SKILL.md").write_text("stale", encoding="utf-8")
    (target / "stale.txt").write_text("stale", encoding="utf-8")

    assert skills.install(project, force=True) == 0

    assert not (target / "stale.txt").exists()
    assert (target / "SKILL.md").read_bytes() == (
        SKILL_SOURCE / "SKILL.md"
    ).read_bytes()
    assert _files_under(target) == _expected_installed_files()


def test_install_never_writes_home(tmp_path, monkeypatch):
    """The installer never creates anything under the user's home directory."""
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setenv("HOME", str(home))

    assert skills.install(project) == 0

    assert list(home.iterdir()) == []
    assert _target(project).is_dir()


def test_install_missing_project_fails_without_creating_it(tmp_path, capsys):
    """A missing project directory is an error, not a directory to create."""
    missing = tmp_path / "missing"

    assert skills.install(missing) != 0

    assert not missing.exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("Error -> ")
    assert "does not exist" in captured.err


def test_install_missing_source_reports_error_prefix(monkeypatch, tmp_path, capsys):
    """A broken installation reports the error with the unified prefix."""
    project = tmp_path / "project"
    project.mkdir()

    def _missing():
        raise FileNotFoundError(skills.INSTALL_HINT)

    monkeypatch.setattr(skills, "find_skill_source", _missing)
    assert skills.install(project) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"Error -> {skills.INSTALL_HINT}\n"


def test_main_install_returns_zero(tmp_path):
    """`dit skills install --project <path>` succeeds through main()."""
    project = tmp_path / "project"
    project.mkdir()

    assert skills.main(["install", "--project", str(project)]) == 0

    target = _target(project)
    assert (target / "SKILL.md").is_file()
    assert (target / "references" / "examples.md").is_file()


def test_main_defaults_project_to_current_directory(tmp_path, monkeypatch):
    """Without --project the skill lands in the current working directory."""
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(project)

    assert skills.main(["install"]) == 0

    assert _target(project).is_dir()
    assert list(home.iterdir()) == []


def test_main_force_flag_replaces_target(tmp_path):
    """`--force` is accepted by the install subcommand."""
    project = tmp_path / "project"
    project.mkdir()
    assert skills.main(["install", "--project", str(project)]) == 0
    stale = _target(project) / "stale.txt"
    stale.write_text("stale", encoding="utf-8")

    assert (
        skills.main(["install", "--project", str(project), "--force"]) == 0
    )

    assert not stale.exists()


def test_main_without_subcommand_prints_help(capsys):
    """`dit skills` with no subcommand prints the install help."""
    assert skills.main([]) == 0

    assert "install" in capsys.readouterr().out


def test_run_skills_entry_point(tmp_path):
    """The DIT special entry forwards to the installer in-process."""
    from DIT import _run_skills

    project = tmp_path / "project"
    project.mkdir()

    assert _run_skills(["install", "--project", str(project)]) == 0

    assert (_target(project) / "SKILL.md").is_file()


def test_main_rejects_abbreviated_options(capsys):
    """Grammar parsers do not accept abbreviated long options."""
    with pytest.raises(SystemExit) as caught:
        skills.main(["--hel"])
    assert caught.value.code == 2
    assert "unrecognized arguments: --hel" in capsys.readouterr().err


def test_install_rejects_abbreviated_flags(capsys):
    """The install subcommand also rejects abbreviated long options."""
    with pytest.raises(SystemExit) as caught:
        skills.main(["install", "--proj", "somewhere"])
    assert caught.value.code == 2
    assert "unrecognized arguments: --proj" in capsys.readouterr().err
