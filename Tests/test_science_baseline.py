"""
Scientific-behaviour baseline regression tests for DuIvyTools.

These tests lock the current scientific / methodological semantics of the
parsers and commands so that engineering or refactoring changes do not
silently change numerical results, column selection, smoothing semantics,
merge/difference rules, or parsing conventions.

Only deterministic, environment-independent behaviour is asserted: no image
bytes, timestamps, random jitter, absolute paths or font settings.
"""

import logging
import json
import os
import string
import sys
from collections import Counter

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pytest
from scipy.stats import norm

# Ensure source path is in sys.path
SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

import Commands.agrCommands as agr_commands
from Commands.agrCommands import agr_show
from Commands.otherCommands import (
    dccm_ascii,
    dssp,
    find_center,
    ndx_add,
    ndx_split,
)
from Commands.xpmCommands import xpm2csv, xpm2dat, xpm_diff, xpm_merge
from Commands.xvgCommands import (
    xvg_ave,
    xvg_ave_bar,
    xvg_combine,
    xvg_energy_compute,
)
from FileParser.agrParser import AGR
from FileParser.datParser import DAT
from FileParser.ndxParser import NDX
from FileParser.xpmParser import XPM
from FileParser.xvgParser import XVG
from utils import Parameters
from version import __version__

FIXTURES_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), "fixtures"))


def fixture_path(*parts: str) -> str:
    """Return the absolute path of a fixture file."""
    return os.path.join(FIXTURES_DIR, *parts)


class MockParameters:
    """Minimal Parameters stand-in carrying the attributes used by commands."""

    def __init__(self, **kwargs):
        defaults = {
            "input": [],
            "output": None,
            "noshow": True,
            "engine": "matplotlib",
            "columns": [],
            "legends": None,
            "begin": None,
            "end": None,
            "dt": 1,
            "xlabel": None,
            "ylabel": None,
            "zlabel": None,
            "title": None,
            "xshrink": 1.0,
            "yshrink": 1.0,
            "zshrink": 1.0,
            "xplus": 0.0,
            "yplus": 0.0,
            "zplus": 0.0,
            "xmin": None,
            "xmax": None,
            "ymin": None,
            "ymax": None,
            "zmin": None,
            "zmax": None,
            "x_precision": None,
            "y_precision": None,
            "z_precision": None,
            "x_numticks": None,
            "y_numticks": None,
            "z_numticks": None,
            "alpha": None,
            "legend_location": None,
            "legend_ncol": 1,
            "showMV": "",
            "windowsize": 50,
            "confidence": 0.95,
            "csv": None,
            "json": False,
            "mode": None,
            "additional_list": None,
            "interpolation": None,
            "interpolation_fold": 10,
            "colormap": None,
            "colorbar_location": None,
        }
        defaults.update(kwargs)
        self.__dict__.update(defaults)


def manual_mvave_ci(column, index, window_size, confidence):
    """Recompute trailing moving average and normal interval by hand.

    The standard trailing window includes the current frame, so index must be
    at least window_size - 1 and the window is
    column[index - window_size + 1 : index + 1].
    """
    window = np.asarray(
        column[index - window_size + 1 : index + 1], dtype=float
    )
    mean = float(np.mean(window))
    std = float(np.std(window, ddof=1))
    ste = std / np.sqrt(window_size)
    z = float(norm.ppf(0.5 + confidence / 2.0))
    return mean, mean + z * ste, mean - z * ste


def parse_xvg_ave_rows(text):
    """Parse xvg_ave table rows into (legend, average, std, ste) tuples."""
    rows = []
    for line in text.splitlines():
        if not line.startswith("|") or "Average" in line:
            continue
        parts = line.split("|")
        if len(parts) != 6:
            continue
        rows.append(
            (
                parts[1].strip(),
                float(parts[2].strip()),
                float(parts[3].strip()),
                float(parts[4].strip()),
            )
        )
    return rows


def write_continuous_xpm(
    path,
    values,
    x_axis=None,
    y_axis=None,
    title="test",
    legend="value",
    xlabel="X",
    ylabel="Y",
):
    """Write a minimal Continuous XPM file with one character per pixel."""
    height = len(values)
    width = len(values[0])
    if x_axis is None:
        x_axis = list(range(width))
    if y_axis is None:
        y_axis = list(range(height))

    unique_values = []
    for row in values:
        for value in row:
            if value not in unique_values:
                unique_values.append(value)

    letters = string.ascii_uppercase + string.ascii_lowercase + string.digits
    assert len(unique_values) <= len(letters)
    char_of = {value: letters[i] for i, value in enumerate(unique_values)}

    lines = [
        "/* XPM */",
        f'/* title: "{title}" */',
        f'/* legend: "{legend}" */',
        f'/* x-label: "{xlabel}" */',
        f'/* y-label: "{ylabel}" */',
        '/* type: "Continuous" */',
        "static char *gromacs_xpm[] = {",
        f'"{width} {height} {len(unique_values)} 1",',
    ]
    for i, value in enumerate(unique_values):
        lines.append(
            f'"{char_of[value]}  c #{i:06X} " /* "{value!r}" */,'
        )
    lines.append(
        "/* x-axis:  " + " ".join(str(value) for value in x_axis) + " */"
    )
    lines.append(
        "/* y-axis:  " + " ".join(str(value) for value in y_axis) + " */"
    )
    for row in values:
        lines.append('"' + "".join(char_of[value] for value in row) + '",')
    lines.append("};")
    path.write_text("\n".join(lines) + "\n")


def write_synthetic_gro(path, atoms, box=(20.0, 20.0, 20.0)):
    """Write a minimal single-frame GRO file."""
    lines = ["synthetic\n", f"{len(atoms)}\n"]
    for res_id, res_name, atom_name, atom_id, x, y, z in atoms:
        lines.append(
            f"{res_id:>5}{res_name:<5}{atom_name:>5}{atom_id:>5}"
            f"{x:>8.3f}{y:>8.3f}{z:>8.3f}\n"
        )
    lines.append(f"{box[0]:>10.5f}{box[1]:>10.5f}{box[2]:>10.5f}\n")
    path.write_text("".join(lines))


# ============================================================================
# Shared parsed fixtures (read-only, module-scoped to keep the suite fast)
# ============================================================================


@pytest.fixture(scope="module")
def gyrate_xvg():
    return XVG(fixture_path("xvg", "gyrate.xvg"))


@pytest.fixture(scope="module")
def rama_xvg():
    return XVG(fixture_path("xvg", "rama.xvg"))


@pytest.fixture(scope="module")
def energy_xvgs():
    return (
        XVG(fixture_path("xvg", "prolig_energy.xvg")),
        XVG(fixture_path("xvg", "pro_energy.xvg")),
        XVG(fixture_path("xvg", "lig_energy.xvg")),
    )


@pytest.fixture(scope="module")
def gibbs_xpm():
    return XPM(fixture_path("xpm", "gibbs.xpm"))


@pytest.fixture(scope="module")
def hbond_xpm():
    return XPM(fixture_path("xpm", "hbond.xpm"))


@pytest.fixture(scope="module")
def standard_1d_dat():
    return DAT(fixture_path("amber", "cpptraj", "standard_1d.dat"))


# ============================================================================
# 1. XVG statistics and smoothing
# ============================================================================


