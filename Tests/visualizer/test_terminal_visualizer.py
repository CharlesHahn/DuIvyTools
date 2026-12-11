"""Test cases for ``Visualizer/Visualizer_terminal.py``.

The terminal display call is always mocked; no escape sequence is written to
the test process' stdout.
"""

import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pytest

# Ensure source path is in sys.path
SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

import Visualizer.Visualizer_matplotlib as matplotlib_visualizers
import Visualizer.Visualizer_terminal as terminal_visualizer
from Visualizer.terminal_images import TerminalImageError
from Visualizer.Visualizer_terminal import (
    LineTerminal,
    RamachandranTerminal,
    TerminalFinalMixin,
)


@pytest.fixture(autouse=True)
def close_figures():
    """Close figures created by one test case."""
    yield
    plt.close("all")


@pytest.fixture
def line_kwargs():
    """Minimal keyword arguments for LineMatplotlib."""
    return {
        "data_list": [[0.0, 1.0, 2.0]],
        "xdata_list": [[0.0, 1.0, 2.0]],
        "legends": ["line"],
        "xmin": None,
        "xmax": None,
        "ymin": None,
        "ymax": None,
        "xlabel": "x",
        "ylabel": "y",
        "title": "terminal line",
        "x_precision": None,
        "y_precision": None,
        "x_numticks": None,
        "y_numticks": None,
        "highs": [],
        "lows": [],
        "origins": [],
        "alpha": 0.4,
        "legend_location": "inside",
        "legend_ncol": 1,
    }


@pytest.fixture
def line_terminal(line_kwargs):
    """A real LineTerminal backed by the Agg canvas."""
    return LineTerminal(**line_kwargs)


def test_final_renders_figure_when_shown(monkeypatch, line_terminal):
    render = MagicMock()
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)

    line_terminal.final(None, False)

    render.assert_called_once_with(line_terminal.figure)


def test_final_does_not_render_when_noshow(monkeypatch, line_terminal):
    render = MagicMock()
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)

    line_terminal.final(None, True)

    render.assert_not_called()


def test_final_saves_outfig_and_renders(monkeypatch, line_terminal, tmp_path):
    outfig = tmp_path / "figure.png"

    def render_after_save(figure):
        assert outfig.is_file()

    render = MagicMock(side_effect=render_after_save)
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)

    line_terminal.final(str(outfig), False)

    assert outfig.is_file()
    assert outfig.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    render.assert_called_once_with(line_terminal.figure)


def test_final_saves_outfig_without_rendering_when_noshow(
    monkeypatch, line_terminal, tmp_path
):
    render = MagicMock()
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)
    outfig = tmp_path / "figure.png"

    line_terminal.final(str(outfig), True)

    assert outfig.is_file()
    render.assert_not_called()


def test_final_renames_existing_outfig(monkeypatch, line_terminal, tmp_path):
    render = MagicMock()
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)
    monkeypatch.setattr(
        terminal_visualizer,
        "time",
        SimpleNamespace(
            strftime=lambda *args: "20240101000000",
            localtime=lambda: None,
        ),
    )
    existing = tmp_path / "figure.png"
    existing.write_bytes(b"old figure")
    expected_name = (
        f'{".".join(str(existing).split(".")[:-1])}_20240101000000.'
        f'{str(existing).split(".")[-1]}'
    )
    warn = MagicMock()
    line_terminal.warn = warn

    line_terminal.final(str(existing), True)

    assert existing.read_bytes() == b"old figure"
    assert os.path.isfile(expected_name)
    warn.assert_called_once_with(
        f"{existing} is already in current directory, "
        f"save to {expected_name} for instead."
    )
    render.assert_not_called()


def test_final_reports_terminal_error(monkeypatch, line_terminal):
    message = (
        "terminal graphics protocol not detected; "
        "use -eg matplotlib/plotly/plotext/gnuplot or -o to save a file"
    )
    render = MagicMock(side_effect=TerminalImageError(message))
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)

    with pytest.raises(SystemExit):
        line_terminal.final(None, False)

    render.assert_called_once_with(line_terminal.figure)


