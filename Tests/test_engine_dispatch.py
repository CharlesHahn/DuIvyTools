"""
Tests for the shared plot engine dispatch helpers.

These tests lock the engine to Visualizer class mapping, the keyword arguments
passed to the Visualizer, the final(output, noshow) call, and the error
behaviour, without drawing any real figure.
"""

import os
import sys

import matplotlib

matplotlib.use("Agg")

import pytest

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

from Commands import amberHelpers, datCommands, xpmCommands, xvgCommands
from Commands.Commands import Command, dispatch_visualizer
from utils import DITError

FIXTURE_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), "fixtures"))


def fixture_path(*parts):
    """return the real path of a test fixture"""
    return os.path.join(FIXTURE_DIR, *parts)


class DispatchParameters:
    """Minimal parameters object covering the tested commands."""

    def __init__(self, **kwargs):
        self.input = kwargs.get("input", [])
        self.output = kwargs.get("output", None)
        self.noshow = kwargs.get("noshow", False)
        self.legends = kwargs.get("legends", None)
        self.xlabel = kwargs.get("xlabel", None)
        self.ylabel = kwargs.get("ylabel", None)
        self.zlabel = kwargs.get("zlabel", None)
        self.title = kwargs.get("title", None)
        self.engine = kwargs.get("engine", "matplotlib")
        self.begin = kwargs.get("begin", None)
        self.end = kwargs.get("end", None)
        self.dt = kwargs.get("dt", None)
        self.xshrink = kwargs.get("xshrink", 1.0)
        self.yshrink = kwargs.get("yshrink", 1.0)
        self.zshrink = kwargs.get("zshrink", 1.0)
        self.xplus = kwargs.get("xplus", 0.0)
        self.yplus = kwargs.get("yplus", 0.0)
        self.zplus = kwargs.get("zplus", 0.0)
        self.xmin = kwargs.get("xmin", None)
        self.xmax = kwargs.get("xmax", None)
        self.ymin = kwargs.get("ymin", None)
        self.ymax = kwargs.get("ymax", None)
        self.zmin = kwargs.get("zmin", None)
        self.zmax = kwargs.get("zmax", None)
        self.x_precision = kwargs.get("x_precision", None)
        self.y_precision = kwargs.get("y_precision", None)
        self.z_precision = kwargs.get("z_precision", None)
        self.x_numticks = kwargs.get("x_numticks", None)
        self.y_numticks = kwargs.get("y_numticks", None)
        self.z_numticks = kwargs.get("z_numticks", None)
        self.legend_location = kwargs.get("legend_location", None)
        self.legend_ncol = kwargs.get("legend_ncol", 1)
        self.alpha = kwargs.get("alpha", None)
        self.colorbar_location = kwargs.get("colorbar_location", None)
        self.colormap = kwargs.get("colormap", None)
        self.columns = kwargs.get("columns", None)
        self.showMV = kwargs.get("showMV", "")
        self.windowsize = kwargs.get("windowsize", 50)
        self.confidence = kwargs.get("confidence", 0.95)
        self.csv = kwargs.get("csv", None)
        self.mode = kwargs.get("mode", None)
        self.additional_list = kwargs.get("additional_list", None)
        self.interpolation = kwargs.get("interpolation", None)
        self.interpolation_fold = kwargs.get("interpolation_fold", 10)


class FakeParm:
    """Minimal parm object for direct dispatch_visualizer tests."""

    def __init__(self, engine="matplotlib", output="figure.png", noshow=False):
        self.engine = engine
        self.output = output
        self.noshow = noshow


def new_records():
    """create an empty record container for a recording visualizer"""
    return {"calls": [], "final": []}


def make_recorder(name, records):
    """build a Visualizer stand-in recording init args/kwargs and final calls"""

    class Recorder:
        def __init__(self, *args, **kwargs):
            records["calls"].append({"name": name, "args": args, "kwargs": kwargs})
            self._records = records
            self._name = name

        def final(self, outfig, noshow):
            self._records["final"].append(
                {"name": self._name, "outfig": outfig, "noshow": noshow}
            )

    Recorder.__name__ = name
    return Recorder