class TestXVGStatistics:
    """Locks XVG.calc_ave / calc_mvave numerical conventions."""

    def test_calc_ave_mean_std_ste_and_ddof1(self, gyrate_xvg):
        """Lock XVG.calc_ave: mean, ddof=1 std, and ste = std/sqrt(n) over begin:end:dt."""
        legend, ave, std, ste = gyrate_xvg.calc_ave(None, None, 1, 1)
        column = gyrate_xvg.data_columns[1]
        n = len(column)
        expected_std = float(np.std(column, ddof=1))

        assert legend == "Rg"
        assert ave == pytest.approx(float(np.mean(column)), rel=1e-12)
        assert std == pytest.approx(expected_std, rel=1e-12)
        assert ste == pytest.approx(expected_std / np.sqrt(n), rel=1e-12)
        # absolute lock of current fixture result
        assert ave == pytest.approx(3.801395441139715, rel=1e-12)
        assert std == pytest.approx(0.039093743878165436, rel=1e-12)
        assert ste == pytest.approx(0.0006180491132800797, rel=1e-12)
        # ddof=1 differs from population std on this sample size
        assert not np.isclose(std, np.std(column, ddof=0), rtol=1e-5)

        # begin:end:dt uses Python slice semantics (end exclusive)
        legend2, ave2, std2, ste2 = gyrate_xvg.calc_ave(100, 200, 1, 2)
        sliced = gyrate_xvg.data_columns[2][100:200]
        assert legend2 == "Rg\\sX\\N"
        assert len(sliced) == 100
        assert ave2 == pytest.approx(float(np.mean(sliced)), rel=1e-12)
        assert std2 == pytest.approx(float(np.std(sliced, ddof=1)), rel=1e-12)
        assert ste2 == pytest.approx(float(np.std(sliced, ddof=1)) / np.sqrt(100), rel=1e-12)
        assert ave2 == pytest.approx(2.4175522000000003, rel=1e-12)
        assert std2 == pytest.approx(0.06476931568032018, rel=1e-12)
        assert ste2 == pytest.approx(0.006476931568032018, rel=1e-12)

        # stride selection
        legend3, ave3, std3, ste3 = gyrate_xvg.calc_ave(None, None, 10, 1)
        strided = gyrate_xvg.data_columns[1][::10]
        assert legend3 == "Rg"
        assert len(strided) == 401
        assert ave3 == pytest.approx(float(np.mean(strided)), rel=1e-12)
        assert std3 == pytest.approx(float(np.std(strided, ddof=1)), rel=1e-12)
        assert ste3 == pytest.approx(float(np.std(strided, ddof=1)) / np.sqrt(len(strided)), rel=1e-12)

    def test_calc_mvave_trailing_windows_and_normal_ci(self, gyrate_xvg):
        """Lock XVG.calc_mvave: trailing window including current frame (data[i-ws+1:i+1]), NaN prefix, ws <= row/2, normal CI."""
        ws = 20
        confidence = 0.95
        column_index = 1
        mvaves, highs, lows = gyrate_xvg.calc_mvave(
            ws, confidence, column_index, calc_CI=True
        )
        data = gyrate_xvg.data_columns[column_index]

        assert len(mvaves) == len(highs) == len(lows) == gyrate_xvg.row_num
        assert np.isnan(mvaves[: ws - 1]).all()
        assert np.isnan(highs[: ws - 1]).all()
        assert np.isnan(lows[: ws - 1]).all()
        assert not np.isnan(mvaves[ws - 1])

        # trailing window includes the current frame:
        # mvaves[i] = mean(data[i-ws+1:i+1])
        assert mvaves[ws - 1] == pytest.approx(float(np.mean(data[0:ws])), rel=1e-12)
        assert mvaves[ws - 1] == pytest.approx(3.724919, rel=1e-12)
        assert mvaves[ws] == pytest.approx(float(np.mean(data[1 : ws + 1])), rel=1e-12)
        assert mvaves[ws] == pytest.approx(3.7250555, rel=1e-12)
        # the last row is the trailing window ending at the last sample:
        # mvaves[-1] = mean(data[-ws:])
        assert mvaves[-1] == pytest.approx(float(np.mean(data[-ws:])), rel=1e-12)
        assert mvaves[-1] == pytest.approx(3.7572125000000005, rel=1e-12)

        # normal interval ave +/- z * std(ddof=1)/sqrt(ws)
        z = float(norm.ppf(0.5 + confidence / 2.0))
        for index in (ws - 1, ws, 100, 2000, gyrate_xvg.row_num - 1):
            mean, high, low = manual_mvave_ci(data, index, ws, confidence)
            window = np.asarray(data[index - ws + 1 : index + 1], dtype=float)
            ste = float(np.std(window, ddof=1)) / np.sqrt(ws)
            assert mvaves[index] == pytest.approx(mean, rel=1e-12)
            assert highs[index] == pytest.approx(high, rel=1e-12)
            assert lows[index] == pytest.approx(low, rel=1e-12)
            assert highs[index] - lows[index] == pytest.approx(2 * z * ste, rel=1e-12)
        assert highs[ws - 1] == pytest.approx(3.730874133900687, rel=1e-12)
        assert lows[ws - 1] == pytest.approx(3.7189638660993127, rel=1e-12)

        # window size constraint: ws <= int(row_num / 2)
        assert int(gyrate_xvg.row_num / 2) == 2000
        mv_edge, _, _ = gyrate_xvg.calc_mvave(2000, 0.95, 1, calc_CI=False)
        assert len(mv_edge) == gyrate_xvg.row_num
        assert np.isnan(mv_edge[:1999]).all()
        assert not np.isnan(mv_edge[1999])
        with pytest.raises(SystemExit):
            gyrate_xvg.calc_mvave(2001, 0.95, 1, calc_CI=False)
        with pytest.raises(SystemExit):
            gyrate_xvg.calc_mvave(0, 0.95, 1, calc_CI=False)

    @pytest.mark.parametrize("band", ["SD", "SE"])
    def test_calc_mvave_sd_and_se_bands(self, gyrate_xvg, band):
        """Lock XVG.calc_mvave SD/SE: mean ± std(ddof=1), or mean ± std(ddof=1)/sqrt(ws), on the same trailing window."""
        ws = 20
        column_index = 1
        mvaves, highs, lows = gyrate_xvg.calc_mvave(
            ws, 0.95, column_index, calc_CI=True, band=band
        )
        data = gyrate_xvg.data_columns[column_index]

        assert len(mvaves) == len(highs) == len(lows) == gyrate_xvg.row_num
        assert np.isnan(mvaves[: ws - 1]).all()
        assert np.isnan(highs[: ws - 1]).all()
        assert np.isnan(lows[: ws - 1]).all()
        for index in (ws - 1, ws, 100, 2000, gyrate_xvg.row_num - 1):
            window = np.asarray(
                data[index - ws + 1 : index + 1], dtype=float
            )
            mean = float(np.mean(window))
            std = float(np.std(window, ddof=1))
            width = std if band == "SD" else std / np.sqrt(ws)
            assert mvaves[index] == pytest.approx(mean, rel=1e-12)
            assert highs[index] == pytest.approx(mean + width, rel=1e-12)
            assert lows[index] == pytest.approx(mean - width, rel=1e-12)

    def test_calc_mvave_zero_width_sd_se_vs_ci(self):
        """SD/SE keep high=low=mean when std==0, while CI stays NaN."""
        lines = [f"{i} 5.0" for i in range(40)]
        xvg = XVG(lines, is_file=False)
        ws = 10
        for band in ("SD", "SE"):
            mvaves, highs, lows = xvg.calc_mvave(ws, 0.95, 1, band=band)
            assert np.isnan(mvaves[: ws - 1]).all()
            assert np.isnan(highs[: ws - 1]).all()
            assert np.isnan(lows[: ws - 1]).all()
            assert np.allclose(mvaves[ws - 1 :], 5.0)
            assert np.allclose(highs[ws - 1 :], 5.0)
            assert np.allclose(lows[ws - 1 :], 5.0)
        mv_ci, ci_highs, ci_lows = xvg.calc_mvave(ws, 0.95, 1)
        assert np.allclose(mv_ci[ws - 1 :], 5.0)
        assert np.isnan(ci_highs[ws - 1 :]).all()
        assert np.isnan(ci_lows[ws - 1 :]).all()

    def test_calc_mvave_invalid_band(self, gyrate_xvg):
        """An unknown band name exits with an error."""
        with pytest.raises(SystemExit):
            gyrate_xvg.calc_mvave(20, 0.95, 1, band="median")


