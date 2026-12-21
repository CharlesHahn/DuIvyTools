"""
Test cases for agrCommands.py module.

Tests for:
- agr_show: visualize Grace agr datasets as lines
"""

import os
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")

import pytest
from unittest.mock import MagicMock

# Ensure source path is in sys.path
SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

import Commands.amberHelpers as amberHelpers
from Commands.agrCommands import agr_show
from FileParser.agrParser import AGR

FIXTURE_DIR = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "fixtures", "amber", "cpptraj")
)


def fixture_path(name: str) -> str:
    """return the real path of a cpptraj fixture file"""
    return os.path.join(FIXTURE_DIR, name)


class MockParameters:
    """Mock Parameters class for testing."""

    def __init__(self, **kwargs):
        self.input = kwargs.get("input", [])
        self.output = kwargs.get("output", None)
        self.noshow = kwargs.get("noshow", False)
        self.columns = kwargs.get("columns", [])
        self.legends = kwargs.get("legends", None)
        self.begin = kwargs.get("begin", None)
        self.end = kwargs.get("end", None)
        self.dt = kwargs.get("dt", 1)
        self.xlabel = kwargs.get("xlabel", None)
        self.ylabel = kwargs.get("ylabel", None)
        self.title = kwargs.get("title", None)
        self.engine = kwargs.get("engine", "matplotlib")
        self.xshrink = kwargs.get("xshrink", 1.0)
        self.yshrink = kwargs.get("yshrink", 1.0)
        self.xplus = kwargs.get("xplus", 0.0)
        self.yplus = kwargs.get("yplus", 0.0)
        self.xmin = kwargs.get("xmin", None)
        self.xmax = kwargs.get("xmax", None)
        self.ymin = kwargs.get("ymin", None)
        self.ymax = kwargs.get("ymax", None)
        self.x_precision = kwargs.get("x_precision", None)
        self.y_precision = kwargs.get("y_precision", None)
        self.x_numticks = kwargs.get("x_numticks", None)
        self.y_numticks = kwargs.get("y_numticks", None)
        self.alpha = kwargs.get("alpha", None)
        self.legend_location = kwargs.get("legend_location", None)
        self.legend_ncol = kwargs.get("legend_ncol", 1)
        self.showMV = kwargs.get("showMV", "")
        self.windowsize = kwargs.get("windowsize", 50)
        self.confidence = kwargs.get("confidence", 0.95)
        self.csv = kwargs.get("csv", None)


@pytest.fixture(autouse=True)
def close_figures():
    """close the matplotlib figures created by one test case"""
    import matplotlib.pyplot as plt

    yield
    plt.close("all")


def capture_visualizer(monkeypatch, module, class_name):
    """record the kwargs passed to a visualizer class while really drawing

    The real visualizer is still instantiated, so the output figure is really
    generated; the returned list contains the kwargs of each instantiation.

    Args:
        monkeypatch: the pytest monkeypatch fixture
        module: the module which holds the visualizer class
        class_name (str): the name of the visualizer class

    Returns:
        List[dict]: the recorded kwargs
    """
    captured = []
    real_class = getattr(module, class_name)

    class Wrapper:
        def __init__(self, **kwargs):
            captured.append(kwargs)
            self._impl = real_class(**kwargs)

        def final(self, outfig, noshow):
            self._impl.final(outfig, noshow)

    monkeypatch.setattr(module, class_name, Wrapper)
    return captured


