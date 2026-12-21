"""
Test cases for xvgCommands.py module.

Tests for:
- xvg_show: visualize xvg data
- xvg_compare: compare xvg data columns
- xvg_ave: compute averages
- xvg_combine: combine xvg files
- xvg_energy_compute: compute binding energy
- xvg_show_distribution: show distribution
- xvg_show_scatter: scatter plot
- xvg_show_stack: stack plot
- xvg_box_compare: box plot comparison
- xvg_ave_bar: average bar chart
- xvg_rama: Ramachandran plot
"""

import os
import sys
import numpy as np
import pytest
from unittest.mock import patch, MagicMock

# Ensure source path is in sys.path
SRC_PATH = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools"))
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

from utils import Parameters
from Commands.xvgCommands import (
    xvg_show,
    xvg_compare,
    xvg_ave,
    xvg_combine,
    xvg_energy_compute,
    xvg_show_distribution,
    xvg_show_scatter,
)
from FileParser.xvgParser import XVG


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def xvg_fixtures_path():
    """Return xvg fixtures directory path."""
    return os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "fixtures", "xvg"))


@pytest.fixture
def sample_xvg_file(xvg_fixtures_path):
    """Return a sample xvg file path."""
    return os.path.join(xvg_fixtures_path, "gyrate.xvg")


@pytest.fixture
def sample_xvg_files(xvg_fixtures_path):
    """Return multiple sample xvg file paths."""
    return [
        os.path.join(xvg_fixtures_path, "gyrate.xvg"),
        os.path.join(xvg_fixtures_path, "rmsd.xvg"),
    ]


@pytest.fixture
def energy_xvg_files(xvg_fixtures_path):
    """Return energy xvg file paths."""
    return [
        os.path.join(xvg_fixtures_path, "prolig_energy.xvg"),
        os.path.join(xvg_fixtures_path, "pro_energy.xvg"),
        os.path.join(xvg_fixtures_path, "lig_energy.xvg"),
    ]


class MockParameters:
    """Mock Parameters class for testing."""
    
    def __init__(self, **kwargs):
        # Default values from Parameters class
        self.input = kwargs.get('input', [])
        self.output = kwargs.get('output', None)
        self.noshow = kwargs.get('noshow', False)
        self.legends = kwargs.get('legends', None)
        self.xlabel = kwargs.get('xlabel', None)
        self.ylabel = kwargs.get('ylabel', None)
        self.title = kwargs.get('title', None)
        self.engine = kwargs.get('engine', 'matplotlib')
        self.begin = kwargs.get('begin', None)
        self.end = kwargs.get('end', None)
        self.dt = kwargs.get('dt', None)
        self.xshrink = kwargs.get('xshrink', 1.0)
        self.yshrink = kwargs.get('yshrink', 1.0)
        self.xplus = kwargs.get('xplus', 0.0)
        self.yplus = kwargs.get('yplus', 0.0)
        self.xmin = kwargs.get('xmin', None)
        self.xmax = kwargs.get('xmax', None)
        self.ymin = kwargs.get('ymin', None)
        self.ymax = kwargs.get('ymax', None)
        self.x_precision = kwargs.get('x_precision', None)
        self.y_precision = kwargs.get('y_precision', None)
        self.x_numticks = kwargs.get('x_numticks', None)
        self.y_numticks = kwargs.get('y_numticks', None)
        self.legend_location = kwargs.get('legend_location', None)
        self.legend_ncol = kwargs.get('legend_ncol', None)
        self.alpha = kwargs.get('alpha', None)
        
        # xvg_compare specific
        self.columns = kwargs.get('columns', None)
        self.showMV = kwargs.get('showMV', None)
        self.windowsize = kwargs.get('windowsize', 50)
        self.confidence = kwargs.get('confidence', 0.95)
        self.csv = kwargs.get('csv', None)
        
        # xvg_show_distribution specific
        self.mode = kwargs.get('mode', None)
        self.additional_list = kwargs.get('additional_list', None)
        
        # xvg_show_scatter specific
        self.zlabel = kwargs.get('zlabel', None)
        self.zshrink = kwargs.get('zshrink', 1.0)
        self.zplus = kwargs.get('zplus', 0.0)
        self.zmin = kwargs.get('zmin', None)
        self.zmax = kwargs.get('zmax', None)
        self.z_precision = kwargs.get('z_precision', None)
        self.z_numticks = kwargs.get('z_numticks', None)
        self.colormap = kwargs.get('colormap', None)
        self.colorbar_location = kwargs.get('colorbar_location', None)