# ============================================================================
# 2. Column selection and XVG commands
# ============================================================================


class TestColumnParsing:
    """Locks Parameters column-range syntax."""

    def test_parse_column_right_open_range_step_and_comma_list(self, monkeypatch):
        """Lock Parameters.__parse_column: b-e is right-open, b-e-dt uses range step, comma concatenates."""
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "dit",
                "xvg_compare",
                "-c",
                "1-4",
                "1-10-2",
                "1,3,5",
                "1-4,10,12-14-2",
            ],
        )
        parm = Parameters()

        assert parm.columns == [
            [1, 2, 3],
            [1, 3, 5, 7, 9],
            [1, 3, 5],
            [1, 2, 3, 10, 12],
        ]
        # explicitly document the right-open boundary
        assert 4 not in parm.columns[0]
        assert 10 not in parm.columns[1]


class TestXVGCommands:
    """Locks xvg_ave, xvg_combine and xvg_energy_compute semantics."""

    def test_xvg_ave_includes_x_and_skips_untitled_columns(self, rama_xvg, tmp_path):
        """Lock xvg_ave column set: iterates data_heads (column 0 X included, untitled data_noheads skipped)."""
        output_file = tmp_path / "rama_ave.txt"
        parm = MockParameters(
            input=[fixture_path("xvg", "rama.xvg")],
            output=str(output_file),
        )
        xvg_ave(parm)()

        assert output_file.exists()
        text = output_file.read_text()
        rows = parse_xvg_ave_rows(text)

        assert [row[0] for row in rows] == ["Phi", "Psi"]
        assert "col2_str" not in text
        assert rows[0][1:] == pytest.approx((-74.346992, 79.585218, 0.781601), abs=1e-6)
        assert rows[1][1:] == pytest.approx((69.235357, 85.518799, 0.839874), abs=1e-6)

    def test_xvg_ave_skips_untitled_numeric_column_but_keeps_x(self, tmp_path):
        """Lock xvg_ave on untitled numeric column: X and ylabel columns are reported, col2 is not."""
        mini = tmp_path / "mini_untitled.xvg"
        mini.write_text(
            '@ title "Untitled"\n'
            '@ xaxis label "X"\n'
            '@ yaxis label "Y"\n'
            "0 1 10\n"
            "1 2 20\n"
        )
        output_file = tmp_path / "mini_ave.txt"
        parm = MockParameters(input=[str(mini)], output=str(output_file))
        xvg_ave(parm)()

        text = output_file.read_text()
        rows = parse_xvg_ave_rows(text)
        assert [row[0] for row in rows] == ["X", "Y"]
        assert "col2" not in text
        assert rows[0][1:] == pytest.approx((0.5, 0.707107, 0.5), abs=1e-6)
        assert rows[1][1:] == pytest.approx((1.5, 0.707107, 0.5), abs=1e-6)

    def test_xvg_ave_json_matches_locked_baseline_and_text_table(self, capsys):
        """A5: --json reports the same scientific values as the baseline and default table."""
        path = fixture_path("xvg", "gyrate.xvg")
        parm = MockParameters(input=[path], json=True, begin=100, end=200, dt=1)
        xvg_ave(parm)()
        payload = json.loads(capsys.readouterr().out)

        assert payload["schema_version"] == 1
        assert payload["command"] == "xvg_ave"
        assert payload["dit_version"] == __version__
        assert payload["options"] == {"begin": 100, "end": 200, "dt": 1}
        columns = payload["files"][0]["columns"]
        assert len(columns) == len(XVG(path).data_heads) == 5
        col2 = columns[2]
        assert col2["column_index"] == 2
        assert col2["legend"] == "Rg\\sX\\N"
        assert col2["average"] == pytest.approx(2.4175522000000003, rel=1e-12)
        assert col2["std_dev"] == pytest.approx(0.06476931568032018, rel=1e-12)
        assert col2["std_err"] == pytest.approx(0.006476931568032018, rel=1e-12)

        parm_text = MockParameters(input=[path], begin=100, end=200, dt=1)
        xvg_ave(parm_text)()
        rows = parse_xvg_ave_rows(capsys.readouterr().out)
        assert [row[0] for row in rows] == [c["legend"] for c in columns]
        for (legend, ave, std, ste), column in zip(rows, columns):
            assert column["legend"] == legend
            assert column["average"] == pytest.approx(ave, abs=5e-7)
            assert column["std_dev"] == pytest.approx(std, abs=5e-7)
            assert column["std_err"] == pytest.approx(ste, abs=5e-7)

    def test_xvg_ave_bar_json_final_std_err_matches_replica_formula(
        self, capsys, monkeypatch
    ):
        """A5: --json final std_err is the A4-3 cross-replica standard error."""
        import Commands.xvgCommands as xvg_commands

        class FakeBar:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def final(self, outfig, noshow):
                pass

        monkeypatch.setattr(xvg_commands, "BarMatplotlib", FakeBar)
        r1 = fixture_path("xvg", "bar_0_0.xvg")
        r2 = fixture_path("xvg", "bar_0_1.xvg")
        parm = MockParameters(
            input=[[r1, r2]], columns=[[1]], json=True, dt=1, noshow=True
        )
        xvg_ave_bar(parm)()
        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert "detailed data" not in captured.out
        assert payload["command"] == "xvg_ave_bar"
        assert payload["options"]["columns"] == [1]

        group = payload["groups"][0]
        assert [entry["file"] for entry in group["files"]] == [r1, r2]
        replica_means = []
        for file_entry, path in zip(group["files"], (r1, r2)):
            data = np.asarray(XVG(path).data_columns[1], dtype=float)
            mean = float(np.average(data))
            std = float(np.std(data, ddof=1))
            replica_means.append(mean)
            column = file_entry["columns"][0]
            assert column["column_index"] == 1
            assert column["legend"] == "Hydrogen bonds"
            assert column["average"] == pytest.approx(mean, rel=1e-12)
            assert column["std_dev"] == pytest.approx(std, rel=1e-12)
            assert column["std_err"] == pytest.approx(
                std / np.sqrt(len(data)), rel=1e-12
            )

        final = group["final"][0]
        expected_avg = float(np.average(replica_means))
        expected_ste = float(np.std(replica_means, ddof=1)) / np.sqrt(
            len(replica_means)
        )
        assert final["column_index"] == 1
        assert final["legend"] == "Hydrogen bonds"
        assert final["average"] == pytest.approx(expected_avg, rel=1e-12)
        assert final["std_err"] == pytest.approx(expected_ste, rel=1e-12)
        assert final["std_err"] == pytest.approx(
            0.5 * abs(replica_means[0] - replica_means[1]), rel=1e-12
        )

    def test_xvg_combine_row_position_concat_without_alignment_check(self, tmp_path):
        """Lock xvg_combine: columns are concatenated by row index without checking row-count/x alignment."""
        rmsf_file = fixture_path("xvg", "rmsf.xvg")
        rmsd_file = fixture_path("xvg", "rmsd.xvg")
        output_file = tmp_path / "combined.xvg"
        # first selected column (rmsf X) has 730 rows; rmsd has 4001 rows
        parm = MockParameters(
            input=[rmsf_file, rmsd_file],
            columns=[[0, 1], [1]],
            output=str(output_file),
        )
        xvg_combine(parm)()

        out = XVG(str(output_file))
        rmsf = XVG(rmsf_file)
        rmsd = XVG(rmsd_file)

        # row count follows the first column; the longer rmsd column is silently truncated
        assert rmsf.row_num == 730
        assert rmsd.row_num == 4001
        assert out.row_num == 730
        assert out.column_num == 3

        # row 0: rmsf x=1 pairs with rmsd y at row 0 (rmsd x=0) -> position, not x-aligned
        assert out.data_columns[0][0] == pytest.approx(1.0, abs=1e-6)
        assert out.data_columns[1][0] == pytest.approx(0.4196, abs=1e-6)
        assert out.data_columns[2][0] == pytest.approx(0.000496, abs=1e-6)
        assert rmsd.data_columns[0][0] == 0.0
        # row 1 and last row
        assert out.data_columns[0][1] == pytest.approx(2.0, abs=1e-6)
        assert out.data_columns[1][1] == pytest.approx(0.3459, abs=1e-6)
        assert out.data_columns[2][1] == pytest.approx(0.090233, abs=1e-6)
        assert out.data_columns[0][-1] == pytest.approx(730.0, abs=1e-6)
        assert out.data_columns[1][-1] == pytest.approx(0.8765, abs=1e-6)
        assert out.data_columns[2][-1] == pytest.approx(0.433871, abs=1e-6)

    def test_xvg_energy_compute_formula_and_ten_column_layout(self, energy_xvgs, tmp_path):
        """Lock xvg_energy_compute: binding = prolig - pro - lig per component, 5 derived columns, 10-column xvg."""
        prolig, pro, lig = energy_xvgs
        output_file = tmp_path / "energy.xvg"
        parm = MockParameters(
            input=[
                fixture_path("xvg", "prolig_energy.xvg"),
                fixture_path("xvg", "pro_energy.xvg"),
                fixture_path("xvg", "lig_energy.xvg"),
            ],
            output=str(output_file),
        )
        xvg_energy_compute(parm)()

        out = XVG(str(output_file))
        assert out.column_num == 10
        assert out.row_num == 10001
        assert out.data_heads[0] == "Time (ps)"
        assert out.title == "GROMACS Energies"
        assert out.legends == [
            "LJ (SR)",
            "Disper. corr.",
            "Coulomb (SR)",
            "Coul. recip.",
            "LJ(all)",
            "Coulomb(all)",
            "Short-Range(all)",
            "Long-Range(all)",
            "Total Energy",
        ]
        assert "binding = prolig energy - protein energy - ligand energy" in out.comments
        assert 'yaxis label "(kJ/mol)"' in output_file.read_text()

        columns = [np.asarray(column, dtype=float) for column in out.data_columns]
        # per-component difference against the input fixtures (6-decimal round-trip tolerance)
        for c in range(1, 5):
            expected = (
                np.asarray(prolig.data_columns[c])
                - np.asarray(pro.data_columns[c])
                - np.asarray(lig.data_columns[c])
            )
            assert np.allclose(columns[c], expected, atol=2e-6)

        # derived summary columns
        assert np.allclose(columns[5], columns[1] + columns[2], atol=3e-6)
        assert np.allclose(columns[6], columns[3] + columns[4], atol=3e-6)
        assert np.allclose(columns[7], columns[1] + columns[3], atol=3e-6)
        assert np.allclose(columns[8], columns[2] + columns[4], atol=3e-6)
        assert np.allclose(columns[9], columns[5] + columns[6], atol=3e-6)

        # absolute lock of first and last rows
        row0 = [float(column[0]) for column in columns]
        assert row0 == pytest.approx(
            [
                0.0,
                -119.844604,
                -2.215026,
                -145.067199,
                -68.579008,
                -122.059630,
                -213.646207,
                -264.911803,
                -70.794034,
                -335.705837,
            ],
            abs=1e-6,
        )
        row_last = [float(column[-1]) for column in columns]
        assert row_last == pytest.approx(
            [
                100000.0,
                -495.753464,
                -2.216613,
                -224.251160,
                -39.615660,
                -497.970077,
                -263.866820,
                -720.004624,
                -41.832273,
                -761.836897,
            ],
            abs=1e-6,
        )