class TestDispatchVisualizer:
    """dispatch_visualizer must select, instantiate and finalize the visualizer."""

    def test_selects_visualizer_by_engine_and_finalizes(self):
        engines = ["matplotlib", "term", "plotly", "plotext", "gnuplot"]
        kwargs = {"data_list": [[1.0]], "title": "t"}
        for engine in engines:
            records = new_records()
            mapping = {
                name: make_recorder(name, records) for name in engines
            }
            command = Command()
            command.parm = FakeParm(engine=engine, output="out.png", noshow=True)

            figure = dispatch_visualizer(command.parm, mapping, kwargs, command.error)

            assert isinstance(figure, mapping[engine])
            assert records["calls"] == [
                {"name": engine, "args": (), "kwargs": kwargs}
            ]
            assert records["final"] == [
                {"name": engine, "outfig": "out.png", "noshow": True}
            ]

    def test_unknown_engine_uses_command_error(self):
        records = new_records()
        command = Command()
        command.parm = FakeParm(engine="unknown")
        mapping = {"matplotlib": make_recorder("matplotlib", records)}

        with pytest.raises(DITError) as err:
            dispatch_visualizer(command.parm, mapping, {"x": 1}, command.error)

        assert err.value.message == "wrong selection of plot engine"
        assert records["calls"] == []
        assert records["final"] == []

    def test_custom_error_message_and_no_finalize(self):
        records = new_records()
        mapping = {"matplotlib": make_recorder("matplotlib", records)}
        command = Command()
        command.parm = FakeParm(engine="matplotlib", output="out.png", noshow=True)

        figure = dispatch_visualizer(
            command.parm, mapping, {"x": 1}, command.error, finalize=False
        )
        assert isinstance(figure, mapping["matplotlib"])
        assert records["calls"] == [
            {"name": "matplotlib", "args": (), "kwargs": {"x": 1}}
        ]
        assert records["final"] == []

        command.parm = FakeParm(engine="gnuplot")
        with pytest.raises(DITError) as err:
            dispatch_visualizer(
                command.parm,
                mapping,
                {"x": 1},
                command.error,
                error_message="custom message",
            )
        assert err.value.message == "custom message"


class TestAmberDispatchLine:
    """amberHelpers.dispatch_line must keep selecting Line* classes with ValueError."""

    def test_selects_line_visualizer_and_finalizes(self, monkeypatch):
        engines = {
            "matplotlib": "LineMatplotlib",
            "term": "LineTerminal",
            "plotly": "LinePlotly",
            "plotext": "LinePlotext",
            "gnuplot": "LineGnuplot",
        }
        kwargs = {"data_list": [[1.0]], "legends": ["a"]}
        for engine, class_name in engines.items():
            records = new_records()
            monkeypatch.setattr(
                amberHelpers, class_name, make_recorder(class_name, records)
            )
            parm = DispatchParameters(
                engine=engine, output="line.png", noshow=True
            )

            amberHelpers.dispatch_line(parm, kwargs)

            assert records["calls"] == [
                {"name": class_name, "args": (), "kwargs": kwargs}
            ]
            assert records["final"] == [
                {"name": class_name, "outfig": "line.png", "noshow": True}
            ]

    def test_unknown_engine_raises_value_error(self):
        parm = DispatchParameters(engine="unknown")
        with pytest.raises(ValueError, match="^wrong selection of plot engine$"):
            amberHelpers.dispatch_line(parm, {"x": 1})


XVG_SHOW_KWARGS = {
    "data_list",
    "xdata_list",
    "legends",
    "xmin",
    "xmax",
    "ymin",
    "ymax",
    "xlabel",
    "ylabel",
    "title",
    "x_precision",
    "y_precision",
    "x_numticks",
    "y_numticks",
    "highs",
    "lows",
    "alpha",
    "legend_location",
    "legend_ncol",
}