# ============================================================================
# Test xvg_show
# ============================================================================

class TestXvgShow:
    """Test cases for xvg_show command."""
    
    def test_xvg_show_no_input(self):
        """Test error when no input file specified."""
        parm = MockParameters(input=[])
        cmd = xvg_show(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_basic(self, mock_line, sample_xvg_file):
        """Test basic xvg_show execution."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(input=[sample_xvg_file], noshow=True)
        cmd = xvg_show(parm)
        cmd()
        
        # Verify LineMatplotlib was called
        mock_line.assert_called_once()
        mock_instance.final.assert_called_once_with(None, True)
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_with_output(self, mock_line, sample_xvg_file, tmp_path):
        """Test xvg_show with output file."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        output_file = tmp_path / "test_output.png"
        parm = MockParameters(input=[sample_xvg_file], output=str(output_file), noshow=True)
        cmd = xvg_show(parm)
        cmd()
        
        mock_instance.final.assert_called_once()
    
    @patch('Commands.xvgCommands.LinePlotly')
    def test_xvg_show_plotly_engine(self, mock_line, sample_xvg_file):
        """Test xvg_show with plotly engine."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(input=[sample_xvg_file], engine='plotly', noshow=True)
        cmd = xvg_show(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineGnuplot')
    def test_xvg_show_gnuplot_engine(self, mock_line, sample_xvg_file):
        """Test xvg_show with gnuplot engine."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(input=[sample_xvg_file], engine='gnuplot', noshow=True)
        cmd = xvg_show(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LinePlotext')
    def test_xvg_show_plotext_engine(self, mock_line, sample_xvg_file):
        """Test xvg_show with plotext engine."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(input=[sample_xvg_file], engine='plotext', noshow=True)
        cmd = xvg_show(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    def test_xvg_show_wrong_engine(self, sample_xvg_file):
        """Test error with wrong engine."""
        parm = MockParameters(input=[sample_xvg_file], engine='wrong_engine')
        cmd = xvg_show(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_with_range(self, mock_line, sample_xvg_file):
        """Test xvg_show with begin/end/dt parameters."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            begin=100,
            end=500,
            dt=2,
            noshow=True
        )
        cmd = xvg_show(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_with_scale(self, mock_line, sample_xvg_file):
        """Test xvg_show with xshrink/yshrink/xplus/yplus parameters."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            xshrink=0.001,
            yshrink=1.0,
            xplus=0.0,
            yplus=0.0,
            noshow=True
        )
        cmd = xvg_show(parm)
        cmd()
        
        mock_line.assert_called_once()


# ============================================================================
# Test xvg_compare
# ============================================================================

class TestXvgCompare:
    """Test cases for xvg_compare command."""
    
    def test_xvg_compare_no_input(self):
        """Test error when no input file specified."""
        parm = MockParameters(input=[], columns=[[1]])
        cmd = xvg_compare(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_compare_no_columns(self, sample_xvg_file):
        """Test error when no columns specified."""
        parm = MockParameters(input=[sample_xvg_file], columns=None)
        cmd = xvg_compare(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_compare_mismatched_columns(self, sample_xvg_files):
        """Test error when columns don't match input files."""
        parm = MockParameters(input=sample_xvg_files, columns=[[1]])  # 2 files but 1 column list
        cmd = xvg_compare(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_basic(self, mock_line, sample_xvg_files):
        """Test basic xvg_compare execution."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1], [1]],
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_with_csv(self, mock_line, sample_xvg_files, tmp_path):
        """Test xvg_compare with CSV output."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        csv_file = tmp_path / "compare.csv"
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1], [1]],
            csv=str(csv_file),
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        assert csv_file.exists()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_with_mvave(self, mock_line, sample_xvg_file):
        """Test xvg_compare with moving average."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2, 3]],
            showMV='origin',
            windowsize=50,
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_with_ci(self, mock_line, sample_xvg_file):
        """Test xvg_compare with confidence interval."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            showMV='CI',
            windowsize=50,
            confidence=0.95,
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_with_ci_csv(self, mock_line, sample_xvg_file, tmp_path):
        """Test xvg_compare with CI mode and CSV output (single file)."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        csv_file = tmp_path / "compare_ci.csv"
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            showMV='CI',
            windowsize=50,
            confidence=0.95,
            csv=str(csv_file),
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        assert csv_file.exists()
        content = csv_file.read_text()
        # CI mode should have mvave, high, low columns
        assert "mvave_" in content or "high_" in content or "low_" in content
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_with_origin_csv(self, mock_line, sample_xvg_file, tmp_path):
        """Test xvg_compare with origin mode and CSV output (single file)."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        csv_file = tmp_path / "compare_origin.csv"
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            showMV='origin',
            windowsize=50,
            csv=str(csv_file),
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        assert csv_file.exists()
        content = csv_file.read_text()
        # origin mode should have mvave and origin columns
        assert "mvave_" in content or "origin_" in content
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_multi_files_csv(self, mock_line, sample_xvg_files, tmp_path):
        """Test xvg_compare with multiple files and CSV output."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        csv_file = tmp_path / "compare_multi.csv"
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1], [1]],
            csv=str(csv_file),
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        assert csv_file.exists()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_multi_files_ci_csv(self, mock_line, sample_xvg_files, tmp_path):
        """Test xvg_compare with multiple files, CI mode and CSV output."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        csv_file = tmp_path / "compare_multi_ci.csv"
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1], [1]],
            showMV='CI',
            windowsize=50,
            confidence=0.95,
            csv=str(csv_file),
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        assert csv_file.exists()
        content = csv_file.read_text()
        # CI mode should have mvave, high, low columns
        assert "mvave_" in content or "high_" in content
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_multi_files_origin_csv(self, mock_line, sample_xvg_files, tmp_path):
        """Test xvg_compare with multiple files, origin mode and CSV output."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        csv_file = tmp_path / "compare_multi_origin.csv"
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1], [1]],
            showMV='origin',
            windowsize=50,
            csv=str(csv_file),
            noshow=True
        )
        cmd = xvg_compare(parm)
        cmd()
        
        assert csv_file.exists()
        content = csv_file.read_text()
        # origin mode should have mvave and origin columns
        assert "mvave_" in content or "origin_" in content

    @pytest.mark.parametrize("band", ["SD", "SE"])
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_with_sd_se_band(self, mock_line, sample_xvg_file, band, monkeypatch):
        """Test xvg_compare with SD/SE bands: band is forwarded and high/low are drawn."""
        mock_line.return_value = MagicMock()
        calls = []
        real_calc = XVG.calc_mvave

        def spy(self, *args, **kwargs):
            calls.append((args, kwargs))
            return real_calc(self, *args, **kwargs)

        monkeypatch.setattr(XVG, "calc_mvave", spy)
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            showMV=band,
            windowsize=50,
            noshow=True
        )
        xvg_compare(parm)()

        assert calls and calls[0][1]["band"] == band
        kwargs = mock_line.call_args.kwargs
        assert len(kwargs["highs"]) == len(kwargs["lows"]) == 1
        assert len(kwargs["highs"][0]) == len(kwargs["data_list"][0])
        assert kwargs["origins"] == []
        data = np.asarray(XVG(sample_xvg_file).data_columns[1], dtype=float)
        window = data[:50]
        std = float(np.std(window, ddof=1))
        width = std if band == "SD" else std / np.sqrt(50)
        assert kwargs["data_list"][0][49] == pytest.approx(float(np.mean(window)), rel=1e-12)
        assert kwargs["highs"][0][49] == pytest.approx(float(np.mean(window)) + width, rel=1e-12)
        assert kwargs["lows"][0][49] == pytest.approx(float(np.mean(window)) - width, rel=1e-12)

    @pytest.mark.parametrize("band", ["SD", "SE"])
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_single_file_sd_se_csv(self, mock_line, sample_xvg_file, band, tmp_path):
        """Test xvg_compare CSV output in SD/SE mode for one input file."""
        mock_line.return_value = MagicMock()
        csv_file = tmp_path / f"compare_{band}.csv"
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            showMV=band,
            windowsize=50,
            csv=str(csv_file),
            noshow=True
        )
        xvg_compare(parm)()

        assert csv_file.exists()
        lines = csv_file.read_text().splitlines()
        header = lines[0].split(",")
        assert header[0].startswith("Time")
        assert header[1].startswith("mvave_")
        assert header[2].startswith("high_")
        assert header[3].startswith("low_")
        last = lines[-1].split(",")
        assert len(last) == 4
        assert float(last[2]) > float(last[3])

    @pytest.mark.parametrize("band", ["SD", "SE"])
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_compare_multi_files_sd_se_csv(self, mock_line, sample_xvg_files, band, tmp_path):
        """Test xvg_compare CSV output in SD/SE mode for multiple input files."""
        mock_line.return_value = MagicMock()
        csv_file = tmp_path / f"compare_multi_{band}.csv"
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1], [1]],
            showMV=band,
            windowsize=50,
            csv=str(csv_file),
            noshow=True
        )
        xvg_compare(parm)()

        assert csv_file.exists()
        lines = csv_file.read_text().splitlines()
        header = lines[0]
        assert "mvave_" in header and "high_" in header and "low_" in header
        assert header.count("mvave_") == 2
        last = lines[-1].split(",")
        assert len(last) == 9
        assert last[-1] == ""
        assert float(last[2]) > float(last[3])
        assert float(last[6]) > float(last[7])


# ============================================================================
# Test xvg_ave
# ============================================================================

class TestXvgAve:
    """Test cases for xvg_ave command."""
    
    def test_xvg_ave_basic(self, sample_xvg_file, capsys):
        """Test basic xvg_ave execution."""
        parm = MockParameters(input=[sample_xvg_file])
        cmd = xvg_ave(parm)
        cmd()
        
        captured = capsys.readouterr()
        assert "Average" in captured.out
        assert "Std.Dev" in captured.out
    
    def test_xvg_ave_with_output(self, sample_xvg_file, tmp_path):
        """Test xvg_ave with output file."""
        output_file = tmp_path / "ave.dat"
        parm = MockParameters(input=[sample_xvg_file], output=str(output_file))
        cmd = xvg_ave(parm)
        cmd()
        
        assert output_file.exists()
    
    def test_xvg_ave_with_range(self, sample_xvg_file, capsys):
        """Test xvg_ave with range parameters."""
        parm = MockParameters(
            input=[sample_xvg_file],
            begin=100,
            end=500,
            dt=2
        )
        cmd = xvg_ave(parm)
        cmd()
        
        captured = capsys.readouterr()
        assert "Average" in captured.out
    
    def test_xvg_ave_multiple_files(self, sample_xvg_files, capsys):
        """Test xvg_ave with multiple files."""
        parm = MockParameters(input=sample_xvg_files)
        cmd = xvg_ave(parm)
        cmd()
        
        captured = capsys.readouterr()
        assert "Average" in captured.out


# ============================================================================
# Test xvg_combine
# ============================================================================

class TestXvgCombine:
    """Test cases for xvg_combine command."""
    
    def test_xvg_combine_basic(self, sample_xvg_files, tmp_path):
        """Test basic xvg_combine execution."""
        output_file = tmp_path / "combined.xvg"
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[0, 1], [1]],
            output=str(output_file)
        )
        cmd = xvg_combine(parm)
        cmd()
        
        assert output_file.exists()
    
    def test_xvg_combine_mismatched_columns(self, sample_xvg_files):
        """Test error when columns don't match files."""
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1]]  # 2 files but 1 column list
        )
        cmd = xvg_combine(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_combine_with_legends(self, sample_xvg_files, tmp_path):
        """Test xvg_combine with custom legends."""
        output_file = tmp_path / "combined.xvg"
        # columns = [[0, 1], [1]] = 3 columns, legends should be 2 (total - 1)
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[0, 1], [1]],
            legends=['RMSD', 'Gyrate'],  # Time column doesn't need legend
            output=str(output_file)
        )
        cmd = xvg_combine(parm)
        cmd()
        
        assert output_file.exists()
    
    def test_xvg_combine_with_labels(self, sample_xvg_files, tmp_path):
        """Test xvg_combine with custom labels."""
        output_file = tmp_path / "combined.xvg"
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[0, 1], [1]],
            xlabel='Time (ps)',
            ylabel='Value',
            title='Combined Data',
            output=str(output_file)
        )
        cmd = xvg_combine(parm)
        cmd()
        
        assert output_file.exists()