# ============================================================================
# 3. XPM parsing, diff, merge and conversions
# ============================================================================


class TestXPMBaseline:
    """Locks XPM parsing and xpm_* command semantics."""

    def test_xpm_parse_continuous_gibbs_value_matrix_and_axes(self, gibbs_xpm):
        """Lock XPM Continuous parsing: note-to-float value_matrix, high-to-low yaxis, axes/metadata."""
        xpm = gibbs_xpm
        assert xpm.type == "Continuous"
        assert xpm.title == "Gibbs Energy Landscape"
        assert xpm.legend == "G (kJ/mol)"
        assert xpm.xlabel == "PC1"
        assert xpm.ylabel == "PC2"
        assert (xpm.width, xpm.height) == (32, 32)
        assert xpm.color_num == 100
        assert xpm.char_per_pixel == 2
        assert xpm.chars[:2] == ["AA", "BA"]
        assert xpm.colors[0] == "#000000"
        assert isinstance(xpm.notes[0], float)
        assert xpm.notes[0] == 0.0
        assert xpm.notes[1] == pytest.approx(0.128)

        assert len(xpm.xaxis) == 32
        assert xpm.xaxis[0] == pytest.approx(-6.707990000000001)
        assert xpm.xaxis[-1] == pytest.approx(5.26046)
        assert len(xpm.yaxis) == 32
        assert xpm.yaxis[0] == pytest.approx(3.7110950000000003)
        assert xpm.yaxis[-1] == pytest.approx(-3.844715)
        assert all(xpm.yaxis[i] > xpm.yaxis[i + 1] for i in range(31))

        assert len(xpm.value_matrix) == 32
        assert all(len(row) == 32 for row in xpm.value_matrix)
        assert xpm.value_matrix[0][11] == pytest.approx(11.6)
        assert xpm.value_matrix[3][9] == pytest.approx(8.82)
        assert xpm.value_matrix[31][7] == pytest.approx(11.6)
        assert xpm.value_matrix[15] == pytest.approx(
            [
                12.7, 12.7, 12.7, 8.05, 8.82, 6.65, 3.71, 2.94, 0.767, 1.53,
                2.05, 3.2, 6.65, 8.05, 12.7, 12.7, 12.7, 12.7, 12.7, 12.7,
                12.7, 12.7, 9.84, 7.54, 3.32, 1.15, 0.383, 0.895, 1.79, 5.5,
                8.05, 12.7,
            ]
        )
        assert xpm.value_matrix[16] == pytest.approx(
            [
                12.7, 12.7, 11.6, 9.84, 7.03, 5.5, 4.09, 2.05, 1.53, 1.41,
                2.68, 3.07, 7.54, 11.6, 12.7, 12.7, 12.7, 12.7, 12.7, 12.7,
                12.7, 12.7, 8.05, 7.54, 3.32, 1.53, 0.0, 1.28, 2.17, 4.99,
                11.6, 12.7,
            ]
        )

    def test_xpm_parse_discrete_hbond_index_mapping(self, hbond_xpm):
        """Lock XPM Discrete parsing: value_matrix is the color-table index, not the note text."""
        xpm = hbond_xpm
        assert xpm.type == "Discrete"
        assert (xpm.width, xpm.height) == (4001, 8)
        assert xpm.color_num == 2
        assert xpm.char_per_pixel == 1
        assert xpm.chars == [" ", "o"]
        assert xpm.notes == ["None", "Present"]
        assert xpm.colors == ["#FFFFFF", "#FF0000"]
        assert len(xpm.xaxis) == 4001
        assert xpm.xaxis[0] == 60000.0
        assert xpm.xaxis[-1] == 100000.0
        assert xpm.yaxis == [7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0, 0.0]

        assert len(xpm.value_matrix) == 8
        assert all(len(row) == 4001 for row in xpm.value_matrix)
        flat = [value for row in xpm.value_matrix for value in row]
        assert set(flat) == {0, 1}
        assert flat.count(0) == 31857
        assert flat.count(1) == 151
        assert sum(xpm.value_matrix[0]) == 50

    def test_xpm_diff_per_pixel_subtraction_and_six_decimal_rounding(self, tmp_path):
        """Lock xpm_diff: element-wise (first - second) per pixel, each difference rounded to 6 decimals."""
        xpm_a = tmp_path / "a.xpm"
        xpm_b = tmp_path / "b.xpm"
        write_continuous_xpm(
            xpm_a,
            [[1.2345678, 2.0], [3.0, 4.0000004]],
            x_axis=[0, 1],
            y_axis=[0, 1],
            title="diff",
        )
        write_continuous_xpm(
            xpm_b,
            [[1.0, 2.0000006], [3.5, 0.0]],
            x_axis=[0, 1],
            y_axis=[0, 1],
            title="diff",
        )
        output_file = tmp_path / "diff.xpm"
        parm = MockParameters(
            input=[str(xpm_a), str(xpm_b)],
            output=str(output_file),
        )
        xpm_diff(parm)()

        out = XPM(str(output_file))
        assert out.type == "Continuous"
        assert (out.width, out.height) == (2, 2)
        assert np.allclose(
            out.value_matrix,
            [[0.234568, -0.000001], [-0.5, 4.0]],
            atol=1e-12,
        )
        for row in out.value_matrix:
            for value in row:
                assert value == pytest.approx(round(value, 6), abs=1e-12)

    def test_xpm_merge_diagonal_split_continuous(self, tmp_path):
        """Lock xpm_merge diagonal split: pixel (h,w) uses first xpm when h/H + w/W < 1, else second."""
        xpm_first = tmp_path / "first.xpm"
        xpm_second = tmp_path / "second.xpm"
        write_continuous_xpm(
            xpm_first,
            [[1.0] * 4 for _ in range(4)],
            x_axis=[0, 1, 2, 3],
            y_axis=[0, 1, 2, 3],
            title="merge",
        )
        write_continuous_xpm(
            xpm_second,
            [[2.0] * 4 for _ in range(4)],
            x_axis=[0, 1, 2, 3],
            y_axis=[0, 1, 2, 3],
            title="merge",
        )
        output_file = tmp_path / "merged.xpm"
        parm = MockParameters(
            input=[str(xpm_first), str(xpm_second)],
            output=str(output_file),
        )
        xpm_merge(parm)()

        out = XPM(str(output_file))
        assert out.type == "Continuous"
        assert (out.width, out.height) == (4, 4)
        assert out.value_matrix == [
            [1.0, 1.0, 1.0, 1.0],
            [1.0, 1.0, 1.0, 2.0],
            [1.0, 1.0, 2.0, 2.0],
            [1.0, 2.0, 2.0, 2.0],
        ]
        assert out.xaxis == [0.0, 1.0, 2.0, 3.0]
        assert out.yaxis == [3.0, 2.0, 1.0, 0.0]

    def test_xpm2csv_continuous_output_dimensions_and_values(self, gibbs_xpm, tmp_path):
        """Lock xpm2csv: flattened (x,y,z) rows ordered y high->low then x left->right, 6-decimal output."""
        output_file = tmp_path / "gibbs.csv"
        parm = MockParameters(
            input=[fixture_path("xpm", "gibbs.xpm")],
            output=str(output_file),
        )
        xpm2csv(parm)()

        lines = output_file.read_text().splitlines()
        assert len(lines) == 1 + 32 * 32
        assert lines[0] == "PC1,PC2,G (kJ/mol)"
        assert lines[1] == "-6.707990,3.711095,12.700000"
        assert lines[-1] == "5.260460,-3.844715,12.700000"
        assert lines[1 + 16 * 32 + 26] == "3.330065,-0.188678,0.000000"

    def test_xpm2dat_continuous_axes_and_matrix_output(self, gibbs_xpm, tmp_path):
        """Lock xpm2dat: x-axis left->right, y-axis top->bottom/bottom->top, matrix top->bottom, 6 decimals."""
        output_file = tmp_path / "gibbs.dat"
        parm = MockParameters(
            input=[fixture_path("xpm", "gibbs.xpm")],
            output=str(output_file),
        )
        xpm2dat(parm)()

        lines = output_file.read_text().splitlines()
        assert len(lines) == 7 + 32
        assert lines[0] == "#### PC1 (xaxis) data were shown below, from left to right:"
        assert lines[2] == "#### PC2 (yaxis) data were shown below, from top to bottom:"
        assert lines[4] == "#### PC2 (yaxis) data were shown below, from bottom to top:"
        assert (
            lines[6]
            == "#### G (kJ/mol) (figure dots) data were shown below, from top to bottom, from left to right:"
        )

        assert lines[1] == ",".join(f"{value:.6f}" for value in gibbs_xpm.xaxis)
        assert lines[3] == ",".join(f"{value:.6f}" for value in gibbs_xpm.yaxis)
        assert lines[5] == ",".join(
            f"{value:.6f}" for value in reversed(gibbs_xpm.yaxis)
        )
        assert lines[1].split(",")[0] == "-6.707990"
        assert lines[1].split(",")[-1] == "5.260460"
        assert lines[3].split(",")[0] == "3.711095"
        assert lines[5].split(",")[0] == "-3.844715"

        matrix_lines = lines[7:]
        assert len(matrix_lines) == 32
        assert all(len(line.split(",")) == 32 for line in matrix_lines)
        assert matrix_lines[0].split(",")[11] == "11.600000"
        assert matrix_lines[16] == ",".join(
            f"{value:.6f}" for value in gibbs_xpm.value_matrix[16]
        )
        assert matrix_lines[16].split(",")[26] == "0.000000"


