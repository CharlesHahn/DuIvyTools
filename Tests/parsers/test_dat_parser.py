"""
Test cases for datParser.py module.

Tests for:
- DAT class: header detection, column typing, series/table/matrix/long_matrix
  classification, unsupported layouts, check_column_index and calc_mvave
"""

import logging
import math
import os
import sys

import numpy as np
import pytest

# Ensure source path is in sys.path
SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

from FileParser.datParser import DAT

FIXTURE_DIR = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "fixtures", "amber", "cpptraj")
)


def fixture_path(name: str) -> str:
    """return the real path of a cpptraj fixture file"""
    return os.path.join(FIXTURE_DIR, name)


class TestDATSeries:
    """Test cases for dat files parsed as series."""

    def test_standard_1d(self):
        """Test the standard two-column time series."""
        dat = DAT(fixture_path("standard_1d.dat"))

        assert dat.datfile == fixture_path("standard_1d.dat")
        assert dat.table_kind == "series"
        assert dat.column_num == 2
        assert dat.row_num == 213
        assert dat.xlabel == "Frame"
        assert dat.ylabel == ""
        assert dat.title == ""
        assert dat.data_heads == ["Frame", "r1"]
        assert len(dat.data_columns) == 2
        assert dat.numeric_columns == [0, 1]
        assert dat.xaxis == []
        assert dat.yaxis == []
        assert dat.value_matrix == []
        assert not hasattr(dat, "matrix")
        assert dat.data_columns[0][0] == 1.0
        assert dat.data_columns[0][-1] == 213.0
        assert dat.data_columns[1][0] == 0.0
        assert dat.data_columns[1][-1] == 4.0162

    def test_multi_column(self):
        """Test the multi-column time series."""
        dat = DAT(fixture_path("multi_column.dat"))

        assert dat.table_kind == "series"
        assert dat.column_num == 4
        assert dat.row_num == 101
        assert dat.data_heads == ["Frame", "EndToEnd", "ToRef", "Point"]
        assert len(dat.data_columns) == 4
        assert dat.numeric_columns == [0, 1, 2, 3]
        assert dat.data_columns[3][-1] == 8.8222

    def test_wide_masks(self):
        """Test the wide table whose header keeps the cpptraj atom masks."""
        dat = DAT(fixture_path("wide_masks.dat"))

        assert dat.table_kind == "series"
        assert dat.column_num == 49
        assert dat.row_num == 10
        assert len(dat.data_heads) == 49
        assert len(dat.data_heads[1:]) == 48
        assert dat.data_heads[0] == "Frame"
        assert dat.data_heads[1] == "d:2@5"
        assert dat.data_heads[-1] == "d:11@198"
        assert len(dat.data_columns) == 49
        assert len(dat.numeric_columns) == 49

    def test_per_residue(self):
        """Test the per-residue statistics file."""
        dat = DAT(fixture_path("per_residue.dat"))

        assert dat.table_kind == "series"
        assert dat.column_num == 3
        assert dat.row_num == 13
        assert dat.data_heads == ["Residue", "R2-11[Avg]", "R2-11[Stdev]"]
        assert len(dat.data_columns) == 3
        assert dat.numeric_columns == [0, 1, 2]

    def test_no_header(self):
        """Test headerless data gets generated column names."""
        dat = DAT(fixture_path("no_header.dat"))

        assert dat.table_kind == "series"
        assert dat.column_num == 2
        assert dat.row_num == 6
        assert dat.xlabel == ""
        assert dat.data_heads == ["col0", "col1"]
        assert len(dat.data_columns) == 2
        assert dat.numeric_columns == [0, 1]
        assert dat.data_columns[0][0] == 0.0
        assert dat.data_columns[1][-1] == 1.30

    def test_edge_nan(self):
        """Test nan/inf handling, blank lines and comments are skipped."""
        dat = DAT(fixture_path("edge_nan.dat"))

        assert dat.table_kind == "series"
        assert dat.column_num == 2
        assert dat.row_num == 5
        assert dat.data_heads == ["Frame", "rmsd"]
        assert len(dat.data_columns) == 2
        assert dat.numeric_columns == [0, 1]
        assert math.isnan(dat.data_columns[1][1])
        assert math.isinf(dat.data_columns[1][2])
        assert dat.data_columns[1][2] > 0
        assert dat.data_columns[1][3] == 1.25
        assert dat.data_columns[1][4] == 2.5

    def test_fortran_exponent(self, tmp_path):
        """Test optional Fortran D exponents and a spaced header."""
        dat_file = tmp_path / "fortran.dat"
        dat_file.write_text("# Frame value\n1 1.0D+00\n2 2.0d-01\n")

        dat = DAT(str(dat_file))

        assert dat.data_heads == ["Frame", "value"]
        assert dat.table_kind == "series"
        assert dat.data_columns[1] == [1.0, 0.2]

    def test_window_x_head(self, tmp_path):
        """Test the #Window X column of rmsavgcorr output."""
        dat_file = tmp_path / "rmsavgcorr.dat"
        dat_file.write_text("#Window RAC\n1 0.5\n2 0.4\n")

        dat = DAT(str(dat_file))

        assert dat.table_kind == "series"
        assert dat.data_heads == ["Window", "RAC"]
        assert dat.numeric_columns == [0, 1]

    def test_lag_x_head(self, tmp_path):
        """Test the #Lag X column of autocorr/corr output."""
        dat_file = tmp_path / "autocorr.dat"
        dat_file.write_text("#Lag ACF\n0 1.0\n1 0.8\n")

        dat = DAT(str(dat_file))

        assert dat.table_kind == "series"
        assert dat.data_heads == ["Lag", "ACF"]
        assert dat.numeric_columns == [0, 1]

    def test_frames_x_head(self, tmp_path):
        """Test the plural #Frames X column name."""
        dat_file = tmp_path / "frames.dat"
        dat_file.write_text("#Frames RAC\n1 0.5\n2 0.4\n")

        dat = DAT(str(dat_file))

        assert dat.table_kind == "series"
        assert dat.data_heads == ["Frames", "RAC"]
        assert dat.numeric_columns == [0, 1]