# ============================================================================
# Test xvg_energy_compute
# ============================================================================

class TestXvgEnergyCompute:
    """Test cases for xvg_energy_compute command."""
    
    def test_xvg_energy_compute_wrong_file_count(self, sample_xvg_file):
        """Test error with wrong number of files."""
        parm = MockParameters(input=[sample_xvg_file])
        cmd = xvg_energy_compute(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_energy_compute_basic(self, energy_xvg_files, tmp_path):
        """Test basic xvg_energy_compute execution."""
        output_file = tmp_path / "energy.xvg"
        parm = MockParameters(
            input=energy_xvg_files,
            output=str(output_file)
        )
        cmd = xvg_energy_compute(parm)
        cmd()
        
        assert output_file.exists()


# ============================================================================
# Test xvg_show_distribution
# ============================================================================

class TestXvgShowDistribution:
    """Test cases for xvg_show_distribution command."""
    
    def test_xvg_show_distribution_no_input(self):
        """Test error when no input file specified."""
        parm = MockParameters(input=[], columns=[[1]])
        cmd = xvg_show_distribution(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_distribution_basic(self, mock_line, sample_xvg_file):
        """Test basic xvg_show_distribution execution."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            noshow=True
        )
        cmd = xvg_show_distribution(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_distribution_with_bin(self, mock_line, sample_xvg_file):
        """Test xvg_show_distribution with custom bin number."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            additional_list=['50'],
            noshow=True
        )
        cmd = xvg_show_distribution(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_distribution_pdf_mode(self, mock_line, sample_xvg_file):
        """Test xvg_show_distribution with PDF mode."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            mode='pdf',
            noshow=True
        )
        cmd = xvg_show_distribution(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_distribution_cdf_mode(self, mock_line, sample_xvg_file):
        """Test xvg_show_distribution with CDF mode."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            mode='cdf',
            noshow=True
        )
        cmd = xvg_show_distribution(parm)
        cmd()
        
        mock_line.assert_called_once()
    
    @patch('Commands.xvgCommands.LineMatplotlib')
    def test_xvg_show_distribution_with_csv(self, mock_line, sample_xvg_file, tmp_path):
        """Test xvg_show_distribution with CSV output."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        
        csv_file = tmp_path / "distribution.csv"
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            csv=str(csv_file),
            noshow=True
        )
        cmd = xvg_show_distribution(parm)
        cmd()
        
        assert csv_file.exists()


# ============================================================================
# Test xvg_show_scatter
# ============================================================================

class TestXvgShowScatter:
    """Test cases for xvg_show_scatter command."""
    
    def test_xvg_show_scatter_no_input(self):
        """Test error when no input file specified."""
        parm = MockParameters(input=[], columns=[[1, 2]])
        cmd = xvg_show_scatter(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_show_scatter_no_columns(self, sample_xvg_file):
        """Test error when no columns specified."""
        parm = MockParameters(input=[sample_xvg_file], columns=None)
        cmd = xvg_show_scatter(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_show_scatter_wrong_column_count(self, sample_xvg_file):
        """Test error with wrong number of columns."""
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]]  # Need 2 or 3 columns
        )
        cmd = xvg_show_scatter(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.ScatterMatplotlib')
    def test_xvg_show_scatter_basic(self, mock_scatter, sample_xvg_file):
        """Test basic xvg_show_scatter execution."""
        mock_instance = MagicMock()
        mock_scatter.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2]],
            noshow=True
        )
        cmd = xvg_show_scatter(parm)
        cmd()
        
        mock_scatter.assert_called_once()
    
    @patch('Commands.xvgCommands.ScatterMatplotlib')
    def test_xvg_show_scatter_with_color(self, mock_scatter, sample_xvg_file):
        """Test xvg_show_scatter with color column."""
        mock_instance = MagicMock()
        mock_scatter.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2, 0]],  # X, Y, color
            noshow=True
        )
        cmd = xvg_show_scatter(parm)
        cmd()
        
        mock_scatter.assert_called_once()
    
    @patch('Commands.xvgCommands.ScatterPlotly')
    def test_xvg_show_scatter_plotly(self, mock_scatter, sample_xvg_file):
        """Test xvg_show_scatter with plotly engine."""
        mock_instance = MagicMock()
        mock_scatter.return_value = mock_instance
        
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2]],
            engine='plotly',
            noshow=True
        )
        cmd = xvg_show_scatter(parm)
        cmd()
        
        mock_scatter.assert_called_once()


# ============================================================================
# Test xvg_show_stack
# ============================================================================

class TestXvgShowStack:
    """Test cases for xvg_show_stack command."""
    
    def test_xvg_show_stack_no_input(self):
        """Test error when no input file specified."""
        parm = MockParameters(input=[], columns=[[1]])
        from Commands.xvgCommands import xvg_show_stack
        cmd = xvg_show_stack(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_show_stack_no_columns(self, sample_xvg_file):
        """Test error when no columns specified."""
        from Commands.xvgCommands import xvg_show_stack
        parm = MockParameters(input=[sample_xvg_file], columns=None)
        cmd = xvg_show_stack(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_show_stack_mismatched_columns(self, sample_xvg_files):
        """Test error when columns don't match files."""
        from Commands.xvgCommands import xvg_show_stack
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1]]  # 2 files but 1 column list
        )
        cmd = xvg_show_stack(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.StackMatplotlib')
    def test_xvg_show_stack_basic(self, mock_stack, sample_xvg_file):
        """Test basic xvg_show_stack execution."""
        mock_instance = MagicMock()
        mock_stack.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_show_stack
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2, 3]],
            noshow=True
        )
        cmd = xvg_show_stack(parm)
        cmd()
        
        mock_stack.assert_called_once()
    
    @patch('Commands.xvgCommands.StackPlotly')
    def test_xvg_show_stack_plotly(self, mock_stack, sample_xvg_file):
        """Test xvg_show_stack with plotly engine."""
        mock_instance = MagicMock()
        mock_stack.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_show_stack
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2, 3]],
            engine='plotly',
            noshow=True
        )
        cmd = xvg_show_stack(parm)
        cmd()
        
        mock_stack.assert_called_once()
    
    @patch('Commands.xvgCommands.StackGnuplot')
    def test_xvg_show_stack_gnuplot(self, mock_stack, sample_xvg_file):
        """Test xvg_show_stack with gnuplot engine."""
        mock_instance = MagicMock()
        mock_stack.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_show_stack
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2, 3]],
            engine='gnuplot',
            noshow=True
        )
        cmd = xvg_show_stack(parm)
        cmd()
        
        mock_stack.assert_called_once()


