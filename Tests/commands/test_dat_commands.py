"""
Test cases for datCommands.py module.

Tests for:
- dat_show: visualize cpptraj dat data columns
- dat_matrix: visualize cpptraj dat matrices
"""

import os
import sys
from unittest.mock import MagicMock

import matplotlib
import numpy as np

matplotlib.use("Agg")

import pytest

# Ensure source path is in sys.path
SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

import Commands.amberHelpers as amberHelpers
import Commands.datCommands as datCommands
from Commands.datCommands import dat_matrix, dat_show
from FileParser.datParser import DAT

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
        self.zlabel = kwargs.get("zlabel", None)
        self.title = kwargs.get("title", None)
        self.engine = kwargs.get("engine", "matplotlib")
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
        self.alpha = kwargs.get("alpha", None)
        self.legend_location = kwargs.get("legend_location", None)
        self.legend_ncol = kwargs.get("legend_ncol", 1)
        self.showMV = kwargs.get("showMV", "")
        self.windowsize = kwargs.get("windowsize", 50)
        self.confidence = kwargs.get("confidence", 0.95)
        self.csv = kwargs.get("csv", None)
        self.mode = kwargs.get("mode", None)
        self.colormap = kwargs.get("colormap", None)
        self.colorbar_location = kwargs.get("colorbar_location", None)
        self.interpolation = kwargs.get("interpolation", None)
        self.interpolation_fold = kwargs.get("interpolation_fold", 10)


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