class TestAgrShow:
    """Test cases for the agr_show command."""

    def test_grace_single_default(self, tmp_path, monkeypatch):
        """Test that all four datasets of the single agr file are shown."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        output = tmp_path / "grace_single.png"
        parm = MockParameters(
            input=[fixture_path("grace_single.agr")],
            output=str(output),
            noshow=True,
        )
        agr_show(parm)()

        assert output.exists()
        assert len(captured) == 1
        kwargs = captured[0]
        assert len(kwargs["data_list"]) == 4
        assert kwargs["legends"] == ["d1-13", "d3-11", "d5-9", "v1"]
        assert len(kwargs["data_list"][0]) == 50
        assert kwargs["xdata_list"][0][0] == 1.0
        assert kwargs["xlabel"] == "Frame"
        assert kwargs["ylabel"] == ""
        assert kwargs["title"] == ""

    def test_selected_set_indexs_are_one_based(self, tmp_path, monkeypatch):
        """Test `-c 1,3`, which selects the first and the third datasets."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        output = tmp_path / "grace_single_13.png"
        parm = MockParameters(
            input=[fixture_path("grace_single.agr")],
            columns=[[1, 3]],
            output=str(output),
            noshow=True,
        )
        agr_show(parm)()

        assert output.exists()
        assert len(captured) == 1
        kwargs = captured[0]
        assert len(kwargs["data_list"]) == 2
        assert kwargs["legends"] == ["d1-13", "d5-9"]

    def test_multi_file_legends_carry_file_name(self, tmp_path, monkeypatch):
        """Test that multiple input files are distinguished by file name."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        agrfile = fixture_path("grace_single.agr")
        output = tmp_path / "grace_multi_file.png"
        parm = MockParameters(
            input=[agrfile, agrfile],
            output=str(output),
            noshow=True,
        )
        agr_show(parm)()

        assert output.exists()
        assert len(captured) == 1
        kwargs = captured[0]
        assert len(kwargs["data_list"]) == 8
        assert len(kwargs["legends"]) == 8
        # DIT normalises backslashes while it handles mathtext, so a Windows path
        # reaches the figure with forward slashes; os.sep keeps this portable.
        expected = f" - {agrfile}".replace(os.sep, "/")
        for legend in kwargs["legends"]:
            assert legend.endswith(expected)

    def test_csv_long_format(self, tmp_path):
        """Test the long format csv output of agr_show."""
        csv_file = tmp_path / "grace_single.csv"
        parm = MockParameters(
            input=[fixture_path("grace_single.agr")],
            csv=str(csv_file),
            noshow=True,
        )
        agr_show(parm)()

        assert csv_file.exists()
        lines = csv_file.read_text().splitlines()
        assert lines[0] == "legend,x,y"
        ## four datasets, 50 points each
        assert len(lines) == 1 + 4 * 50
        assert lines[1].split(",")[0] == "d1-13"

    def test_csv_yerror_follows_begin_slice(self, tmp_path):
        """Test that the yerror column is cut by begin/end/dt just like the data."""
        agr_file = tmp_path / "xydy.agr"
        agr_file.write_text(
            "@with g0\n"
            '@ title "xydy test"\n'
            "@target G0.S0\n"
            "@type xydy\n"
            '@s0 legend "set1"\n'
            "1 1.0 0.1\n"
            "2 2.0 0.2\n"
            "3 3.0 0.3\n"
            "4 4.0 0.4\n"
            "&\n"
        )
        csv_file = tmp_path / "xydy.csv"
        parm = MockParameters(
            input=[str(agr_file)],
            columns=[[1]],
            begin=1,
            dt=1,
            csv=str(csv_file),
            noshow=True,
        )
        agr_show(parm)()

        assert csv_file.exists()
        lines = csv_file.read_text().splitlines()
        assert lines[0] == "legend,x,y,yerror"
        assert len(lines) == 1 + 3
        ## begin=1 drops the first point, so the first line carries the yerror 0.2
        assert lines[1].split(",") == [
            "set1",
            "2.00000000",
            "2.00000000",
            "0.20000000",
        ]

    def test_moving_average_ci(self, tmp_path, monkeypatch):
        """Test the moving averages with confidence intervals."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        output = tmp_path / "grace_single_ci.png"
        parm = MockParameters(
            input=[fixture_path("grace_single.agr")],
            columns=[[1]],
            showMV="CI",
            windowsize=10,
            confidence=0.95,
            output=str(output),
            noshow=True,
        )
        agr_show(parm)()

        assert output.exists()
        kwargs = captured[0]
        assert len(kwargs["highs"][0]) == len(kwargs["data_list"][0])

    @pytest.mark.parametrize("band", ["SD", "SE"])
    def test_moving_average_sd_se(self, tmp_path, monkeypatch, band):
        """Test the moving averages with SD/SE bands."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        calls = []
        real_calc = AGR.calc_mvave

        def spy(self, *args, **kwargs):
            calls.append((args, kwargs))
            return real_calc(self, *args, **kwargs)

        monkeypatch.setattr(AGR, "calc_mvave", spy)
        output = tmp_path / f"grace_single_{band}.png"
        parm = MockParameters(
            input=[fixture_path("grace_single.agr")],
            columns=[[1]],
            showMV=band,
            windowsize=10,
            confidence=0.95,
            output=str(output),
            noshow=True,
        )
        agr_show(parm)()

        assert output.exists()
        assert calls and calls[0][1]["band"] == band
        assert calls[0][1]["calc_CI"] is True
        kwargs = captured[0]
        assert len(kwargs["highs"]) == len(kwargs["lows"]) == 1
        assert len(kwargs["highs"][0]) == len(kwargs["data_list"][0])
        assert kwargs["origins"] == []
        data = np.asarray(AGR(fixture_path("grace_single.agr")).sets[0].y, dtype=float)
        window = data[:10]
        std = float(np.std(window, ddof=1))
        width = std if band == "SD" else std / np.sqrt(10)
        assert kwargs["data_list"][0][9] == pytest.approx(float(np.mean(window)), rel=1e-12)
        assert kwargs["highs"][0][9] == pytest.approx(float(np.mean(window)) + width, rel=1e-12)
        assert kwargs["lows"][0][9] == pytest.approx(float(np.mean(window)) - width, rel=1e-12)

    @pytest.mark.parametrize("band", ["SD", "SE"])
    def test_moving_average_sd_se_csv(self, tmp_path, monkeypatch, band):
        """Test long-format CSV output in SD/SE mode."""
        capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        csv_file = tmp_path / f"grace_single_{band}.csv"
        parm = MockParameters(
            input=[fixture_path("grace_single.agr")],
            columns=[[1]],
            showMV=band,
            windowsize=10,
            csv=str(csv_file),
            output=str(tmp_path / f"grace_single_{band}_csv.png"),
            noshow=True,
        )
        agr_show(parm)()

        assert csv_file.exists()
        lines = csv_file.read_text().splitlines()
        assert lines[0] == "legend,x,mvave,high,low"
        assert len(lines) == 1 + 50
        last = lines[-1].split(",")
        assert len(last) == 5
        assert float(last[3]) >= float(last[2]) >= float(last[4])

    @pytest.mark.parametrize("set_index", [0, 5])
    def test_invalid_set_index(self, set_index):
        """Test that set index starts from 1 and can not exceed the set number."""
        parm = MockParameters(
            input=[fixture_path("grace_single.agr")],
            columns=[[set_index]],
            noshow=True,
        )

        with pytest.raises(SystemExit):
            agr_show(parm)()

    def test_agr_input_required(self):
        """Test that input files must be specified."""
        parm = MockParameters(input=[])

        with pytest.raises(SystemExit):
            agr_show(parm)()

    def test_agr_show_term(self, monkeypatch):
        """Test that the term engine selects LineTerminal."""
        mock_class = MagicMock()
        mock_instance = MagicMock()
        mock_class.return_value = mock_instance
        monkeypatch.setattr(amberHelpers, "LineTerminal", mock_class)

        parm = MockParameters(
            input=[fixture_path("grace_single.agr")],
            engine="term",
            noshow=True,
        )
        agr_show(parm)()

        mock_class.assert_called_once()
        mock_instance.final.assert_called_once_with(None, True)