# ============================================================================
# 4. DAT parsing and moving average
# ============================================================================


class TestDATBaseline:
    """Locks DAT layout classification and moving-average semantics."""

    def test_dat_series_matrix_long_matrix_classification_and_values(self, standard_1d_dat):
        """Lock DAT classification: series, dense matrix and long-format matrix, plus numeric values/axes."""
        series = standard_1d_dat
        assert series.table_kind == "series"
        assert series.column_num == 2
        assert series.row_num == 213
        assert series.data_heads == ["Frame", "r1"]
        assert series.numeric_columns == [0, 1]
        assert series.data_columns[0][0] == 1.0
        assert series.data_columns[0][-1] == 213.0
        assert series.data_columns[1][0] == 0.0
        assert series.data_columns[1][-1] == 4.0162
        assert series.xaxis == []
        assert series.yaxis == []
        assert series.value_matrix == []

        multi = DAT(fixture_path("amber", "cpptraj", "multi_column.dat"))
        assert multi.table_kind == "series"
        assert multi.column_num == 4
        assert multi.row_num == 101
        assert multi.data_heads == ["Frame", "EndToEnd", "ToRef", "Point"]
        assert multi.numeric_columns == [0, 1, 2, 3]
        assert multi.data_columns[3][-1] == 8.8222

        matrix = DAT(fixture_path("amber", "cpptraj", "matrix_2d.dat"))
        assert matrix.table_kind == "matrix"
        assert matrix.column_num == 11
        assert matrix.row_num == 10
        assert matrix.data_heads[0] == "Frame"
        assert matrix.data_columns == []
        assert matrix.numeric_columns == []
        assert matrix.xaxis == [float(i) for i in range(1, 11)]
        assert matrix.yaxis == [float(i) for i in range(1, 11)]
        assert len(matrix.value_matrix) == 10
        assert all(len(row) == 10 for row in matrix.value_matrix)
        assert matrix.value_matrix[0][0] == 0.0
        assert matrix.value_matrix[0][1] == 3.132
        assert matrix.value_matrix[1][0] == 3.132
        assert matrix.value_matrix[9][8] == 2.043
        assert matrix.value_matrix[9][9] == 0.0

        long_matrix = DAT(fixture_path("amber", "cpptraj", "matrix_long.dat"))
        assert long_matrix.table_kind == "long_matrix"
        assert long_matrix.column_num == 3
        assert long_matrix.row_num == 484
        assert long_matrix.data_heads == ["Res", "Res", "HB[UUresmat]"]
        assert long_matrix.data_columns == []
        assert long_matrix.numeric_columns == []
        assert long_matrix.xaxis == [float(i) for i in range(1, 23)]
        assert long_matrix.yaxis == [float(i) for i in range(1, 23)]
        assert len(long_matrix.value_matrix) == 22
        assert all(len(row) == 22 for row in long_matrix.value_matrix)
        assert long_matrix.value_matrix[0][0] == 0.0
        assert long_matrix.value_matrix[0][2] == 0.0001
        assert long_matrix.value_matrix[1][12] == 0.0086

    def test_dat_calc_mvave_trailing_window_and_normal_ci(self, standard_1d_dat):
        """Lock DAT.calc_mvave: same trailing-window, NaN prefix and normal CI convention as XVG."""
        dat = standard_1d_dat
        ws = 50
        confidence = 0.95
        mvaves, highs, lows = dat.calc_mvave(ws, confidence, 1)
        data = dat.data_columns[1]

        assert len(mvaves) == len(highs) == len(lows) == 213
        assert np.isnan(mvaves[: ws - 1]).all()
        assert np.isnan(highs[: ws - 1]).all()
        assert np.isnan(lows[: ws - 1]).all()
        assert mvaves[ws - 1] == pytest.approx(float(np.mean(data[0:ws])), rel=1e-12)
        assert mvaves[ws - 1] == pytest.approx(6.463417999999999, rel=1e-12)
        assert mvaves[ws] == pytest.approx(float(np.mean(data[1 : ws + 1])), rel=1e-12)
        # trailing window at the last row includes the last sample
        assert mvaves[-1] == pytest.approx(float(np.mean(data[-ws:])), rel=1e-12)
        assert mvaves[-1] == pytest.approx(0.080324, rel=1e-12)

        z = float(norm.ppf(0.5 + confidence / 2.0))
        for index in (ws - 1, ws, 100, 212):
            mean, high, low = manual_mvave_ci(data, index, ws, confidence)
            window = np.asarray(data[index - ws + 1 : index + 1], dtype=float)
            ste = float(np.std(window, ddof=1)) / np.sqrt(ws)
            assert mvaves[index] == pytest.approx(mean, rel=1e-12)
            if ste == 0:
                ## a zero-width interval (std == 0) must still be nan
                assert np.isnan(highs[index]) and np.isnan(lows[index])
            else:
                assert highs[index] == pytest.approx(high, rel=1e-12)
                assert lows[index] == pytest.approx(low, rel=1e-12)
                assert highs[index] - lows[index] == pytest.approx(2 * z * ste, rel=1e-12)
        assert highs[ws - 1] == pytest.approx(6.873322454899449, rel=1e-12)
        assert lows[ws - 1] == pytest.approx(6.053513545100549, rel=1e-12)

        # ws <= int(row_num / 2): 106 allowed, 107 rejected
        mv_edge, _, _ = dat.calc_mvave(106, 0.95, 1, calc_CI=False)
        assert len(mv_edge) == 213
        assert np.isnan(mv_edge[:105]).all()
        assert not np.isnan(mv_edge[105])
        with pytest.raises(SystemExit):
            dat.calc_mvave(107, 0.95, 1, calc_CI=False)

    @pytest.mark.parametrize("band", ["SD", "SE"])
    def test_dat_calc_mvave_sd_and_se_bands(self, standard_1d_dat, band):
        """Lock DAT SD/SE: mean ± std(ddof=1), or mean ± std(ddof=1)/sqrt(ws), on the trailing window."""
        dat = standard_1d_dat
        ws = 50
        mvaves, highs, lows = dat.calc_mvave(ws, 0.95, 1, band=band)
        data = dat.data_columns[1]

        assert len(mvaves) == len(highs) == len(lows) == 213
        assert np.isnan(mvaves[: ws - 1]).all()
        assert np.isnan(highs[: ws - 1]).all()
        assert np.isnan(lows[: ws - 1]).all()
        for index in (ws - 1, ws, 100, 212):
            window = np.asarray(data[index - ws + 1 : index + 1], dtype=float)
            mean = float(np.mean(window))
            std = float(np.std(window, ddof=1))
            width = std if band == "SD" else std / np.sqrt(ws)
            assert mvaves[index] == pytest.approx(mean, rel=1e-12)
            assert highs[index] == pytest.approx(mean + width, rel=1e-12)
            assert lows[index] == pytest.approx(mean - width, rel=1e-12)

    def test_dat_calc_mvave_zero_width_sd_se_vs_ci(self, standard_1d_dat):
        """DAT SD/SE keep high=low=mean when std==0, while CI stays NaN."""
        dat = standard_1d_dat
        ws = 50
        index = 208
        data = dat.data_columns[1]
        window = np.asarray(data[index - ws + 1 : index + 1], dtype=float)
        assert float(np.std(window, ddof=1)) == 0.0
        mean = float(np.mean(window))
        for band in ("SD", "SE"):
            mvaves, highs, lows = dat.calc_mvave(ws, 0.95, 1, band=band)
            assert mvaves[index] == pytest.approx(mean, rel=1e-12)
            assert highs[index] == pytest.approx(mean, rel=1e-12)
            assert lows[index] == pytest.approx(mean, rel=1e-12)
        _, ci_highs, ci_lows = dat.calc_mvave(ws, 0.95, 1)
        assert np.isnan(ci_highs[index]) and np.isnan(ci_lows[index])

    def test_dat_calc_mvave_invalid_band(self, standard_1d_dat):
        """An unknown band name exits with an error."""
        with pytest.raises(SystemExit):
            standard_1d_dat.calc_mvave(50, 0.95, 1, band="median")


