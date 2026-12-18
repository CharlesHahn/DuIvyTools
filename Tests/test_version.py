"""Single-source version and version metadata consistency tests.

The runtime version lives only in ``DuIvyTools/DuIvyTools/version.py``. These
tests keep ``dit --version``, the banner, ``setup.py``, both Sphinx configs,
the package docstrings and the skill README in sync with it.
"""

import ast
import pathlib
import re
import sys

import pytest

from DIT import DIT
from version import __version__

ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "DuIvyTools" / "DuIvyTools" / "version.py"
MINOR_VERSION = ".".join(__version__.split(".")[:2])

_SAFE_IMPORT_ROOTS = {"os", "pathlib", "re", "shutil"}


def _exec_selected_assignments(path, targets):
    """Execute only safe stdlib imports and selected assignments from a script."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    body = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            if all(
                alias.name.split(".")[0] in _SAFE_IMPORT_ROOTS for alias in node.names
            ):
                body.append(node)
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in _SAFE_IMPORT_ROOTS:
                body.append(node)
        elif isinstance(node, ast.Assign):
            names = {target.id for target in node.targets if isinstance(target, ast.Name)}
            if names and names <= targets:
                body.append(node)
    module = ast.Module(body=body, type_ignores=[])
    namespace = {"__file__": str(path)}
    exec(compile(module, str(path), "exec"), namespace)
    return namespace


def _module_docstring(relative_path):
    path = ROOT / relative_path
    return (
        ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)))
        or ""
    )


def test_version_flag_prints_the_package_version(capsys):
    old = sys.argv
    sys.argv = ["dit", "--version"]
    try:
        with pytest.raises(SystemExit) as caught:
            DIT().run()
    finally:
        sys.argv = old
    assert caught.value.code in (0, None)
    assert capsys.readouterr().out == f"dit {__version__}\n"


def test_banner_carries_the_same_version():
    assert f"/*v{__version__}" in DIT().welcome_info


def test_docs_configs_read_the_version_from_the_single_source():
    for relative in ("docs/conf.py", "docs_en/conf.py"):
        path = ROOT / relative
        source = path.read_text(encoding="utf-8")
        assert "version.py" in source, relative
        assert "0.7.0" not in source, relative
        assert not re.search(
            r"^\s*(?:version|release)\s*=\s*['\"]", source, re.MULTILINE
        ), relative
        namespace = _exec_selected_assignments(
            path, {"_VERSION_FILE", "version", "release"}
        )
        assert namespace["version"] == __version__, relative
        assert namespace["release"] == __version__, relative


def test_package_docstring_reports_the_current_version():
    docstring = _module_docstring("DuIvyTools/DuIvyTools/__init__.py")
    assert f"v{__version__}" in docstring
    assert "0.7.0" not in docstring


def test_top_level_package_docstring_describes_the_current_package():
    docstring = _module_docstring("DuIvyTools/__init__.py")
    for layer in ("Commands", "FileParser", "Visualizer", "web"):
        assert layer in docstring
    assert "DuIvyTools_old" not in docstring
    assert "two DuIvyTools" not in docstring
    assert "dito" not in docstring


def test_skills_readme_targets_the_current_minor_release():
    source = (ROOT / "skills" / "README.md").read_text(encoding="utf-8")
    assert f"DuIvyTools v{MINOR_VERSION}.x" in source
    assert "0.7.x" not in source
    assert "0.7.0" not in source


def test_setup_reads_the_version_instead_of_repeating_it():
    setup_path = ROOT / "setup.py"
    source = setup_path.read_text(encoding="utf-8")
    assert "VERSION_FILE" in source
    assert not re.search(r'^__version__\s*=\s*"', source, re.MULTILINE)
    assert re.search(r"version\s*=\s*__version__", source)
    namespace = _exec_selected_assignments(
        setup_path, {"VERSION_FILE", "__version__", "TEST_REQUIRES"}
    )
    assert namespace["__version__"] == __version__
    assert pathlib.Path(namespace["VERSION_FILE"]) == VERSION_FILE
    assert {"pytest", "httpx", "setuptools"} <= set(namespace["TEST_REQUIRES"])
