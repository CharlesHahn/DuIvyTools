"""
Test cases for agrParser.py module.

Tests for:
- AGRSET class: one Grace dataset
- AGR class: Grace metadata, sets, legends, yerror, check_column_index and
  calc_mvave
"""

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

from FileParser.agrParser import AGR, AGRSET

FIXTURE_DIR = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "fixtures", "amber", "cpptraj")
)


def fixture_path(name: str) -> str:
    """return the real path of a cpptraj fixture file"""
    return os.path.join(FIXTURE_DIR, name)


class TestAGRSets:
    """Test cases for parsing Grace sets."""

    def test_agrset_defaults(self):
        """Test the AGRSET default attributes."""
        one_set = AGRSET()

        assert one_set.legend == ""
        assert one_set.x == []
        assert one_set.y == []
        assert one_set.yerror is None

    def test_grace_single(self):
        """Test the Grace file with four sets."""
        agr = AGR(fixture_path("grace_single.agr"))

        assert agr.agrfile == fixture_path("grace_single.agr")
        assert agr.column_num == 4
        assert agr.row_num == 200
        assert len(agr.sets) == 4
        assert all(isinstance(one_set, AGRSET) for one_set in agr.sets)
        assert agr.xlabel == "Frame"
        assert agr.ylabel == ""
        assert agr.title == ""
        assert [one_set.legend for one_set in agr.sets] == [
            "d1-13",
            "d3-11",
            "d5-9",
            "v1",
        ]
        assert [len(one_set.x) for one_set in agr.sets] == [50, 50, 50, 50]
        assert [len(one_set.y) for one_set in agr.sets] == [50, 50, 50, 50]
        assert all(one_set.yerror is None for one_set in agr.sets)
        assert agr.sets[0].x[0] == 1.0
        assert agr.sets[0].x[-1] == 50.0
        assert agr.sets[0].y[0] == 1.0
        assert agr.sets[0].y[-1] == -0.3577

    def test_grace_multi(self):
        """Test the Grace file with three sets of different lengths."""
        agr = AGR(fixture_path("grace_multi.agr"))

        assert agr.column_num == 3
        assert agr.row_num == 960
        assert len(agr.sets) == 3
        assert agr.xlabel == "Frame"
        assert [one_set.legend for one_set in agr.sets] == [
            "curve:1",
            "curve:2",
            "curve:3",
        ]
        assert [len(one_set.x) for one_set in agr.sets] == [566, 59, 335]
        assert [one_set.x[-1] for one_set in agr.sets] == [566.0, 59.0, 335.0]
        assert agr.sets[0].y[-1] == 0.0023
        assert agr.sets[1].y[-1] == 0.0435
        assert agr.sets[2].y[-1] == 0.0085

    def test_no_target_default_set(self, tmp_path):
        """Test that data lines without @target give one default set."""
        agr_file = tmp_path / "minimal.agr"
        agr_file.write_text("1.0 2.0\n3.0 4.0\n")

        agr = AGR(str(agr_file))

        assert agr.column_num == 1
        assert agr.row_num == 2
        assert len(agr.sets) == 1
        assert agr.sets[0].legend == ""
        assert agr.sets[0].x == [1.0, 3.0]
        assert agr.sets[0].y == [2.0, 4.0]
        assert agr.sets[0].yerror is None

    def test_xmgr_suffix(self, tmp_path):
        """Test that .xmgr files are accepted."""
        agr_file = tmp_path / "data.xmgr"
        agr_file.write_text("1.0 2.0\n")

        agr = AGR(str(agr_file))

        assert agr.column_num == 1
        assert agr.row_num == 1

    def test_skip_comments(self, tmp_path):
        """Test that # comment lines are skipped."""
        agr_file = tmp_path / "comments.agr"
        agr_file.write_text(
            "@target G0.S0\n"
            "@type xy\n"
            "# a comment\n"
            "1.0 2.0\n"
            "3.0 4.0\n"
        )

        agr = AGR(str(agr_file))

        assert agr.column_num == 1
        assert agr.row_num == 2
        assert agr.sets[0].x == [1.0, 3.0]
        assert agr.sets[0].y == [2.0, 4.0]

    def test_old_style_xmgr_ampersand(self, tmp_path):
        """Test that old-style xmgr data split by & gives separate sets."""
        agr_file = tmp_path / "old_style.xmgr"
        agr_file.write_text(
            '@with g0\n'
            '@ xaxis label "X"\n'
            '@ yaxis label "Y"\n'
            '@ s0 legend "A"\n'
            '1.0 2.0\n'
            '2.0 3.0\n'
            '&\n'
            '@ s0 legend "B"\n'
            '1.0 4.0\n'
            '2.0 5.0\n'
            '&\n'
        )

        agr = AGR(str(agr_file))

        assert agr.column_num == 2
        assert agr.row_num == 4
        assert len(agr.sets) == 2
        assert [one_set.legend for one_set in agr.sets] == ["A", "B"]
        assert [len(one_set.x) for one_set in agr.sets] == [2, 2]
        assert agr.sets[0].x == [1.0, 2.0]
        assert agr.sets[0].y == [2.0, 3.0]
        assert agr.sets[1].x == [1.0, 2.0]
        assert agr.sets[1].y == [4.0, 5.0]

    def test_metadata_and_yerror(self, tmp_path):
        """Test title, axis labels, legends and xydy yerror parsing."""
        agr_file = tmp_path / "metadata.agr"
        agr_file.write_text(
            '@with g0\n'
            '@    title "Test Title"\n'
            '@    xaxis label "Time (ps)"\n'
            '@    yaxis label "Value"\n'
            '@    s0 legend "with error"\n'
            '@target G0.S0\n'
            '@type xydy\n'
            '1.0 2.0 0.10\n'
            '2.0 3.0 0.20\n'
            '@target G0.S1\n'
            '@type xy\n'
            '@ s1 legend "plain"\n'
            '1.0 4.0\n'
            '2.0 5.0\n'
        )

        agr = AGR(str(agr_file))

        assert agr.title == "Test Title"
        assert agr.xlabel == "Time (ps)"
        assert agr.ylabel == "Value"
        assert agr.column_num == 2
        assert agr.row_num == 4
        assert [one_set.legend for one_set in agr.sets] == [
            "with error",
            "plain",
        ]
        assert agr.sets[0].x == [1.0, 2.0]
        assert agr.sets[0].y == [2.0, 3.0]
        assert agr.sets[0].yerror == [0.1, 0.2]
        assert agr.sets[1].yerror is None