class TestXvgEngineDispatch:
    """xvg figure commands must keep their engine to Visualizer mapping."""

    @pytest.mark.parametrize(
        ("engine", "class_name"),
        [
            ("matplotlib", "LineMatplotlib"),
            ("term", "LineTerminal"),
            ("plotly", "LinePlotly"),
            ("plotext", "LinePlotext"),
            ("gnuplot", "LineGnuplot"),
        ],
    )
    def test_xvg_show(self, monkeypatch, engine, class_name):
        records = new_records()
        monkeypatch.setattr(
            xvgCommands, class_name, make_recorder(class_name, records)
        )
        parm = DispatchParameters(
            input=[fixture_path("xvg", "gyrate.xvg")],
            engine=engine,
            output="show.png",
            noshow=True,
        )

        xvgCommands.xvg_show(parm)()

        assert len(records["calls"]) == 1
        call = records["calls"][0]
        assert call["name"] == class_name
        assert call["args"] == ()
        assert set(call["kwargs"]) == XVG_SHOW_KWARGS
        assert len(call["kwargs"]["data_list"]) > 0
        assert call["kwargs"]["xdata_list"]
        assert records["final"] == [
            {"name": class_name, "outfig": "show.png", "noshow": True}
        ]

    def test_xvg_show_wrong_engine_message(self):
        parm = DispatchParameters(
            input=[fixture_path("xvg", "gyrate.xvg")], engine="unknown"
        )
        with pytest.raises(DITError) as err:
            xvgCommands.xvg_show(parm)()
        assert err.value.message == "wrong selection of plot engine"

    def test_xvg_show_stack_plotext_uses_highs_as_data(self, monkeypatch):
        records = new_records()
        monkeypatch.setattr(
            xvgCommands, "LinePlotext", make_recorder("LinePlotext", records)
        )
        parm = DispatchParameters(
            input=[fixture_path("xvg", "gyrate.xvg")],
            columns=[[1, 2, 3]],
            engine="plotext",
            output="stack.png",
            noshow=True,
        )

        xvgCommands.xvg_show_stack(parm)()

        call = records["calls"][0]
        assert call["name"] == "LinePlotext"
        assert call["kwargs"]["data_list"] is call["kwargs"]["highs"]
        assert records["final"] == [
            {"name": "LinePlotext", "outfig": "stack.png", "noshow": True}
        ]

    def test_xvg_box_compare_plotext_error_message(self):
        parm = DispatchParameters(
            input=[fixture_path("xvg", "gyrate.xvg")],
            columns=[[1]],
            engine="plotext",
        )
        with pytest.raises(DITError) as err:
            xvgCommands.xvg_box_compare(parm)()
        assert err.value.message == "Plotext engine do not support box plot now."

    def test_xvg_box_compare_unknown_engine_message(self):
        parm = DispatchParameters(
            input=[fixture_path("xvg", "gyrate.xvg")],
            columns=[[1]],
            engine="unknown",
        )
        with pytest.raises(DITError) as err:
            xvgCommands.xvg_box_compare(parm)()
        assert err.value.message == "wrong selection of plot engine"

    def test_xvg_rama_gnuplot_error_message(self):
        parm = DispatchParameters(
            input=[fixture_path("xvg", "rama.xvg")], engine="gnuplot"
        )
        with pytest.raises(DITError) as err:
            xvgCommands.xvg_rama(parm)()
        assert err.value.message == (
            "Ramachandran plot only supported by matplotlib, plotly and term engine"
        )

    @pytest.mark.parametrize(
        ("engine", "class_name"),
        [
            ("matplotlib", "RamachandranMatplotlib"),
            ("term", "RamachandranTerminal"),
            ("plotly", "RamachandranPlotly"),
        ],
    )
    def test_xvg_rama_dispatches_without_final(
        self, monkeypatch, engine, class_name
    ):
        records = new_records()
        monkeypatch.setattr(
            xvgCommands, class_name, make_recorder(class_name, records)
        )
        parm = DispatchParameters(
            input=[fixture_path("xvg", "rama.xvg")],
            engine=engine,
            output="rama.png",
            noshow=True,
        )

        xvgCommands.xvg_rama(parm)()

        assert len(records["calls"]) == 1
        call = records["calls"][0]
        assert call["name"] == class_name
        assert call["kwargs"]["outfig"] == "rama.png"
        assert call["kwargs"]["noshow"] is True
        assert records["final"] == []