# ============================================================================
# 5. AGR parsing and 1-based set selection
# ============================================================================


class TestAGRBaseline:
    """Locks Grace dataset parsing and 1-based dataset selection."""

    def test_agr_dataset_parsing_single_and_multi(self):
        """Lock AGR dataset parsing: set order/legends, x/y values, metadata and multi-set lengths."""
        agr = AGR(fixture_path("amber", "cpptraj", "grace_single.agr"))
        assert agr.column_num == 4
        assert agr.row_num == 200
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
        assert all(one_set.x[0] == 1.0 for one_set in agr.sets)
        assert all(one_set.y[0] == 1.0 for one_set in agr.sets)
        assert [one_set.y[-1] for one_set in agr.sets] == [
            -0.3577,
            -0.3716,
            -0.3409,
            0.1662,
        ]

        multi = AGR(fixture_path("amber", "cpptraj", "grace_multi.agr"))
        assert multi.column_num == 3
        assert multi.row_num == 960
        assert multi.xlabel == "Frame"
        assert [one_set.legend for one_set in multi.sets] == [
            "curve:1",
            "curve:2",
            "curve:3",
        ]
        assert [len(one_set.x) for one_set in multi.sets] == [566, 59, 335]
        assert [one_set.x[-1] for one_set in multi.sets] == [566.0, 59.0, 335.0]
        assert [one_set.y[-1] for one_set in multi.sets] == [0.0023, 0.0435, 0.0085]

    def test_agr_calc_mvave_near_constant_window_uses_exact_std(self):
        """Lock stable std: near-constant windows must not inherit pandas online-std drift."""
        agr = AGR(fixture_path("amber", "cpptraj", "grace_multi.agr"))
        ws = 50
        row = 206
        window = np.asarray(agr.sets[0].y[row - ws + 1 : row + 1], dtype=float)
        assert np.all(window == 0.0137)
        mean = float(np.mean(window))
        std = float(np.std(window, ddof=1))
        assert 0.0 <= std < 1e-12

        for band in ("SD", "SE"):
            mvaves, highs, lows = agr.calc_mvave(ws, 0.95, 1, band=band)
            width = std if band == "SD" else std / np.sqrt(ws)
            assert abs(mvaves[row] - mean) <= 1e-12
            assert abs(highs[row] - (mean + width)) <= 1e-12
            assert abs(lows[row] - (mean - width)) <= 1e-12
            assert abs(highs[row] - mean) <= 1e-12
            assert abs(lows[row] - mean) <= 1e-12
            assert highs[row] - lows[row] <= 2e-12

        q1 = float(norm.ppf((1.0 - 0.95) / 2.0))
        q2 = float(norm.ppf((1.0 + 0.95) / 2.0))
        ste = std / np.sqrt(ws)
        _, ci_highs, ci_lows = agr.calc_mvave(ws, 0.95, 1)
        assert abs(ci_highs[row] - (mean + q2 * ste)) <= 1e-12
        assert abs(ci_lows[row] - (mean + q1 * ste)) <= 1e-12

    def test_agr_selection_is_one_based(self, monkeypatch, tmp_path):
        """Lock AGR selection: check_column_index and agr_show treat set index 1 as the first set (0 invalid)."""
        agr = AGR(fixture_path("amber", "cpptraj", "grace_single.agr"))
        agr.check_column_index(1)
        agr.check_column_index(4)
        for invalid in (0, 5, -1):
            with pytest.raises(SystemExit):
                agr.check_column_index(invalid)

        def fake_dispatch_line(parm, kwargs):
            return None

        monkeypatch.setattr(agr_commands, "dispatch_line", fake_dispatch_line)
        csv_file = tmp_path / "selected.csv"
        parm = MockParameters(
            input=[fixture_path("amber", "cpptraj", "grace_single.agr")],
            columns=[[1, 3]],
            csv=str(csv_file),
        )
        agr_show(parm)()

        lines = csv_file.read_text().splitlines()
        assert lines[0] == "legend,x,y"
        assert len(lines) == 1 + 2 * 50
        # set 1 (d1-13) comes first, then set 3 (d5-9); sets 2 and 4 are not selected
        assert lines[1] == "d1-13,1.00000000,1.00000000"
        assert lines[50] == "d1-13,50.00000000,-0.35770000"
        assert lines[51] == "d5-9,1.00000000,1.00000000"
        assert lines[100] == "d5-9,50.00000000,-0.34090000"
        assert "d3-11" not in "\n".join(lines)
        assert "v1" not in "\n".join(lines)