class TestAGRErrors:
    """Test cases for AGR error handling."""

    def test_wrong_suffix(self, tmp_path):
        """Test error when the file suffix is not .agr or .xmgr."""
        wrong_file = tmp_path / "data.dat"
        wrong_file.write_text("1 2\n")

        with pytest.raises(SystemExit):
            AGR(str(wrong_file))

    def test_file_not_exists(self):
        """Test error when the file does not exist."""
        with pytest.raises(SystemExit):
            AGR("nonexistent_file.agr")

    def test_invalid_data_token(self, tmp_path):
        """Test error with a non-numeric data token."""
        agr_file = tmp_path / "bad_token.agr"
        agr_file.write_text("@target G0.S0\n1.0 abc\n")

        with pytest.raises(SystemExit):
            AGR(str(agr_file))

    def test_inconsistent_column_number(self, tmp_path):
        """Test error when a data line has a different column number."""
        agr_file = tmp_path / "bad_columns.agr"
        agr_file.write_text("@target G0.S0\n1.0 2.0\n3.0 4.0 5.0\n")

        with pytest.raises(SystemExit):
            AGR(str(agr_file))

    def test_xydy_needs_three_columns(self, tmp_path):
        """Test error when @type xydy is declared but two columns appear."""
        agr_file = tmp_path / "bad_xydy.agr"
        agr_file.write_text("@target G0.S0\n@type xydy\n1.0 2.0\n")

        with pytest.raises(SystemExit):
            AGR(str(agr_file))

    def test_no_data_line(self, tmp_path):
        """Test error when the Grace file contains no data."""
        agr_file = tmp_path / "empty.agr"
        agr_file.write_text('@with g0\n@    title "empty"\n')

        with pytest.raises(SystemExit):
            AGR(str(agr_file))


class TestAGRCheckColumnIndex:
    """Test cases for AGR.check_column_index method."""

    def test_valid_indices(self):
        """Test valid 1-based, list and nested-list set selections."""
        agr = AGR(fixture_path("grace_single.agr"))

        agr.check_column_index(1)
        agr.check_column_index([1])
        agr.check_column_index([[1, 2]])
        agr.check_column_index([[1], [2, 3]])
        agr.check_column_index(4)

    def test_zero_negative_and_out_of_range(self):
        """Test rejection of 0, negative and out-of-range set indices."""
        agr = AGR(fixture_path("grace_single.agr"))

        with pytest.raises(SystemExit):
            agr.check_column_index(0)
        with pytest.raises(SystemExit):
            agr.check_column_index([0])
        with pytest.raises(SystemExit):
            agr.check_column_index(-1)
        with pytest.raises(SystemExit):
            agr.check_column_index(5)
        with pytest.raises(SystemExit):
            agr.check_column_index([[1, 5]])