class TestDATTable:
    """Test cases for dat files parsed as tables."""

    def test_hbond_table(self):
        """Test the hbond table with leading string columns."""
        dat = DAT(fixture_path("hbond_table.dat"))

        ## string columns must not trigger the noxcol check
        assert dat.table_kind == "table"
        assert dat.column_num == 7
        assert dat.row_num == 19
        assert dat.data_heads == [
            "Acceptor",
            "DonorH",
            "Donor",
            "Frames",
            "Frac",
            "AvgDist",
            "AvgAng",
        ]
        assert len(dat.data_columns) == 4
        assert dat.numeric_columns == [3, 4, 5, 6]
        assert dat.data_columns[0][0] == 69.0
        assert dat.data_columns[1][0] == 0.6900
        assert dat.data_columns[3][0] == 160.5248
        assert dat.xaxis == []
        assert dat.yaxis == []
        assert dat.value_matrix == []


class TestDATMatrix:
    """Test cases for dat files parsed as matrices."""

    def test_matrix_2d(self):
        """Test the 10x10 2D RMSD matrix."""
        dat = DAT(fixture_path("matrix_2d.dat"))

        assert dat.table_kind == "matrix"
        assert dat.column_num == 11
        assert dat.row_num == 10
        assert len(dat.data_heads) == 11
        assert dat.data_heads[0] == "Frame"
        assert dat.data_columns == []
        assert dat.numeric_columns == []
        assert dat.xaxis == [float(i) for i in range(1, 11)]
        assert dat.yaxis == [float(i) for i in range(1, 11)]
        assert len(dat.value_matrix) == 10
        assert all(len(row) == 10 for row in dat.value_matrix)
        assert dat.value_matrix[0][0] == 0.0
        assert dat.value_matrix[0][1] == 3.132
        assert dat.value_matrix[1][0] == 3.132
        assert dat.value_matrix[9][9] == 0.0

    def test_matrix_long_fixture(self):
        """Test the upstream long-format hbond matrix fixture."""
        dat = DAT(fixture_path("matrix_long.dat"))

        assert dat.table_kind == "long_matrix"
        assert dat.column_num == 3
        assert dat.row_num == 484
        assert dat.data_heads == ["Res", "Res", "HB[UUresmat]"]
        assert dat.data_columns == []
        assert dat.numeric_columns == []
        assert len(dat.xaxis) == 22
        assert len(dat.yaxis) == 22
        assert len(dat.value_matrix) == 22
        assert all(len(row) == 22 for row in dat.value_matrix)
        assert dat.xaxis == [float(i) for i in range(1, 23)]
        assert dat.yaxis == [float(i) for i in range(1, 23)]
        assert dat.value_matrix[0][0] == 0.0
        assert dat.value_matrix[0][1] == 0.0
        assert dat.value_matrix[0][2] == 0.0001
        assert dat.value_matrix[1][12] == 0.0086

    def test_long_matrix_sparse_header_clue(self, tmp_path):
        """Test that a Res/Res-like header detects a sparse long matrix."""
        dat_file = tmp_path / "sparse_long.dat"
        dat_file.write_text("#Res Res V\n1 1 0.5\n2 2 1.5\n")

        dat = DAT(str(dat_file))

        assert dat.table_kind == "long_matrix"
        assert dat.data_heads == ["Res", "Res", "V"]
        assert dat.xaxis == [1.0, 2.0]
        assert dat.yaxis == [1.0, 2.0]
        assert dat.value_matrix[0][0] == 0.5
        assert dat.value_matrix[1][1] == 1.5
        assert math.isnan(dat.value_matrix[0][1])

    def test_long_matrix(self, tmp_path):
        """Test a dense long-format (i, j, value) matrix with missing entries."""
        dat_file = tmp_path / "long_matrix.dat"
        dat_file.write_text(
            "#Frame i value\n"
            "1 1 0.0\n"
            "1 2 1.0\n"
            "2 1 1.0\n"
            "2 2 0.0\n"
            "3 3 2.5\n"
        )

        dat = DAT(str(dat_file))

        assert dat.table_kind == "long_matrix"
        assert dat.data_columns == []
        assert dat.numeric_columns == []
        assert dat.xaxis == [1.0, 2.0, 3.0]
        assert dat.yaxis == [1.0, 2.0, 3.0]
        assert dat.value_matrix[0][0] == 0.0
        assert dat.value_matrix[0][1] == 1.0
        assert dat.value_matrix[2][2] == 2.5
        assert math.isnan(dat.value_matrix[0][2])

    def test_long_matrix_no_header(self, tmp_path):
        """Test a headerless long-format matrix."""
        dat_file = tmp_path / "long_no_header.dat"
        dat_file.write_text("1 1 0.5\n1 2 1.5\n2 1 2.5\n2 2 3.5\n")

        dat = DAT(str(dat_file))

        assert dat.table_kind == "long_matrix"
        assert dat.xlabel == ""
        assert dat.data_heads == ["col0", "col1", "col2"]
        assert dat.value_matrix == [[0.5, 2.5], [1.5, 3.5]]

    def test_matrix_zero_based_labels(self, tmp_path):
        """Test matrix detection from 0..N-1 row labels."""
        dat_file = tmp_path / "zero_based.dat"
        dat_file.write_text(
            "#Frame 0 1 2\n"
            "0 0.0 1.0 2.0\n"
            "1 3.0 4.0 5.0\n"
        )

        dat = DAT(str(dat_file))

        assert dat.table_kind == "matrix"
        assert dat.xaxis == [0.0, 1.0, 2.0]
        assert dat.yaxis == [0.0, 1.0]
        assert dat.value_matrix == [[0.0, 1.0, 2.0], [3.0, 4.0, 5.0]]

    def test_long_matrix_duplicate_pair(self, tmp_path):
        """A repeated (i, j) pair marks the data as a long-format matrix."""
        dat_file = tmp_path / "duplicate.dat"
        dat_file.write_text(
            "#Frame i value\n1 1 0.5\n1 1 0.7\n9 9 1.0\n"
        )

        dat = DAT(str(dat_file))

        assert dat.table_kind == "long_matrix"
        assert dat.xaxis == [1.0, 9.0]
        assert dat.yaxis == [1.0, 9.0]
        assert dat.value_matrix[0][0] == 0.7
        assert dat.value_matrix[1][1] == 1.0