# ============================================================================
# 6. DSSP, DCCM, find_center and NDX commands
# ============================================================================


class TestDSSPBaseline:
    """Locks gmx2023 dssp symbol mapping and generated xpm/xvg contents."""

    def test_dssp_symbol_mapping_and_xpm_xvg_contents(self, tmp_path):
        """Lock dssp: symbol order/notes/colors, xpm transposition/axes, per-frame and per-residue counts."""
        fixture = fixture_path("dssp", "2023dssp.dat")
        lines = [line.strip() for line in open(fixture) if line.strip() != ""]
        height = len(lines[0])
        width = len(lines)
        assert (width, height) == (10001, 932)

        output_file = tmp_path / "dssp_baseline.xpm"
        parm = MockParameters(input=[fixture], output=str(output_file))
        dssp(parm)()

        xpm_file = tmp_path / "dssp_baseline.xpm"
        sc_file = tmp_path / "dssp_baseline_sc.xvg"
        res_file = tmp_path / "dssp_baseline_residue.xvg"
        assert xpm_file.exists()
        assert sc_file.exists()
        assert res_file.exists()

        char_note = {
            "~": "Loops",
            "E": "β-Strands",
            "B": "β-Bridges",
            "S": "Bends",
            "T": "Turns",
            "P": "PP-Helices",
            "I": "5-Helices",
            "H": "α-Helices",
            "G": "3-Helices",
            "=": "Breaks",
        }
        char_color = {
            "~": "#FFFFFF",
            "E": "#FF0000",
            "B": "#000000",
            "S": "#008000",
            "T": "#FFFF00",
            "P": "#00FFFF",
            "I": "#000080",
            "H": "#00FF00",
            "G": "#808080",
            "=": "#E6E6E6",
        }
        ordered_chars = sorted(
            set("".join(lines)), key=lambda char: "~EBSTPIHG=".index(char)
        )
        assert ordered_chars == ["~", "E", "B", "S", "T", "P", "I", "H", "G"]

        xpm_text = xpm_file.read_text()
        assert '/* type: "Discrete" */' in xpm_text
        assert '/* title: "Secondary Structure" */' in xpm_text
        assert '/* x-label: "Frame" */' in xpm_text
        assert '/* y-label: "Residue" */' in xpm_text
        assert f'"{width} {height} {len(ordered_chars)} 1",' in xpm_text
        for char in ordered_chars:
            expected_line = (
                f'"{char}  c {char_color[char]} " /* "{char_note[char]}" */,'
            )
            assert expected_line in xpm_text

        # xpm.save() strips the trailing comma of the very last data line, so
        # select data lines by their inner width instead of their comma suffix.
        data_lines = []
        for line in xpm_text.splitlines():
            if not line.startswith('"'):
                continue
            content = line.rstrip(",").strip('"')
            if len(content) == width:
                data_lines.append(content)
        assert len(data_lines) == height
        # xpm stores residue (top high) x frame; top row is the last residue column of each frame
        assert data_lines[0] == "".join(line[-1] for line in lines)
        assert data_lines[-1] == "".join(line[0] for line in lines)

        total_counts = Counter("".join(lines))
        first_frame_counts = Counter(lines[0])
        last_frame_counts = Counter(lines[-1])
        first_residue_counts = Counter(line[0] for line in lines)
        last_residue_counts = Counter(line[-1] for line in lines)

        sc = XVG(str(sc_file))
        assert sc.row_num == width
        assert sc.column_num == 1 + len(ordered_chars)
        assert sc.legends == [char_note[char] for char in ordered_chars]
        assert sc.data_columns[0][0] == 0.0
        assert sc.data_columns[0][-1] == 10000.0
        for idx, char in enumerate(ordered_chars):
            column = sc.data_columns[idx + 1]
            assert int(round(column[0])) == first_frame_counts.get(char, 0)
            assert int(round(column[-1])) == last_frame_counts.get(char, 0)
            assert int(round(sum(column))) == total_counts.get(char, 0)

        residue = XVG(str(res_file))
        assert residue.row_num == height
        assert residue.column_num == 1 + len(ordered_chars)
        assert residue.legends == [char_note[char] for char in ordered_chars]
        assert residue.data_columns[0][0] == 1.0
        assert residue.data_columns[0][-1] == 932.0
        for idx, char in enumerate(ordered_chars):
            column = residue.data_columns[idx + 1]
            assert int(round(column[0])) == first_residue_counts.get(char, 0)
            assert int(round(column[-1])) == last_residue_counts.get(char, 0)
            assert int(round(sum(column))) == total_counts.get(char, 0)