# ============================================================================
# Test xvg_box_compare
# ============================================================================

class TestXvgBoxCompare:
    """Test cases for xvg_box_compare command."""
    
    def test_xvg_box_compare_no_input(self):
        """Test error when no input file specified."""
        from Commands.xvgCommands import xvg_box_compare
        parm = MockParameters(input=[], columns=[[1]])
        cmd = xvg_box_compare(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_box_compare_no_columns(self, sample_xvg_file):
        """Test error when no columns specified."""
        from Commands.xvgCommands import xvg_box_compare
        parm = MockParameters(input=[sample_xvg_file], columns=None)
        cmd = xvg_box_compare(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.BoxMatplotlib')
    def test_xvg_box_compare_basic(self, mock_box, sample_xvg_file):
        """Test basic xvg_box_compare execution."""
        mock_instance = MagicMock()
        mock_box.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_box_compare
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            noshow=True
        )
        cmd = xvg_box_compare(parm)
        cmd()
        
        mock_box.assert_called_once()
    
    @patch('Commands.xvgCommands.BoxPlotly')
    def test_xvg_box_compare_plotly(self, mock_box, sample_xvg_file):
        """Test xvg_box_compare with plotly engine."""
        mock_instance = MagicMock()
        mock_box.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_box_compare
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            engine='plotly',
            noshow=True
        )
        cmd = xvg_box_compare(parm)
        cmd()
        
        mock_box.assert_called_once()
    
    @patch('Commands.xvgCommands.BoxGnuplot')
    def test_xvg_box_compare_gnuplot(self, mock_box, sample_xvg_file):
        """Test xvg_box_compare with gnuplot engine."""
        mock_instance = MagicMock()
        mock_box.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_box_compare
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            engine='gnuplot',
            noshow=True
        )
        cmd = xvg_box_compare(parm)
        cmd()
        
        mock_box.assert_called_once()
    
    def test_xvg_box_compare_plotext_error(self, sample_xvg_file):
        """Test error when using plotext engine for box plot."""
        from Commands.xvgCommands import xvg_box_compare
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            engine='plotext'
        )
        cmd = xvg_box_compare(parm)
        
        with pytest.raises(SystemExit):
            cmd()