class TestDATErrors:
    """Test cases for DAT error handling."""

    def test_wrong_suffix(self, tmp_path):
        """Test error when the file suffix is not .dat."""
        wrong_file = tmp_path / "data.xvg"
        wrong_file.write_text("1 2\n")

        with pytest.raises(SystemExit):
            DAT(str(wrong_file))

    def test_file_not_exists(self):
        """Test error when the file does not exist."""
        with pytest.raises(SystemExit):
            DAT("nonexistent_file.dat")

    def test_illegal_data_row(self, tmp_path):
        """Test error with a line whose column number differs."""
        dat_file = tmp_path / "bad_row.dat"
        dat_file.write_text("#Frame r1\n1 2\n3 4 5\n")

        with pytest.raises(SystemExit):
            DAT(str(dat_file))

    def test_header_column_mismatch(self, tmp_path):
        """Test error when the header and the data have different columns."""
        dat_file = tmp_path / "bad_header.dat"
        dat_file.write_text("#Frame r1 r2\n1 2\n")

        with pytest.raises(SystemExit):
            DAT(str(dat_file))

    def test_empty_file(self, tmp_path):
        """Test error when no data line is present."""
        dat_file = tmp_path / "empty.dat"
        dat_file.write_text("")

        with pytest.raises(SystemExit):
            DAT(str(dat_file))

    def test_noxcol_layout_rejected(self, tmp_path, caplog):
        """Test that numeric files with an unknown first column are rejected."""
        dat_file = tmp_path / "noxcol.dat"
        dat_file.write_text("#phi psi\n1.0 2.0\n3.0 4.0\n")

        with caplog.at_level(logging.ERROR):
            with pytest.raises(SystemExit):
                DAT(str(dat_file))

        assert "not a recognized X column" in caplog.text
        assert "noxcol" in caplog.text

    def test_pairwise_layout_rejected(self, tmp_path, caplog):
        """Test that F1/F2 pairwise files are rejected explicitly."""
        dat_file = tmp_path / "pairwise.dat"
        dat_file.write_text("#F1 F2 D\n1 2 3.0\n4 5 6.0\n")

        with caplog.at_level(logging.ERROR):
            with pytest.raises(SystemExit):
                DAT(str(dat_file))

        assert "pairwise" in caplog.text