class TestDatShow:
    """Test cases for the dat_show command."""

    def test_standard_1d_default(self, tmp_path, monkeypatch):
        """Test the single series dat file with default selections."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        output = tmp_path / "standard_1d.png"
        parm = MockParameters(
            input=[fixture_path("standard_1d.dat")],
            output=str(output),
            noshow=True,
        )
        dat_show(parm)()

        assert output.exists()
        assert len(captured) == 1
        kwargs = captured[0]
        assert len(kwargs["data_list"]) == 1
        assert kwargs["legends"] == ["r1"]
        assert len(kwargs["data_list"][0]) == 213
        assert kwargs["xdata_list"][0][0] == 1.0
        assert kwargs["xlabel"] == "Frame"
        assert kwargs["ylabel"] == ""
        assert kwargs["title"] == ""

    def test_multi_column_two_column_groups(self, tmp_path, monkeypatch):
        """Test `-c 1 1,2` which Parameters parses as two column groups.

        One group is needed for each input file, so the same fixture is given
        twice here to get the three series of 1, 1, and 2.
        """
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        output = tmp_path / "multi_column.png"
        parm = MockParameters(
            input=[
                fixture_path("multi_column.dat"),
                fixture_path("multi_column.dat"),
            ],
            columns=[[1], [1, 2]],
            output=str(output),
            noshow=True,
        )
        dat_show(parm)()

        assert output.exists()
        assert len(captured) == 1
        assert len(captured[0]["data_list"]) == 3
        assert captured[0]["legends"][0].startswith("EndToEnd - ")

    def test_column_groups_must_pair_input_files(self):
        """Test that `-c 1 1,2` needs two input files, one group per file."""
        parm = MockParameters(
            input=[fixture_path("multi_column.dat")],
            columns=[[1], [1, 2]],
            noshow=True,
        )

        with pytest.raises(SystemExit):
            dat_show(parm)()

    def test_hbond_table_uses_index_as_x(self, tmp_path, monkeypatch):
        """Test a table with string columns, whose X values fall back to index."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        output = tmp_path / "hbond_table.png"
        parm = MockParameters(
            input=[fixture_path("hbond_table.dat")],
            columns=[[4]],
            output=str(output),
            noshow=True,
        )
        dat_show(parm)()

        assert output.exists()
        assert len(captured) == 1
        kwargs = captured[0]
        ## column index is 0-based, so column 4 is the Frac column
        assert kwargs["legends"] == ["Frac"]
        assert kwargs["xdata_list"][0] == [float(i) for i in range(1, 20)]
        assert kwargs["xlabel"] == "Index"

    def test_matrix_input_is_refused(self):
        """Test that a matrix dat file is refused by dat_show."""
        parm = MockParameters(input=[fixture_path("matrix_2d.dat")])

        with pytest.raises(SystemExit):
            dat_show(parm)()

    def test_agr_input_is_refused(self):
        """Test that an agr file is refused by dat_show."""
        parm = MockParameters(input=[fixture_path("grace_single.agr")])

        with pytest.raises(SystemExit):
            dat_show(parm)()

    def test_noxcol_layout_is_refused(self, tmp_path):
        """Test that `write noxcol` data (no known X column) is refused."""
        datfile = tmp_path / "noxcol.dat"
        datfile.write_text("#phi psi\n-60.0 120.0\n-50.0 130.0\n")
        parm = MockParameters(input=[str(datfile)])

        with pytest.raises(SystemExit):
            dat_show(parm)()

    def test_pairwise_layout_is_refused(self, tmp_path):
        """Test that pairwise `#F1 F2` data files are refused."""
        datfile = tmp_path / "pairwise.dat"
        datfile.write_text("#F1 F2\n1 2.0\n2 3.0\n")
        parm = MockParameters(input=[str(datfile)])

        with pytest.raises(SystemExit):
            dat_show(parm)()

    def test_csv_long_format(self, tmp_path):
        """Test the long format csv output of dat_show."""
        csv_file = tmp_path / "standard_1d.csv"
        parm = MockParameters(
            input=[fixture_path("standard_1d.dat")],
            csv=str(csv_file),
            noshow=True,
        )
        dat_show(parm)()

        assert csv_file.exists()
        lines = csv_file.read_text().splitlines()
        assert lines[0] == "legend,x,y"
        assert len(lines) == 1 + 213
        assert lines[1].split(",")[0] == "r1"

    def test_multi_file_legends_carry_file_name(self, tmp_path, monkeypatch):
        """Test that multiple input files are distinguished by file name."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        datfile = fixture_path("multi_column.dat")
        output = tmp_path / "multi_file.png"
        parm = MockParameters(
            input=[datfile, datfile],
            output=str(output),
            noshow=True,
        )
        dat_show(parm)()

        assert output.exists()
        assert len(captured) == 1
        kwargs = captured[0]
        assert len(kwargs["data_list"]) == 6
        assert len(kwargs["legends"]) == 6
        # DIT normalises backslashes while it handles mathtext, so a Windows path
        # reaches the figure with forward slashes; os.sep keeps this portable.
        expected = f" - {datfile}".replace(os.sep, "/")
        for legend in kwargs["legends"]:
            assert legend.endswith(expected)

    def test_moving_average_ci(self, tmp_path, monkeypatch):
        """Test the moving averages with confidence intervals."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        output = tmp_path / "standard_1d_ci.png"
        parm = MockParameters(
            input=[fixture_path("standard_1d.dat")],
            showMV="CI",
            windowsize=20,
            confidence=0.95,
            output=str(output),
            noshow=True,
        )
        dat_show(parm)()

        assert output.exists()
        kwargs = captured[0]
        assert len(kwargs["highs"]) == 1
        assert len(kwargs["lows"]) == 1
        assert len(kwargs["highs"][0]) == len(kwargs["data_list"][0])

    def test_moving_average_origin(self, tmp_path, monkeypatch):
        """Test the moving averages with original data."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        output = tmp_path / "standard_1d_origin.png"
        parm = MockParameters(
            input=[fixture_path("standard_1d.dat")],
            showMV="origin",
            windowsize=20,
            output=str(output),
            noshow=True,
        )
        dat_show(parm)()

        assert output.exists()
        kwargs = captured[0]
        assert len(kwargs["origins"]) == 1
        assert len(kwargs["origins"][0]) == len(kwargs["data_list"][0])

    @pytest.mark.parametrize("band", ["SD", "SE"])
    def test_moving_average_sd_se(self, tmp_path, monkeypatch, band):
        """Test the moving averages with SD/SE bands."""
        captured = capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        calls = []
        real_calc = DAT.calc_mvave

        def spy(self, *args, **kwargs):
            calls.append((args, kwargs))
            return real_calc(self, *args, **kwargs)

        monkeypatch.setattr(DAT, "calc_mvave", spy)
        output = tmp_path / f"standard_1d_{band}.png"
        parm = MockParameters(
            input=[fixture_path("standard_1d.dat")],
            columns=[[1]],
            showMV=band,
            windowsize=20,
            output=str(output),
            noshow=True,
        )
        dat_show(parm)()

        assert output.exists()
        assert calls and calls[0][1]["band"] == band
        kwargs = captured[0]
        assert len(kwargs["highs"]) == len(kwargs["lows"]) == 1
        assert len(kwargs["highs"][0]) == len(kwargs["data_list"][0])
        assert kwargs["origins"] == []
        data = np.asarray(DAT(fixture_path("standard_1d.dat")).data_columns[1], dtype=float)
        window = data[:20]
        std = float(np.std(window, ddof=1))
        width = std if band == "SD" else std / np.sqrt(20)
        assert kwargs["data_list"][0][19] == pytest.approx(float(np.mean(window)), rel=1e-12)
        assert kwargs["highs"][0][19] == pytest.approx(float(np.mean(window)) + width, rel=1e-12)
        assert kwargs["lows"][0][19] == pytest.approx(float(np.mean(window)) - width, rel=1e-12)

    @pytest.mark.parametrize("band", ["SD", "SE"])
    def test_moving_average_sd_se_csv(self, tmp_path, monkeypatch, band):
        """Test long-format CSV output in SD/SE mode."""
        capture_visualizer(monkeypatch, amberHelpers, "LineMatplotlib")
        csv_file = tmp_path / f"standard_1d_{band}.csv"
        parm = MockParameters(
            input=[fixture_path("standard_1d.dat")],
            columns=[[1]],
            showMV=band,
            windowsize=20,
            csv=str(csv_file),
            output=str(tmp_path / f"standard_1d_{band}_csv.png"),
            noshow=True,
        )
        dat_show(parm)()

        assert csv_file.exists()
        lines = csv_file.read_text().splitlines()
        assert lines[0] == "legend,x,mvave,high,low"
        assert len(lines) == 1 + 213
        last = lines[-1].split(",")
        assert len(last) == 5
        assert float(last[3]) >= float(last[2]) >= float(last[4])

    def test_wrong_number_of_legends(self):
        """Test that the number of legends must pair to the selected columns."""
        parm = MockParameters(
            input=[fixture_path("standard_1d.dat")],
            legends=["legend1", "legend2"],
            noshow=True,
        )

        with pytest.raises(SystemExit):
            dat_show(parm)()


class TestDatMatrix:
    """Test cases for the dat_matrix command."""

    def test_matrix_2d_imshow(self, tmp_path, monkeypatch):
        """Test the dense matrix with the default imshow mode."""
        captured = capture_visualizer(monkeypatch, datCommands, "ImshowMatplotlib")
        output = tmp_path / "matrix_2d.png"
        parm = MockParameters(
            input=[fixture_path("matrix_2d.dat")],
            mode="imshow",
            output=str(output),
            noshow=True,
        )
        dat_matrix(parm)()

        assert output.exists()
        assert len(captured) == 1
        kwargs = captured[0]
        assert len(kwargs["data_list"]) == 10
        assert len(kwargs["data_list"][0]) == 10
        assert len(kwargs["xdata_list"]) == 10
        assert len(kwargs["ydata_list"]) == 10

    def test_matrix_2d_pcolormesh(self, tmp_path, monkeypatch):
        """Test the dense matrix with the pcolormesh mode."""
        captured = capture_visualizer(monkeypatch, datCommands, "PcolormeshMatplotlib")
        output = tmp_path / "matrix_2d_pcolormesh.png"
        parm = MockParameters(
            input=[fixture_path("matrix_2d.dat")],
            mode="pcolormesh",
            output=str(output),
            noshow=True,
        )
        dat_matrix(parm)()

        assert output.exists()
        assert len(captured) == 1

    def test_matrix_long(self, tmp_path, monkeypatch):
        """Test the long format matrix, which is a 22 * 22 matrix."""
        captured = capture_visualizer(monkeypatch, datCommands, "ImshowMatplotlib")
        output = tmp_path / "matrix_long.png"
        parm = MockParameters(
            input=[fixture_path("matrix_long.dat")],
            output=str(output),
            noshow=True,
        )
        dat_matrix(parm)()

        assert output.exists()
        assert len(captured) == 1
        kwargs = captured[0]
        assert len(kwargs["data_list"]) == 22
        assert len(kwargs["data_list"][0]) == 22
        assert kwargs["zlabel"] == "HB[UUresmat]"

    def test_non_matrix_input_is_refused(self):
        """Test that a non-matrix dat file is refused by dat_matrix."""
        parm = MockParameters(input=[fixture_path("standard_1d.dat")])

        with pytest.raises(SystemExit):
            dat_matrix(parm)()

    def test_colormap_is_passed(self, tmp_path, monkeypatch):
        """Test that the colormap is passed to the visualizer."""
        captured = capture_visualizer(monkeypatch, datCommands, "ImshowMatplotlib")
        output = tmp_path / "matrix_2d_cmap.png"
        parm = MockParameters(
            input=[fixture_path("matrix_2d.dat")],
            colormap="viridis",
            output=str(output),
            noshow=True,
        )
        dat_matrix(parm)()

        assert output.exists()
        assert captured[0]["cmap"] == "viridis"

    def test_plotext_engine_is_refused(self):
        """Test that the plotext engine is refused by dat_matrix."""
        parm = MockParameters(
            input=[fixture_path("matrix_2d.dat")],
            engine="plotext",
            noshow=True,
        )

        with pytest.raises(SystemExit):
            dat_matrix(parm)()


# ============================================================================
# Terminal engine dispatch
# ============================================================================

class TestDatTerminalEngineDispatch:
    """dat_show and dat_matrix must select the Terminal visualizers."""

    def test_dat_show_term(self, monkeypatch):
        mock_class = MagicMock()
        mock_instance = MagicMock()
        mock_class.return_value = mock_instance
        monkeypatch.setattr(amberHelpers, "LineTerminal", mock_class)

        parm = MockParameters(
            input=[fixture_path("standard_1d.dat")],
            engine="term",
            noshow=True,
        )
        dat_show(parm)()

        mock_class.assert_called_once()
        mock_instance.final.assert_called_once_with(None, True)

    @pytest.mark.parametrize(
        ("mode", "class_name"),
        [
            (None, "ImshowTerminal"),
            ("pcolormesh", "PcolormeshTerminal"),
            ("3d", "ThreeDimensionTerminal"),
            ("contour", "ContourTerminal"),
        ],
    )
    def test_dat_matrix_term_modes(self, monkeypatch, mode, class_name):
        mock_class = MagicMock()
        mock_instance = MagicMock()
        mock_class.return_value = mock_instance
        monkeypatch.setattr(datCommands, class_name, mock_class)

        parm = MockParameters(
            input=[fixture_path("matrix_2d.dat")],
            mode=mode,
            engine="term",
            noshow=True,
        )
        dat_matrix(parm)()

        mock_class.assert_called_once()
        mock_instance.final.assert_called_once_with(None, True)

    def test_dat_matrix_term_pcolormesh_interpolation(self, monkeypatch):
        mock_class = MagicMock()
        mock_instance = MagicMock()
        mock_class.return_value = mock_instance
        monkeypatch.setattr(datCommands, "PcolormeshTerminal", mock_class)

        parm = MockParameters(
            input=[fixture_path("matrix_2d.dat")],
            mode="pcolormesh",
            interpolation="linear",
            interpolation_fold=5,
            engine="term",
            noshow=True,
        )
        dat_matrix(parm)()

        mock_class.assert_called_once()
        mock_instance.final.assert_called_once_with(None, True)