class TestAGRCalcMvave:
    """Test cases for AGR.calc_mvave method."""

    def test_calc_mvave_basic(self):
        """Test moving average and confidence interval of the first set."""
        agr = AGR(fixture_path("grace_single.agr"))

        mvaves, highs, lows = agr.calc_mvave(5, 0.95, 1)

        assert len(mvaves) == 50
        assert len(highs) == 50
        assert len(lows) == 50
        assert np.isnan(mvaves[:4]).all()
        assert not np.isnan(mvaves[4])
        assert np.isclose(mvaves[4], np.mean(agr.sets[0].y[0:5]))
        for i in range(4, 50):
            assert lows[i] <= mvaves[i] <= highs[i]

    def test_calc_mvave_no_ci(self):
        """calc_CI=False keeps highs/lows at the initial nan prefix."""
        agr = AGR(fixture_path("grace_single.agr"))

        mvaves, highs, lows = agr.calc_mvave(5, 0.95, 1, calc_CI=False)

        assert len(mvaves) == 50
        assert len(highs) == 5
        assert len(lows) == 5
        assert np.isnan(highs).all()
        assert np.isnan(lows).all()
        assert not np.isnan(mvaves[5])

    def test_calc_mvave_is_one_based(self):
        """Test that the selected set index is 1-based."""
        agr = AGR(fixture_path("grace_single.agr"))

        mvaves_first, _, _ = agr.calc_mvave(5, 0.95, 1)
        mvaves_second, _, _ = agr.calc_mvave(5, 0.95, 2)

        assert np.isclose(mvaves_second[4], np.mean(agr.sets[1].y[0:5]))
        assert not np.isclose(mvaves_first[4], mvaves_second[4])

    def test_invalid_index(self):
        """Test error with an out-of-range set index."""
        agr = AGR(fixture_path("grace_single.agr"))

        with pytest.raises(SystemExit):
            agr.calc_mvave(5, 0.95, 0)
        with pytest.raises(SystemExit):
            agr.calc_mvave(5, 0.95, 5)

    def test_invalid_windowsize_and_confidence(self):
        """Test error with improper windowsize or confidence."""
        agr = AGR(fixture_path("grace_single.agr"))

        with pytest.raises(SystemExit):
            agr.calc_mvave(0, 0.95, 1)
        with pytest.raises(SystemExit):
            agr.calc_mvave(100, 0.95, 1)
        with pytest.raises(SystemExit):
            agr.calc_mvave(5, 0.0, 1)
        with pytest.raises(SystemExit):
            agr.calc_mvave(5, 1.0, 1)

    @pytest.mark.parametrize("band", ["SD", "SE"])
    def test_calc_mvave_sd_and_se(self, band):
        """Test the standard deviation and standard error bands."""
        agr = AGR(fixture_path("grace_single.agr"))
        ws = 5
        mvaves, highs, lows = agr.calc_mvave(ws, 0.95, 1, band=band)
        data = agr.sets[0].y

        assert len(highs) == len(lows) == 50
        assert np.isnan(highs[: ws - 1]).all()
        assert np.isnan(lows[: ws - 1]).all()
        for index in (ws - 1, 49):
            window = np.asarray(data[index - ws + 1 : index + 1], dtype=float)
            mean = float(np.mean(window))
            std = float(np.std(window, ddof=1))
            width = std if band == "SD" else std / np.sqrt(ws)
            assert mvaves[index] == pytest.approx(mean, rel=1e-12)
            assert highs[index] == pytest.approx(mean + width, rel=1e-12)
            assert lows[index] == pytest.approx(mean - width, rel=1e-12)

    def test_calc_mvave_default_band_is_ci(self):
        """Default band keeps the confidence interval behaviour."""
        agr = AGR(fixture_path("grace_single.agr"))
        default = agr.calc_mvave(5, 0.95, 1)
        explicit = agr.calc_mvave(5, 0.95, 1, band="CI")
        assert default[0] == pytest.approx(explicit[0], nan_ok=True)
        assert default[1] == pytest.approx(explicit[1], nan_ok=True)
        assert default[2] == pytest.approx(explicit[2], nan_ok=True)

    def test_calc_mvave_invalid_band(self):
        """Test error with an unknown band."""
        agr = AGR(fixture_path("grace_single.agr"))
        with pytest.raises(SystemExit):
            agr.calc_mvave(5, 0.95, 1, band="median")