class TestDCCMBaseline:
    """Locks dccm_ascii matrix values and precision."""

    def test_dccm_ascii_correlation_matrix_values_and_precision(self, tmp_path):
        """Lock dccm_ascii: cov(i,j)/sqrt(cov(i,i)*cov(j,j)), 3-decimal rounding, xpm orientation/axes."""
        output_file = tmp_path / "dccm_out.xpm"
        parm = MockParameters(
            input=[fixture_path("dccm", "covapic.dat")],
            output=str(output_file),
            z_precision=3,
        )
        dccm_ascii(parm)()

        out = XPM(str(output_file))
        assert out.type == "Continuous"
        assert (out.width, out.height) == (130, 130)
        assert out.title == "DCCM by DIT"
        assert out.xlabel == "Residue No."
        assert out.ylabel == "Residue No."
        assert out.xaxis == [float(i) for i in range(1, 131)]
        assert out.yaxis == [float(i) for i in range(130, 0, -1)]

        # saved xpm is reversed relative to the correlation matrix; reverse back
        corr = list(reversed(out.value_matrix))
        assert len(corr) == 130
        assert all(len(row) == 130 for row in corr)
        assert corr[0][:10] == pytest.approx(
            [1.0, 0.604, 0.442, 0.362, 0.331, 0.225, 0.164, 0.034, -0.236, -0.157],
            abs=1e-9,
        )
        assert corr[0][0] == pytest.approx(1.0)
        assert corr[0][129] == pytest.approx(-0.095)
        assert corr[64][64] == pytest.approx(1.0)
        assert corr[5][10] == pytest.approx(-0.017)
        assert corr[10][5] == pytest.approx(-0.017)
        corr_np = np.asarray(corr, dtype=float)
        assert np.allclose(corr_np, corr_np.T, atol=1e-12)
        assert np.allclose(np.diag(corr_np), 1.0, atol=1e-12)
        assert np.all((corr_np >= -1.0) & (corr_np <= 1.0))
        assert all(
            abs(value * 1000.0 - round(value * 1000.0)) < 1e-6
            for row in corr
            for value in row
        )


class TestFindCenterBaseline:
    """Locks find_center geometry and 5 nm nearest-atom rule."""

    def test_find_center_all_atoms_raw_arithmetic_mean_and_nearest(self, caplog, capsys):
        """Lock find_center all-atom geometry: raw arithmetic coordinate mean (no PBC/unwrap) and nearest atom.

        AllAtoms selects the whole gro as candidate set, matching the default
        no-index candidate set while skipping the O(N^2) index-list membership scan.
        """
        gro_file = fixture_path("gro", "test.gro")
        with caplog.at_level(logging.INFO):
            find_center(
                MockParameters(input=[gro_file], mode="AllAtoms")
            )()
        out = capsys.readouterr().out

        assert "the center point is (4.036, 4.096, 4.046)" in caplog.text
        assert "distance from nearest atom to center: 0.107 nm" in caplog.text
        assert "ResID Name Atom" in out
        assert "14509" in out
        assert "SOL" in out
        assert "HW1" in out
        assert "44693" in out
        assert "4.042" in out and "4.159" in out and "4.131" in out

    def test_find_center_selected_group_mean_and_nearest(self, monkeypatch, caplog, capsys):
        """Lock find_center index-group geometry: center is arithmetic mean of selected 1-based atoms."""
        gro_file = fixture_path("gro", "test.gro")
        ndx_file = fixture_path("ndx", "hbond.ndx")
        monkeypatch.setattr("builtins.input", lambda prompt="": "Protein")
        with caplog.at_level(logging.INFO):
            find_center(MockParameters(input=[gro_file, ndx_file]))()
        out = capsys.readouterr().out

        assert ">>> selected group Protein" in out
        assert "the center point is (3.954, 3.335, 3.527)" in caplog.text
        assert "distance from nearest atom to center: 0.154 nm" in caplog.text
        atom_line = next(line for line in out.splitlines() if "ALA" in line)
        assert "30" in atom_line and "CB" in atom_line and "132" in atom_line
        assert "3.953" in atom_line and "3.439" in atom_line and "3.413" in atom_line

    def test_find_center_five_nm_radius_boundary_and_raw_mean(self, tmp_path, caplog, capsys):
        """Lock find_center 5 nm strict radius on raw arithmetic centers (atoms at 0/9.8 found, 0/10.0 not)."""
        close_gro = tmp_path / "close.gro"
        write_synthetic_gro(
            close_gro,
            [
                (1, "MOL", "A", 1, 0.0, 0.0, 0.0),
                (1, "MOL", "B", 2, 9.8, 0.0, 0.0),
            ],
        )
        with caplog.at_level(logging.INFO):
            find_center(MockParameters(input=[str(close_gro)]))()
        close_out = capsys.readouterr().out
        assert "the center point is (4.900, 0.000, 0.000)" in caplog.text
        assert "distance from nearest atom to center: 4.900 nm" in caplog.text
        assert "ResID Name Atom" in close_out

        caplog.clear()
        far_gro = tmp_path / "far.gro"
        write_synthetic_gro(
            far_gro,
            [
                (1, "MOL", "A", 1, 0.0, 0.0, 0.0),
                (1, "MOL", "B", 2, 10.0, 0.0, 0.0),
            ],
        )
        with caplog.at_level(logging.INFO):
            find_center(MockParameters(input=[str(far_gro)]))()
        far_out = capsys.readouterr().out
        assert "the center point is (5.000, 0.000, 0.000)" in caplog.text
        assert "no atom detected in 5.0 nm sphere of center point." in caplog.text
        assert "ResID Name Atom" not in far_out


class TestNDXBaseline:
    """Locks NDX add/split index-numbering conventions."""

    def test_ndx_add_preserves_one_based_atom_indices(self, tmp_path):
        """Lock ndx_add: atom indices are 1-based GROMACS numbers written verbatim into a new appended group."""
        hbond_ndx = fixture_path("ndx", "hbond.ndx")
        original = NDX(hbond_ndx)
        output_file = tmp_path / "added.ndx"
        parm = MockParameters(
            input=[hbond_ndx],
            additional_list=["Added"],
            columns=[[1, 2, 3, 100]],
            output=str(output_file),
        )
        ndx_add(parm)()

        out = NDX(str(output_file))
        assert out.names == original.names + ["Added"]
        assert out.indexs[:-1] == original.indexs
        assert out.indexs[-1] == [1, 2, 3, 100]
        assert "[ Added ]" in output_file.read_text()

    def test_ndx_split_zero_based_group_id_and_one_based_atoms(self, tmp_path):
        """Lock ndx_split: numeric group id is 0-based, atom numbers stay 1-based, slices are contiguous/equal."""
        hbond_ndx = fixture_path("ndx", "hbond.ndx")
        original = NDX(hbond_ndx)
        protein = original["Protein"][1]
        chunk = len(protein) // 3
        assert (len(protein), chunk) == (1125, 375)

        output0 = tmp_path / "split0.ndx"
        ndx_split(
            MockParameters(
                input=[hbond_ndx],
                additional_list=["0", "3"],
                output=str(output0),
            )
        )()
        out0 = NDX(str(output0))
        assert out0.names == original.names + ["Protein_0", "Protein_1", "Protein_2"]
        assert out0.indexs[-3:] == [
            protein[:chunk],
            protein[chunk : 2 * chunk],
            protein[2 * chunk :],
        ]
        assert out0.indexs[-3][0] == 1

        # numeric selector "1" refers to the second group (0-based index 1 = 1ZIN)
        output1 = tmp_path / "split1.ndx"
        ndx_split(
            MockParameters(
                input=[hbond_ndx],
                additional_list=["1", "1"],
                output=str(output1),
            )
        )()
        out1 = NDX(str(output1))
        assert out1.names == original.names + ["1ZIN_0"]
        assert out1.indexs[-1] == original.indexs[1]
        assert out1.indexs[-1][0] == 1126

        # non-divisible group count is rejected
        with pytest.raises(SystemExit):
            ndx_split(
                MockParameters(
                    input=[hbond_ndx],
                    additional_list=["1", "2"],
                    output=str(tmp_path / "bad_split.ndx"),
                )
            )()