class TestXpmEngineDispatch:
    """xpm_show must keep its engine/mode selection and special engine handling."""

    @pytest.mark.parametrize(
        ("engine", "mode", "class_name", "calls_final"),
        [
            ("matplotlib", "pcolormesh", "PcolormeshMatplotlib", True),
            ("matplotlib", None, "ImshowMatplotlib", True),
            ("term", "3d", "ThreeDimensionTerminal", True),
            ("plotly", "contour", "ContourPlotly", True),
            ("plotly", None, "PcolormeshPlotly", True),
            ("plotext", None, "ImshowPlotext", False),
        ],
    )
    def test_xpm_show_dispatch(
        self, monkeypatch, engine, mode, class_name, calls_final
    ):
        records = new_records()
        monkeypatch.setattr(
            xpmCommands, class_name, make_recorder(class_name, records)
        )
        parm = DispatchParameters(
            input=[fixture_path("xpm", "gibbs.xpm")],
            engine=engine,
            mode=mode,
            output="xpm.png",
            noshow=True,
        )

        xpmCommands.xpm_show(parm)()

        assert len(records["calls"]) == 1
        call = records["calls"][0]
        assert call["name"] == class_name
        assert call["args"] == ()
        assert len(call["kwargs"]["data_list"]) > 0
        if calls_final:
            assert records["final"] == [
                {"name": class_name, "outfig": "xpm.png", "noshow": True}
            ]
        else:
            assert records["final"] == []

    def test_xpm_show_gnuplot_passes_mode_positionally(self, monkeypatch):
        records = new_records()
        monkeypatch.setattr(
            xpmCommands, "ImshowGnuplot", make_recorder("ImshowGnuplot", records)
        )
        parm = DispatchParameters(
            input=[fixture_path("xpm", "gibbs.xpm")],
            engine="gnuplot",
            mode=None,
            output="xpm.png",
            noshow=True,
        )

        xpmCommands.xpm_show(parm)()

        call = records["calls"][0]
        assert call["name"] == "ImshowGnuplot"
        assert call["args"] == ("imshow",)
        assert len(call["kwargs"]["data_list"]) > 0
        assert records["final"] == [
            {"name": "ImshowGnuplot", "outfig": "xpm.png", "noshow": True}
        ]

    def test_xpm_show_wrong_engine_message(self):
        parm = DispatchParameters(
            input=[fixture_path("xpm", "gibbs.xpm")], engine="unknown"
        )
        with pytest.raises(DITError) as err:
            xpmCommands.xpm_show(parm)()
        assert err.value.message == "wrong selection of plot engine"


class TestDatMatrixEngineDispatch:
    """dat_matrix must keep its engine/mode selection and special engine handling."""

    @pytest.mark.parametrize(
        ("engine", "mode", "class_name"),
        [
            ("matplotlib", None, "ImshowMatplotlib"),
            ("matplotlib", "pcolormesh", "PcolormeshMatplotlib"),
            ("term", "3d", "ThreeDimensionTerminal"),
            ("term", "contour", "ContourTerminal"),
            ("plotly", None, "PcolormeshPlotly"),
            ("plotly", "3d", "ThreeDimensionPlotly"),
            ("plotly", "contour", "ContourPlotly"),
        ],
    )
    def test_dat_matrix_dispatch(self, monkeypatch, engine, mode, class_name):
        records = new_records()
        monkeypatch.setattr(
            datCommands, class_name, make_recorder(class_name, records)
        )
        parm = DispatchParameters(
            input=[fixture_path("amber", "cpptraj", "matrix_2d.dat")],
            engine=engine,
            mode=mode,
            output="matrix.png",
            noshow=True,
        )

        datCommands.dat_matrix(parm)()

        assert len(records["calls"]) == 1
        call = records["calls"][0]
        assert call["name"] == class_name
        assert call["args"] == ()
        assert len(call["kwargs"]["data_list"]) > 0
        assert records["final"] == [
            {"name": class_name, "outfig": "matrix.png", "noshow": True}
        ]

    def test_dat_matrix_gnuplot_passes_mode_positionally(self, monkeypatch):
        records = new_records()
        monkeypatch.setattr(
            datCommands, "ImshowGnuplot", make_recorder("ImshowGnuplot", records)
        )
        parm = DispatchParameters(
            input=[fixture_path("amber", "cpptraj", "matrix_2d.dat")],
            engine="gnuplot",
            mode=None,
            output="matrix.png",
            noshow=True,
        )

        datCommands.dat_matrix(parm)()

        call = records["calls"][0]
        assert call["name"] == "ImshowGnuplot"
        assert call["args"] == ("imshow",)
        assert len(call["kwargs"]["data_list"]) > 0
        assert records["final"] == [
            {"name": "ImshowGnuplot", "outfig": "matrix.png", "noshow": True}
        ]

    def test_dat_matrix_plotext_error_message(self):
        parm = DispatchParameters(
            input=[fixture_path("amber", "cpptraj", "matrix_2d.dat")],
            engine="plotext",
            mode=None,
        )
        with pytest.raises(DITError) as err:
            datCommands.dat_matrix(parm)()
        assert err.value.message == "plotext engine is not supported for dat_matrix"

    def test_dat_matrix_wrong_engine_message(self):
        parm = DispatchParameters(
            input=[fixture_path("amber", "cpptraj", "matrix_2d.dat")],
            engine="unknown",
            mode=None,
        )
        with pytest.raises(DITError) as err:
            datCommands.dat_matrix(parm)()
        assert err.value.message == "wrong selection of plot engine"
