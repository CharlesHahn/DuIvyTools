"""The figure format list is probed from matplotlib, never pinned in a table.

matplotlib gained and lost formats across releases (webp in 3.6, gif fixed in
3.11, avif in 3.11) and Pillow decides whether the raster ones exist at all, so a
hard coded list would offer suffixes the user's build cannot save. The probe asks
the installed matplotlib instead, and these tests pin that contract down:

* the probe returns only names matplotlib itself reports, minus the debug dumps
  no viewer can open, and it starts with ``png`` so the default never moves;
* a matplotlib that cannot be imported yields nothing, and the caller falls back
  on the candidate list instead of offering an empty select;
* the two tables the browser repeats -- the fallback list and the document list --
  are still the ``core`` tuples, so a format added there arrives in the script.

No figure is drawn here: the classification and the fallback are pure data.
"""

import importlib
import os
import re
import sys
import types

import pytest

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

# ``Tests/web`` must not shadow the DIT ``web`` package, so the source package is
# registered under a private alias whose ``__path__`` points at it.
PACKAGE = "dit_web_format_probe"
_package = types.ModuleType(PACKAGE)
_package.__path__ = [os.path.join(SRC_PATH, "web")]
sys.modules.setdefault(PACKAGE, _package)

app_module = importlib.import_module(f"{PACKAGE}.app")
core = importlib.import_module(f"{PACKAGE}.core")
formats = importlib.import_module(f"{PACKAGE}.formats")


@pytest.fixture(autouse=True)
def _cold_probe():
    """A cached probe would hide a monkeypatched matplotlib, so cool it down."""
    formats.supported_formats.cache_clear()
    yield
    formats.supported_formats.cache_clear()


def test_the_probe_returns_only_names_matplotlib_reports():
    from matplotlib.figure import FigureCanvasBase

    reported = set(FigureCanvasBase.get_supported_filetypes())

    probed = formats.supported_formats()

    assert probed, "the probe offered no format at all"
    assert set(probed) <= reported


def test_the_probe_starts_with_png_so_the_default_never_moves():
    probed = formats.supported_formats()

    assert probed[0] == "png"


def test_the_probe_hides_the_bitmaps_no_viewer_can_open():
    probed = set(formats.supported_formats())

    assert "raw" not in probed
    assert "rgba" not in probed


@pytest.mark.skipif(
    formats.tex_engine() is not None, reason="a TeX engine is installed"
)
def test_pgf_is_hidden_without_a_tex_engine():
    """matplotlib lists pgf but saving it needs a TeX install."""
    assert "pgf" not in formats.supported_formats()


def test_every_probed_name_is_a_known_candidate():
    """The request layer validates against the candidate list, so it must cover."""
    assert set(formats.supported_formats()) <= set(core.FIGURE_FORMATS)


def test_the_script_keeps_the_two_lists_of_core():
    """The browser repeats two suffix tables, so they must not drift.

    ``FORMATS`` is only the fallback for a page without the payload, and
    ``DOCUMENT_FORMATS`` decides image versus download card. Both are copies of
    a ``core`` tuple, and a format added there has to arrive here too.
    """
    script = (app_module.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    fallbacks = re.search(r"var FORMATS = \[(.*?)\];", script, re.S)
    documents = re.search(r"var DOCUMENT_FORMATS = \[(.*?)\];", script, re.S)
    assert fallbacks, "FORMATS is gone from app.js"
    assert documents, "DOCUMENT_FORMATS is gone from app.js"
    assert tuple(re.findall(r"'([a-z]+)'", fallbacks.group(1))) == core.FIGURE_FORMATS
    assert set(re.findall(r"'([a-z]+)'", documents.group(1))) == {
        suffix.lstrip(".") for suffix in core.ARTIFACT_DOCUMENT_SUFFIXES
    }


def test_an_unimportable_matplotlib_offers_nothing(monkeypatch):
    """The import of the submodule is what the probe depends on."""
    monkeypatch.setitem(sys.modules, "matplotlib.figure", None)

    assert formats.supported_formats() == ()


def test_the_caller_falls_back_on_the_candidate_list(monkeypatch):
    """A broken install keeps the historical list rather than an empty select."""
    monkeypatch.setattr(formats, "supported_formats", lambda: ())

    assert app_module._probed_formats() == core.FIGURE_FORMATS


def test_a_probed_format_reaches_the_output_name(tmp_path):
    """The suffix of ``-o`` is the requested format, so the probe must allow it."""
    if "webp" not in formats.supported_formats():
        pytest.skip("this matplotlib build cannot write webp")

    argv = core.build_argv(
        core.COMMANDS["xvg_show"],
        {"input": [str(tmp_path / "gyrate.xvg")]},
        tmp_path,
        "webp",
    )
    output = argv[argv.index("-o") + 1]

    assert os.path.basename(output) == "xvg_show.webp"
