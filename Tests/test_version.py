"""One version, printed by ``dit --version`` and read by ``setup.py``.

The number used to live in the banner, in ``setup.py`` and in several documents.
A release now changes ``DuIvyTools/DuIvyTools/version.py`` only.
"""

import pathlib
import re
import sys

import pytest

from DIT import DIT
from version import __version__

ROOT = pathlib.Path(__file__).resolve().parents[1]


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


def test_setup_reads_the_version_instead_of_repeating_it():
    source = (ROOT / "setup.py").read_text(encoding="utf-8")
    assert "VERSION_FILE" in source
    assert not re.search(r'^__version__\s*=\s*"', source, re.MULTILINE)
    assert (ROOT / "DuIvyTools" / "DuIvyTools" / "version.py").is_file()