class TestDATCheckColumnIndex:
    """Test cases for DAT.check_column_index method."""

    def test_valid_indices(self):
        """Test valid 0-based, list and nested-list column selections."""
        dat = DAT(fixture_path("standard_1d.dat"))

        dat.check_column_index(1)
        dat.check_column_index([1])
        dat.check_column_index([[1]])

    def test_valid_multi_column(self):
        """Test nested selection on a multi-column series."""
        dat = DAT(fixture_path("multi_column.dat"))

        dat.check_column_index([[1, 2, 3]])

    def test_zero_and_out_of_range(self):
        """Test rejection of the x column and out-of-range indices."""
        dat = DAT(fixture_path("standard_1d.dat"))

        with pytest.raises(SystemExit):
            dat.check_column_index(0)
        with pytest.raises(SystemExit):
            dat.check_column_index([0])
        with pytest.raises(SystemExit):
            dat.check_column_index(2)
        with pytest.raises(SystemExit):
            dat.check_column_index(-1)
        with pytest.raises(SystemExit):
            dat.check_column_index([[1, 2]])

    def test_string_column_rejected(self):
        """Test rejection of a string column in a table."""
        dat = DAT(fixture_path("hbond_table.dat"))

        dat.check_column_index([[3, 4, 5, 6]])
        with pytest.raises(SystemExit):
            dat.check_column_index(1)
        with pytest.raises(SystemExit):
            dat.check_column_index(2)

    def test_matrix_rejected(self):
        """Test rejection of column selection on matrices."""
        matrix = DAT(fixture_path("matrix_2d.dat"))
        with pytest.raises(SystemExit):
            matrix.check_column_index([1])

    def test_long_matrix_rejected(self, tmp_path):
        """Test rejection of column selection on long-format matrices."""
        dat_file = tmp_path / "long_matrix.dat"
        dat_file.write_text("1 1 0.0\n1 2 1.0\n2 1 1.0\n2 2 0.0\n")

        long_matrix = DAT(str(dat_file))

        assert long_matrix.table_kind == "long_matrix"
        with pytest.raises(SystemExit):
            long_matrix.check_column_index([1])