# ============================================================================
# Test xvg_ave_bar
# ============================================================================

class TestXvgAveBar:
    """Test cases for xvg_ave_bar command."""
    
    @pytest.fixture
    def bar_xvg_files(self, xvg_fixtures_path):
        """Return bar xvg file paths."""
        return [
            os.path.join(xvg_fixtures_path, "bar_0_0.xvg"),
            os.path.join(xvg_fixtures_path, "bar_0_1.xvg"),
        ]
    
    def test_xvg_ave_bar_no_input(self):
        """Test error when no input file specified."""
        from Commands.xvgCommands import xvg_ave_bar
        parm = MockParameters(input=[], columns=[[1]])
        cmd = xvg_ave_bar(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    def test_xvg_ave_bar_no_columns(self, bar_xvg_files):
        """Test error when no columns specified."""
        from Commands.xvgCommands import xvg_ave_bar
        parm = MockParameters(input=[bar_xvg_files], columns=None)
        cmd = xvg_ave_bar(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.BarMatplotlib')
    def test_xvg_ave_bar_basic(self, mock_bar, bar_xvg_files, capsys):
        """Test basic xvg_ave_bar execution."""
        mock_instance = MagicMock()
        mock_bar.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_ave_bar
        parm = MockParameters(
            input=[bar_xvg_files],
            columns=[[1]],
            noshow=True
        )
        cmd = xvg_ave_bar(parm)
        cmd()
        
        captured = capsys.readouterr()
        assert "Average" in captured.out or mock_bar.called
    
    @patch('Commands.xvgCommands.BarPlotly')
    def test_xvg_ave_bar_plotly(self, mock_bar, bar_xvg_files, capsys):
        """Test xvg_ave_bar with plotly engine."""
        mock_instance = MagicMock()
        mock_bar.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_ave_bar
        parm = MockParameters(
            input=[bar_xvg_files],
            columns=[[1]],
            engine='plotly',
            noshow=True
        )
        cmd = xvg_ave_bar(parm)
        cmd()
        
        captured = capsys.readouterr()
        assert "Average" in captured.out or mock_bar.called


# ============================================================================
# Test xvg_rama
# ============================================================================

class TestXvgRama:
    """Test cases for xvg_rama command."""
    
    @pytest.fixture
    def rama_xvg_file(self, xvg_fixtures_path):
        """Return rama xvg file path."""
        return os.path.join(xvg_fixtures_path, "rama.xvg")
    
    def test_xvg_rama_no_input(self):
        """Test error when no input file specified."""
        from Commands.xvgCommands import xvg_rama
        parm = MockParameters(input=[])
        cmd = xvg_rama(parm)
        
        with pytest.raises(SystemExit):
            cmd()
    
    @patch('Commands.xvgCommands.RamachandranMatplotlib')
    def test_xvg_rama_basic(self, mock_rama, rama_xvg_file, capsys):
        """Test basic xvg_rama execution."""
        mock_instance = MagicMock()
        mock_rama.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_rama
        parm = MockParameters(
            input=[rama_xvg_file],
            noshow=True
        )
        cmd = xvg_rama(parm)
        cmd()
        
        # Check that ramachandran statistics were printed
        captured = capsys.readouterr()
        assert "Normal Dihedrals" in captured.out or mock_rama.called
    
    @patch('Commands.xvgCommands.RamachandranPlotly')
    def test_xvg_rama_plotly(self, mock_rama, rama_xvg_file, capsys):
        """Test xvg_rama with plotly engine."""
        mock_instance = MagicMock()
        mock_rama.return_value = mock_instance
        
        from Commands.xvgCommands import xvg_rama
        parm = MockParameters(
            input=[rama_xvg_file],
            engine='plotly',
            noshow=True
        )
        cmd = xvg_rama(parm)
        cmd()
        
        captured = capsys.readouterr()
        assert "Normal Dihedrals" in captured.out or mock_rama.called
    
    def test_xvg_rama_gnuplot_error(self, rama_xvg_file):
        """Test error when using gnuplot engine for ramachandran plot."""
        from Commands.xvgCommands import xvg_rama
        parm = MockParameters(
            input=[rama_xvg_file],
            engine='gnuplot'
        )
        cmd = xvg_rama(parm)
        
        with pytest.raises(SystemExit):
            cmd()


# ============================================================================
# Terminal engine dispatch
# ============================================================================

class TestTerminalEngineDispatch:
    """Each figure command must select its Terminal visualizer."""

    @pytest.fixture
    def rama_xvg_file(self, xvg_fixtures_path):
        return os.path.join(xvg_fixtures_path, "rama.xvg")

    @patch('Commands.xvgCommands.LineTerminal')
    def test_xvg_show_term(self, mock_line, sample_xvg_file, tmp_path):
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        output = tmp_path / "term_show.png"
        parm = MockParameters(
            input=[sample_xvg_file],
            output=str(output),
            engine='term',
            noshow=True,
        )
        xvg_show(parm)()
        mock_line.assert_called_once()
        mock_instance.final.assert_called_once_with(str(output), True)

    @patch('Commands.xvgCommands.LineTerminal')
    def test_xvg_show_term_applies_latex_like_matplotlib(
        self, mock_line, sample_xvg_file
    ):
        """The term engine must use matplotlib's LaTeX conversion path."""
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        parm = MockParameters(
            input=[sample_xvg_file],
            engine='term',
            noshow=True,
        )
        xvg_show(parm)()
        legends = mock_line.call_args.kwargs["legends"]
        assert legends == ["Rg", "$Rg_{X}$", "$Rg_{Y}$", "$Rg_{Z}$"]

    @patch('Commands.xvgCommands.LineTerminal')
    def test_xvg_compare_term(self, mock_line, sample_xvg_files):
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        parm = MockParameters(
            input=sample_xvg_files,
            columns=[[1], [1]],
            engine='term',
            noshow=True,
        )
        xvg_compare(parm)()
        mock_line.assert_called_once()
        mock_instance.final.assert_called_once_with(None, True)

    @patch('Commands.xvgCommands.LineTerminal')
    def test_xvg_show_distribution_term(self, mock_line, sample_xvg_file):
        mock_instance = MagicMock()
        mock_line.return_value = mock_instance
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            engine='term',
            noshow=True,
        )
        xvg_show_distribution(parm)()
        mock_line.assert_called_once()

    @patch('Commands.xvgCommands.ScatterTerminal')
    def test_xvg_show_scatter_term(self, mock_scatter, sample_xvg_file):
        mock_instance = MagicMock()
        mock_scatter.return_value = mock_instance
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2]],
            engine='term',
            noshow=True,
        )
        xvg_show_scatter(parm)()
        mock_scatter.assert_called_once()

    @patch('Commands.xvgCommands.StackTerminal')
    def test_xvg_show_stack_term(self, mock_stack, sample_xvg_file):
        from Commands.xvgCommands import xvg_show_stack

        mock_instance = MagicMock()
        mock_stack.return_value = mock_instance
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1, 2, 3]],
            engine='term',
            noshow=True,
        )
        xvg_show_stack(parm)()
        mock_stack.assert_called_once()

    @patch('Commands.xvgCommands.BoxTerminal')
    def test_xvg_box_compare_term(self, mock_box, sample_xvg_file):
        from Commands.xvgCommands import xvg_box_compare

        mock_instance = MagicMock()
        mock_box.return_value = mock_instance
        parm = MockParameters(
            input=[sample_xvg_file],
            columns=[[1]],
            engine='term',
            noshow=True,
        )
        xvg_box_compare(parm)()
        mock_box.assert_called_once()

    @patch('Commands.xvgCommands.BarTerminal')
    def test_xvg_ave_bar_term(self, mock_bar, xvg_fixtures_path):
        from Commands.xvgCommands import xvg_ave_bar

        mock_instance = MagicMock()
        mock_bar.return_value = mock_instance
        bar_files = [
            os.path.join(xvg_fixtures_path, "bar_0_0.xvg"),
            os.path.join(xvg_fixtures_path, "bar_0_1.xvg"),
        ]
        parm = MockParameters(
            input=[bar_files],
            columns=[[1]],
            engine='term',
            noshow=True,
        )
        xvg_ave_bar(parm)()
        mock_bar.assert_called_once()

    @patch('Commands.xvgCommands.RamachandranTerminal')
    def test_xvg_rama_term(self, mock_rama, rama_xvg_file):
        from Commands.xvgCommands import xvg_rama

        mock_instance = MagicMock()
        mock_rama.return_value = mock_instance
        parm = MockParameters(
            input=[rama_xvg_file],
            engine='term',
            noshow=True,
        )
        xvg_rama(parm)()
        mock_rama.assert_called_once()
        mock_instance.final.assert_not_called()