_TERMINAL_CLASS_MAP = [
    ("LineTerminal", "LineMatplotlib"),
    ("ScatterTerminal", "ScatterMatplotlib"),
    ("StackTerminal", "StackMatplotlib"),
    ("BarTerminal", "BarMatplotlib"),
    ("BoxTerminal", "BoxMatplotlib"),
    ("RamachandranTerminal", "RamachandranMatplotlib"),
    ("ImshowTerminal", "ImshowMatplotlib"),
    ("PcolormeshTerminal", "PcolormeshMatplotlib"),
    ("ThreeDimensionTerminal", "ThreeDimensionMatplotlib"),
    ("ContourTerminal", "ContourMatplotlib"),
]


@pytest.mark.parametrize(("terminal_name", "base_name"), _TERMINAL_CLASS_MAP)
def test_terminal_classes_use_mixin_final_and_matplotlib_base(
    terminal_name, base_name
):
    terminal_class = getattr(terminal_visualizer, terminal_name)
    base_class = getattr(matplotlib_visualizers, base_name)

    assert issubclass(terminal_class, TerminalFinalMixin)
    assert issubclass(terminal_class, base_class)
    assert terminal_class.final is TerminalFinalMixin.final

    mro = terminal_class.__mro__
    assert mro.index(TerminalFinalMixin) < mro.index(base_class)


@pytest.fixture
def rama_kwargs():
    """Minimal Ramachandran keyword arguments with one populated sub-figure."""
    empty = {"phi": [], "psi": [], "res": []}
    return {
        "normals": {
            "General": {"phi": [0, 30, 60], "psi": [0, 30, 60], "res": ["A", "B", "C"]},
            "GLY": dict(empty),
            "PRO": dict(empty),
            "Pre-PRO": dict(empty),
        },
        "outliers": {
            "General": dict(empty),
            "GLY": dict(empty),
            "PRO": dict(empty),
            "Pre-PRO": dict(empty),
        },
        "rama_pref_values": {"General": [[0] * 361 for _ in range(361)]},
        "rama_preferences": {
            "General": {
                "cmap": ["#FFFFFF", "#B3E8FF", "#7FD9FF"],
                "bounds": [0, 0.0005, 0.02, 1],
            }
        },
        "xlabel": "$phi$",
        "ylabel": "$psi$",
        "title": "Ramachandran Test",
        "x_precision": None,
        "y_precision": None,
        "outfig": None,
        "noshow": False,
    }


def test_ramachandran_terminal_renders_its_subfigures(monkeypatch, rama_kwargs):
    render = MagicMock()
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)

    RamachandranTerminal(**rama_kwargs)

    render.assert_called_once()


def test_ramachandran_terminal_show_renders_figure(monkeypatch, rama_kwargs):
    render = MagicMock()
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)
    rama_kwargs["noshow"] = True
    rama = RamachandranTerminal(**rama_kwargs)
    render.assert_not_called()

    rama.show()

    render.assert_called_once_with(rama.figure)


def test_ramachandran_terminal_does_not_render_when_noshow(
    monkeypatch, rama_kwargs
):
    render = MagicMock()
    monkeypatch.setattr(terminal_visualizer, "render_terminal", render)
    rama_kwargs["noshow"] = True

    RamachandranTerminal(**rama_kwargs)

    render.assert_not_called()


def test_ramachandran_matplotlib_show_calls_plt_show(monkeypatch, rama_kwargs):
    rama_kwargs["noshow"] = True
    rama = matplotlib_visualizers.RamachandranMatplotlib(**rama_kwargs)
    plt_show = MagicMock()
    monkeypatch.setattr(matplotlib_visualizers.plt, "show", plt_show)

    rama.show()

    plt_show.assert_called_once_with()