class TestDATCalcMvave:
    """Test cases for DAT.calc_mvave method."""

    def test_calc_mvave_basic(self):
        """Test moving average and confidence interval of a numeric column."""
        dat = DAT(fixture_path("standard_1d.dat"))

        mvaves, highs, lows = dat.calc_mvave(50, 0.95, 1)

        assert len(mvaves) == 213
        assert len(highs) == 213
        assert len(lows) == 213
        assert np.isnan(mvaves[:49]).all()
        assert not np.isnan(mvaves[49])
        assert np.isclose(mvaves[49], np.mean(dat.data_columns[1][0:50]))
        for i in range(49, 213):
            window_data = np.array(dat.data_columns[1][i - 49 : i + 1])
            if np.std(window_data, ddof=1) == 0:
                ## same behaviour as XVG.calc_mvave: a zero-width interval
                ## (std == 0) must still be nan
                assert np.isnan(lows[i]) and np.isnan(highs[i])
                continue
            assert lows[i] <= mvaves[i] <= highs[i]

    def test_calc_mvave_table_numeric_column(self):
        """Test moving average maps an original table index to its data column."""
        dat = DAT(fixture_path("hbond_table.dat"))

        mvaves, highs, lows = dat.calc_mvave(5, 0.95, 3)

        assert len(mvaves) == 19
        assert len(highs) == 19
        assert len(lows) == 19
        assert np.isclose(mvaves[4], np.mean(dat.data_columns[0][0:5]))

    def test_calc_mvave_no_ci(self):
        """calc_CI=False keeps highs/lows at the initial nan prefix."""
        dat = DAT(fixture_path("standard_1d.dat"))

        mvaves, highs, lows = dat.calc_mvave(50, 0.95, 1, calc_CI=False)

        assert len(mvaves) == 213
        assert len(highs) == 50
        assert len(lows) == 50
        assert np.isnan(highs).all()
        assert np.isnan(lows).all()
        assert not np.isnan(mvaves[50])

    def test_invalid_column(self):
        """Test error with an out-of-range or string column."""
        dat = DAT(fixture_path("standard_1d.dat"))

        with pytest.raises(SystemExit):
            dat.calc_mvave(50, 0.95, 2)
        with pytest.raises(SystemExit):
            dat.calc_mvave(50, 0.95, -1)

        table = DAT(fixture_path("hbond_table.dat"))
        with pytest.raises(SystemExit):
            table.calc_mvave(5, 0.95, 1)

    def test_invalid_windowsize_and_confidence(self):
        """Test error with improper windowsize or confidence."""
        dat = DAT(fixture_path("standard_1d.dat"))

        with pytest.raises(SystemExit):
            dat.calc_mvave(0, 0.95, 1)
        with pytest.raises(SystemExit):
            dat.calc_mvave(500, 0.95, 1)
        with pytest.raises(SystemExit):
            dat.calc_mvave(50, 0.0, 1)
        with pytest.raises(SystemExit):
            dat.calc_mvave(50, 1.0, 1)

    @pytest.mark.parametrize("band", ["SD", "SE"])
    def test_calc_mvave_sd_and_se(self, band):
        """Test the standard deviation and standard error bands."""
        dat = DAT(fixture_path("standard_1d.dat"))
        ws = 50
        mvaves, highs, lows = dat.calc_mvave(ws, 0.95, 1, band=band)
        data = dat.data_columns[1]

        assert len(highs) == len(lows) == 213
        assert np.isnan(highs[: ws - 1]).all()
        assert np.isnan(lows[: ws - 1]).all()
        for index in (ws - 1, 212):
            window = np.asarray(data[index - ws + 1 : index + 1], dtype=float)
            mean = float(np.mean(window))
            std = float(np.std(window, ddof=1))
            width = std if band == "SD" else std / np.sqrt(ws)
            assert mvaves[index] == pytest.approx(mean, rel=1e-12)
            assert highs[index] == pytest.approx(mean + width, rel=1e-12)
            assert lows[index] == pytest.approx(mean - width, rel=1e-12)

    def test_calc_mvave_default_band_is_ci(self):
        """Default band keeps the confidence interval behaviour."""
        dat = DAT(fixture_path("standard_1d.dat"))
        default = dat.calc_mvave(50, 0.95, 1)
        explicit = dat.calc_mvave(50, 0.95, 1, band="CI")
        assert default[0] == pytest.approx(explicit[0], nan_ok=True)
        assert default[1] == pytest.approx(explicit[1], nan_ok=True)
        assert default[2] == pytest.approx(explicit[2], nan_ok=True)

    def test_calc_mvave_invalid_band(self):
        """Test error with an unknown band."""
        dat = DAT(fixture_path("standard_1d.dat"))
        with pytest.raises(SystemExit):
            dat.calc_mvave(50, 0.95, 1, band="median")

    def test_matrix_rejected(self):
        """Test error when calculating moving averages on a matrix."""
        dat = DAT(fixture_path("matrix_2d.dat"))

        with pytest.raises(SystemExit):
            dat.calc_mvave(2, 0.95, 1)
