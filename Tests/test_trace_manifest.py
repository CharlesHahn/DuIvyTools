"""Tests for automatic ``.dit`` trace manifests written by the CLI lifecycle."""

import hashlib
import json
import os
import platform
import re
import shutil
import sys
from types import SimpleNamespace

import pytest

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

import Trace
from Commands.otherCommands import mdp_gen
from DIT import DIT


def _run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["dit", *args])
    DIT().run()


def _load(path):
    raw = path.read_text(encoding="utf-8")
    assert raw.endswith("\n")
    assert not raw.endswith("\n\n")
    assert "NaN" not in raw and "Infinity" not in raw
    return json.loads(raw), raw


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@pytest.fixture
def xvg_dir(tmp_path, monkeypatch, xvg_fixtures_path):
    """A temporary working directory with the main xvg fixtures as relatives."""
    for name in (
        "gyrate.xvg",
        "rmsd.xvg",
        "rama.xvg",
        "bar_0_0.xvg",
        "bar_0_1.xvg",
        "bar_1_0.xvg",
        "bar_1_1.xvg",
    ):
        shutil.copy(os.path.join(xvg_fixtures_path, name), tmp_path / name)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_manifest_schema_paths_hashes_and_git_fields(
    xvg_dir, monkeypatch, xvg_fixtures_path
):
    subdir = xvg_dir / "sub"
    subdir.mkdir()
    _run_cli(
        monkeypatch,
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "sub/out.png",
    )
    manifest_path = subdir / "out.png.dit"
    assert manifest_path.is_file()
    payload, raw = _load(manifest_path)
    assert list(payload) == [
        "schema_version",
        "kind",
        "run_id",
        "created_at",
        "dit_version",
        "git_commit",
        "git_dirty",
        "command",
        "argv",
        "cwd",
        "inputs",
        "outputs",
        "result",
        "environment",
    ]
    assert payload["schema_version"] == 1
    assert payload["kind"] == "dit.trace"
    assert re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",
        payload["run_id"],
    )
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", payload["created_at"])
    assert payload["command"] == "xvg_show"
    assert payload["argv"] == [
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "sub/out.png",
    ]
    assert payload["cwd"] == str(xvg_dir)
    assert payload["git_commit"] is None or (
        isinstance(payload["git_commit"], str) and len(payload["git_commit"]) == 40
    )
    assert payload["git_dirty"] is None or isinstance(payload["git_dirty"], bool)
    if payload["git_commit"] is None:
        assert payload["git_dirty"] is None
    assert payload["environment"] == {
        "python": platform.python_version(),
        "platform": f"{platform.system()}-{platform.machine()}",
    }
    output_file = subdir / "out.png"
    assert payload["inputs"] == [
        {
            "path": str(xvg_dir / "gyrate.xvg"),
            "size": (xvg_dir / "gyrate.xvg").stat().st_size,
            "sha256": _sha256(xvg_dir / "gyrate.xvg"),
        }
    ]
    assert payload["outputs"] == [
        {
            "path": str(output_file),
            "size": output_file.stat().st_size,
            "sha256": _sha256(output_file),
        }
    ]
    assert payload["result"]["status"] == "success"
    assert payload["result"]["exit_code"] == 0
    assert payload["result"]["errors"] == []
    assert isinstance(payload["result"]["warnings"], list)
    assert all(path != str(manifest_path) for path in [o["path"] for o in payload["outputs"]])
    assert "  " in raw and '"schema_version": 1' in raw


def test_manifest_ignores_missing_git(monkeypatch, tmp_path, sample_xvg_file):
    shutil.copy(sample_xvg_file, tmp_path / "gyrate.xvg")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Trace, "_git_root", lambda: None)
    monkeypatch.setattr(Trace, "_GIT_CACHE", {})
    _run_cli(
        monkeypatch,
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "out.png",
    )
    payload, _ = _load(tmp_path / "out.png.dit")
    assert payload["git_commit"] is None
    assert payload["git_dirty"] is None


def test_plot_and_csv_outputs_are_ordered_with_primary_first(xvg_dir, monkeypatch):
    _run_cli(
        monkeypatch,
        "xvg_compare",
        "-f",
        "gyrate.xvg",
        "-c",
        "1",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "cmp.png",
        "--csv",
        "cmp.csv",
    )
    manifest = xvg_dir / "cmp.png.dit"
    assert manifest.is_file()
    payload, _ = _load(manifest)
    assert [os.path.basename(o["path"]) for o in payload["outputs"]] == [
        "cmp.png",
        "cmp.csv",
    ]
    assert payload["outputs"][0]["path"] == str(xvg_dir / "cmp.png")
    assert payload["outputs"][1]["path"] == str(xvg_dir / "cmp.csv")
    assert payload["result"]["status"] == "success"


def test_csv_becomes_anchor_when_plotext_writes_no_figure(xvg_dir, monkeypatch):
    _run_cli(
        monkeypatch,
        "xvg_compare",
        "-f",
        "gyrate.xvg",
        "-c",
        "1",
        "-ns",
        "-eg",
        "plotext",
        "-o",
        "ignored.png",
        "--csv",
        "only.csv",
    )
    assert not (xvg_dir / "ignored.png").exists()
    assert not (xvg_dir / "ignored.png.dit").exists()
    payload, _ = _load(xvg_dir / "only.csv.dit")
    assert [o["path"] for o in payload["outputs"]] == [str(xvg_dir / "only.csv")]


def test_plotly_auto_html_with_csv_keeps_plot_as_primary_anchor(
    xvg_dir, monkeypatch
):
    _run_cli(
        monkeypatch,
        "xvg_compare",
        "-f",
        "gyrate.xvg",
        "-c",
        "1",
        "-ns",
        "-eg",
        "plotly",
        "-o",
        "auto",
        "--csv",
        "auto.csv",
    )
    assert (xvg_dir / "auto.html").is_file()
    payload, _ = _load(xvg_dir / "auto.html.dit")
    assert [o["path"] for o in payload["outputs"]] == [
        str(xvg_dir / "auto.html"),
        str(xvg_dir / "auto.csv"),
    ]


def test_no_output_commands_do_not_write_manifests(
    xvg_dir, monkeypatch, capsys
):
    _run_cli(monkeypatch, "xvg_ave", "-f", "gyrate.xvg", "--json")
    stdout = capsys.readouterr().out
    assert json.loads(stdout)["command"] == "xvg_ave"
    assert list(xvg_dir.glob("*.dit")) == []

    _run_cli(monkeypatch, "xvg_show", "-f", "gyrate.xvg", "-ns", "-eg", "matplotlib")
    assert list(xvg_dir.glob("*.dit")) == []

    _run_cli(
        monkeypatch,
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "plotext",
        "-o",
        "plotext.png",
    )
    assert not (xvg_dir / "plotext.png").exists()
    assert not (xvg_dir / "plotext.png.dit").exists()


def test_xvg_ave_json_with_output_file_keeps_stdout_json_and_writes_manifest(
    xvg_dir, monkeypatch, capsys
):
    _run_cli(
        monkeypatch,
        "xvg_ave",
        "-f",
        "gyrate.xvg",
        "--json",
        "-o",
        "ave.txt",
    )
    stdout = capsys.readouterr().out
    payload = json.loads(stdout)
    assert payload["command"] == "xvg_ave"
    assert (xvg_dir / "ave.txt").is_file()
    manifest, _ = _load(xvg_dir / "ave.txt.dit")
    assert manifest["result"]["status"] == "success"
    assert [o["path"] for o in manifest["outputs"]] == [str(xvg_dir / "ave.txt")]


def test_multiple_inputs_keep_order_and_outputs_are_all_recorded(xvg_dir, monkeypatch):
    _run_cli(
        monkeypatch,
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "rmsd.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "multi.png",
    )
    manifest, _ = _load(xvg_dir / "multi.png.dit")
    assert [entry["path"] for entry in manifest["inputs"]] == [
        str(xvg_dir / "gyrate.xvg"),
        str(xvg_dir / "rmsd.xvg"),
    ]
    outputs = manifest["outputs"]
    assert outputs[0]["path"] == str(xvg_dir / "multi.png")
    assert len(outputs) == 2
    assert outputs[1]["path"] != outputs[0]["path"]
    assert os.path.isfile(outputs[1]["path"])
    assert len(list(xvg_dir.glob("multi*.png"))) == 2
    assert not any(o["path"].endswith(".dit") for o in outputs)


def test_xvg_ave_bar_flattens_grouped_inputs(xvg_dir, monkeypatch):
    _run_cli(
        monkeypatch,
        "xvg_ave_bar",
        "-f",
        "bar_0_0.xvg,bar_0_1.xvg",
        "bar_1_0.xvg,bar_1_1.xvg",
        "-c",
        "1",
        "-l",
        "g0",
        "g1",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "bar.png",
    )
    manifest, _ = _load(xvg_dir / "bar.png.dit")
    assert [entry["path"] for entry in manifest["inputs"]] == [
        str(xvg_dir / "bar_0_0.xvg"),
        str(xvg_dir / "bar_0_1.xvg"),
        str(xvg_dir / "bar_1_0.xvg"),
        str(xvg_dir / "bar_1_1.xvg"),
    ]
    assert [o["path"] for o in manifest["outputs"]] == [str(xvg_dir / "bar.png")]


def test_xpm2csv_records_only_the_first_used_input_and_warning(
    tmp_path, monkeypatch, xpm_fixtures_path
):
    shutil.copy(os.path.join(xpm_fixtures_path, "gibbs.xpm"), tmp_path / "a.xpm")
    shutil.copy(os.path.join(xpm_fixtures_path, "hbond.xpm"), tmp_path / "b.xpm")
    monkeypatch.chdir(tmp_path)
    _run_cli(
        monkeypatch,
        "xpm2csv",
        "-f",
        "a.xpm",
        "b.xpm",
        "-o",
        "out.csv",
    )
    manifest, _ = _load(tmp_path / "out.csv.dit")
    assert [entry["path"] for entry in manifest["inputs"]] == [
        str(tmp_path / "a.xpm")
    ]
    assert "only the first xpm file a.xpm will be used !" in manifest["result"]["warnings"]
    assert [o["path"] for o in manifest["outputs"]] == [
        str(tmp_path / "out.csv")
    ]


def test_xpm_diff_records_only_the_first_two_inputs(
    tmp_path, monkeypatch, xpm_fixtures_path
):
    for name in ("a.xpm", "b.xpm", "c.xpm"):
        shutil.copy(os.path.join(xpm_fixtures_path, "gibbs.xpm"), tmp_path / name)
    monkeypatch.chdir(tmp_path)
    _run_cli(
        monkeypatch,
        "xpm_diff",
        "-f",
        "a.xpm",
        "b.xpm",
        "c.xpm",
        "-o",
        "diff.xpm",
    )
    manifest, _ = _load(tmp_path / "diff.xpm.dit")
    assert [entry["path"] for entry in manifest["inputs"]] == [
        str(tmp_path / "a.xpm"),
        str(tmp_path / "b.xpm"),
    ]
    assert "only the first two xpm file you specified will be used !" in manifest["result"]["warnings"]


def test_paired_collision_protects_existing_dit_only(xvg_dir, monkeypatch):
    old_dit = xvg_dir / "out.png.dit"
    old_dit.write_text("old sentinel", encoding="utf-8")
    _run_cli(
        monkeypatch,
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "out.png",
    )
    assert old_dit.read_text(encoding="utf-8") == "old sentinel"
    new_outputs = sorted(
        path for path in xvg_dir.glob("out_*.png") if path.suffix == ".png"
    )
    assert len(new_outputs) == 1
    new_output = new_outputs[0]
    assert re.fullmatch(r"out_\d{14}\.png", new_output.name)
    new_manifest = xvg_dir / f"{new_output.name}.dit"
    payload, _ = _load(new_manifest)
    assert [o["path"] for o in payload["outputs"]] == [str(new_output)]
    assert any(
        "out.png is already in current directory, save to "
        f"{new_output.name} for instead."
        in warning
        for warning in payload["result"]["warnings"]
    )


def test_paired_collision_renames_plot_and_csv_together(xvg_dir, monkeypatch):
    (xvg_dir / "cmp.png").write_text("old plot", encoding="utf-8")
    (xvg_dir / "cmp.png.dit").write_text("old plot dit", encoding="utf-8")
    (xvg_dir / "cmp.csv.dit").write_text("old csv dit", encoding="utf-8")
    _run_cli(
        monkeypatch,
        "xvg_compare",
        "-f",
        "gyrate.xvg",
        "-c",
        "1",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "cmp.png",
        "--csv",
        "cmp.csv",
    )
    assert (xvg_dir / "cmp.png").read_text(encoding="utf-8") == "old plot"
    assert (xvg_dir / "cmp.png.dit").read_text(encoding="utf-8") == "old plot dit"
    assert (xvg_dir / "cmp.csv.dit").read_text(encoding="utf-8") == "old csv dit"
    new_plots = [
        path
        for path in xvg_dir.glob("cmp_*.png")
        if re.fullmatch(r"cmp_\d{14}\.png", path.name)
    ]
    assert len(new_plots) == 1
    new_plot = new_plots[0]
    new_csvs = [
        path
        for path in xvg_dir.glob("cmp_*.csv")
        if re.fullmatch(r"cmp_\d{14}\.csv", path.name)
    ]
    assert len(new_csvs) == 1
    payload, _ = _load(xvg_dir / f"{new_plot.name}.dit")
    assert [o["path"] for o in payload["outputs"]] == [
        str(new_plot),
        str(new_csvs[0]),
    ]
    assert len(payload["result"]["warnings"]) >= 2


def test_xvg_rama_anchors_requested_output_and_lists_all_actual_plots(
    xvg_dir, monkeypatch
):
    _run_cli(
        monkeypatch,
        "xvg_rama",
        "-f",
        "rama.xvg",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "rama.png",
    )
    assert not (xvg_dir / "rama.png").exists()
    assert (xvg_dir / "rama.png.dit").is_file()
    payload, _ = _load(xvg_dir / "rama.png.dit")
    assert [entry["path"] for entry in payload["inputs"]] == [
        str(xvg_dir / "rama.xvg")
    ]
    assert any(
        "only the first file rama.xvg" in warning
        for warning in payload["result"]["warnings"]
    )
    outputs = payload["outputs"]
    assert outputs
    assert outputs[0]["path"] == str(xvg_dir / "rama_General.png")
    assert all(os.path.isfile(entry["path"]) for entry in outputs)
    assert {os.path.basename(entry["path"]) for entry in outputs} == {
        "rama_General.png",
        "rama_GLY.png",
    }

    old_dit = xvg_dir / "rama.png.dit"
    old_content = old_dit.read_text(encoding="utf-8")
    _run_cli(
        monkeypatch,
        "xvg_rama",
        "-f",
        "rama.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "rama.png",
    )
    assert old_dit.read_text(encoding="utf-8") == old_content
    new_manifests = [
        path
        for path in xvg_dir.glob("rama_*.png.dit")
        if re.fullmatch(r"rama_\d{14}\.png\.dit", path.name)
    ]
    assert len(new_manifests) == 1
    new_manifest_path = new_manifests[0]
    base = new_manifest_path.name[: -len(".png.dit")]
    second, _ = _load(new_manifest_path)
    assert {os.path.basename(o["path"]) for o in second["outputs"]} == {
        f"{base}_General.png",
        f"{base}_GLY.png",
    }
    assert all(os.path.isfile(o["path"]) for o in second["outputs"])
    assert any(
        "rama.png is already in current directory" in warning
        for warning in second["result"]["warnings"]
    )


def test_xvg_rama_dotted_stem_keeps_legacy_matplotlib_names(
    xvg_dir, monkeypatch
):
    _run_cli(
        monkeypatch,
        "xvg_rama",
        "-f",
        "rama.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "sub.run.png",
    )
    assert (xvg_dir / "sub_General.png").is_file()
    assert (xvg_dir / "sub_GLY.png").is_file()
    assert not (xvg_dir / "sub.run_General.png").exists()
    assert not (xvg_dir / "sub.run_GLY.png").exists()
    assert not (xvg_dir / "sub.run.png").exists()
    assert (xvg_dir / "sub.run.png.dit").is_file()
    payload, _ = _load(xvg_dir / "sub.run.png.dit")
    assert [o["path"] for o in payload["outputs"]] == [
        str(xvg_dir / "sub_General.png"),
        str(xvg_dir / "sub_GLY.png"),
    ]
    assert all(os.path.isfile(o["path"]) for o in payload["outputs"])
    assert payload["result"]["status"] == "success"


@pytest.mark.parametrize(
    "legacy_name", ["sub_GLY.png", "sub_General.png.dit"]
)
def test_xvg_rama_dotted_stem_collision_uses_safe_timestamp_base(
    xvg_dir, monkeypatch, legacy_name
):
    sentinel = xvg_dir / legacy_name
    sentinel.write_bytes(b"old legacy rama file")
    _run_cli(
        monkeypatch,
        "xvg_rama",
        "-f",
        "rama.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "sub.run.png",
    )
    assert sentinel.read_bytes() == b"old legacy rama file"
    assert not (xvg_dir / "sub.run.png").exists()
    assert not (xvg_dir / "sub.run.png.dit").exists()
    assert not (xvg_dir / "sub_General.png").exists()
    assert not (xvg_dir / "sub.run_General.png").exists()
    new_manifests = [
        path
        for path in xvg_dir.glob("sub.run_*.png.dit")
        if re.fullmatch(r"sub\.run_\d{14}\.png\.dit", path.name)
    ]
    assert len(new_manifests) == 1
    manifest_path = new_manifests[0]
    base = manifest_path.name[: -len(".png.dit")]
    payload, _ = _load(manifest_path)
    assert [o["path"] for o in payload["outputs"]] == [
        str(xvg_dir / f"{base}_General.png"),
        str(xvg_dir / f"{base}_GLY.png"),
    ]
    assert all(os.path.isfile(o["path"]) for o in payload["outputs"])
    assert any(
        "sub.run.png is already in current directory" in warning
        for warning in payload["result"]["warnings"]
    )


def test_dssp_shared_base_collision_and_first_input_only(
    tmp_path, monkeypatch, dssp_fixtures_path
):
    shutil.copy(os.path.join(dssp_fixtures_path, "2023dssp.dat"), tmp_path / "data.dat")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "run.1.xpm.dit").write_text("old dssp dit", encoding="utf-8")
    _run_cli(
        monkeypatch,
        "dssp",
        "-f",
        "data.dat",
        "-c",
        "1-933",
        "-o",
        "run.1.xpm",
    )
    assert (tmp_path / "run.1.xpm.dit").read_text(encoding="utf-8") == "old dssp dit"
    manifests = [
        path
        for path in tmp_path.glob("run.1_*.xpm.dit")
        if re.fullmatch(r"run\.1_\d{14}\.xpm\.dit", path.name)
    ]
    assert len(manifests) == 1
    manifest_path = manifests[0]
    base = manifest_path.name[: -len(".xpm.dit")]
    payload, _ = _load(manifest_path)
    assert [entry["path"] for entry in payload["inputs"]] == [
        str(tmp_path / "data.dat")
    ]
    assert [os.path.basename(o["path"]) for o in payload["outputs"]] == [
        f"{base}.xpm",
        f"{base}_sc.xvg",
        f"{base}_residue.xvg",
    ]
    assert all(os.path.isfile(o["path"]) for o in payload["outputs"])
    assert any(
        "run.1.xpm is already in current directory" in warning
        for warning in payload["result"]["warnings"]
    )


def test_failure_after_output_writes_failure_manifest(xvg_dir, monkeypatch, capsys):
    with pytest.raises(FileNotFoundError):
        _run_cli(
            monkeypatch,
            "xvg_compare",
            "-f",
            "gyrate.xvg",
            "-c",
            "1",
            "-ns",
            "-eg",
            "matplotlib",
            "-o",
            "partial.png",
            "--csv",
            "no/such/dir/out.csv",
        )
    manifest, _ = _load(xvg_dir / "partial.png.dit")
    assert manifest["result"]["status"] == "failure"
    assert manifest["result"]["exit_code"] == 1
    assert manifest["result"]["errors"]
    assert any("No such file" in error for error in manifest["result"]["errors"])
    assert [o["path"] for o in manifest["outputs"]] == [
        str(xvg_dir / "partial.png")
    ]
    assert not any(error.startswith("Error ->") for error in manifest["result"]["errors"])


def test_logged_error_and_exception_are_recorded_once(
    xvg_dir, monkeypatch, sample_xvg_file
):
    import Commands.xvgCommands as xvg_commands

    def fake_call(self):
        path = os.path.abspath("fake.png")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("fake")
        Trace.register_output(path)
        self.warn("a recorded warning")
        self.error("simulated command failure")

    monkeypatch.setattr(xvg_commands.xvg_show, "__call__", fake_call)
    with pytest.raises(SystemExit):
        _run_cli(monkeypatch, "xvg_show", "-f", "gyrate.xvg")
    payload, _ = _load(xvg_dir / "fake.png.dit")
    assert payload["result"]["status"] == "failure"
    assert payload["result"]["exit_code"] == 1
    assert payload["result"]["errors"] == ["simulated command failure"]
    assert payload["result"]["warnings"] == ["a recorded warning"]


def test_negative_parameter_warnings_are_captured_and_cleaned(xvg_dir, monkeypatch):
    _run_cli(
        monkeypatch,
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-b",
        "-5",
        "-e",
        "-10",
        "-dt",
        "-2",
        "-o",
        "neg.png",
    )
    payload, _ = _load(xvg_dir / "neg.png.dit")
    warnings = payload["result"]["warnings"]
    assert warnings[:3] == [
        "parameter 'begin' should not be a minus, BE SURE for what you are doing",
        "parameter 'end' should not be a minus, BE SURE for what you are doing",
        "parameter 'dt' should not be a minus, BE SURE for what you are doing",
    ]
    for warning in warnings:
        assert "\x1b" not in warning
        assert "Warning ->" not in warning
        assert not re.match(r"^\d{4}-\d{2}-\d{2} ", warning)


def test_manifest_write_failure_warns_without_breaking_command(
    xvg_dir, monkeypatch, capsys
):
    def fail_write(path, payload):
        raise OSError("disk full simulated")

    monkeypatch.setattr(Trace.RunTrace, "_write_atomic", staticmethod(fail_write))
    _run_cli(
        monkeypatch,
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "matplotlib",
        "-o",
        "ok.png",
    )
    out = capsys.readouterr()
    assert (xvg_dir / "ok.png").is_file()
    assert not (xvg_dir / "ok.png.dit").exists()
    assert "unable to write .dit trace manifest" in out.err
    assert "disk full simulated" in out.err
    assert not list(xvg_dir.glob(".*.tmp"))
    assert Trace.current() is None


def test_gnuplot_noshow_script_is_the_actual_output(xvg_dir, monkeypatch):
    _run_cli(
        monkeypatch,
        "xvg_show",
        "-f",
        "gyrate.xvg",
        "-ns",
        "-eg",
        "gnuplot",
        "-o",
        "gp.png",
    )
    assert not (xvg_dir / "gp.png").exists()
    assert not (xvg_dir / "gp.png.dit").exists()
    scripts = list(xvg_dir.glob("DIT_gnuplot_script_*.gnu"))
    assert len(scripts) == 1
    script = scripts[0]
    payload, _ = _load(xvg_dir / f"{script.name}.dit")
    assert [o["path"] for o in payload["outputs"]] == [str(script)]
    assert payload["result"]["status"] == "success"


def test_show_style_and_mdp_gen_manifest_with_empty_inputs(
    tmp_path, monkeypatch, capsys
):
    style_dir = tmp_path / "style"
    style_dir.mkdir()
    monkeypatch.chdir(style_dir)
    _run_cli(monkeypatch, "show_style", "-eg", "gnuplot")
    assert (style_dir / "DIT.gpstyle").is_file()
    payload, _ = _load(style_dir / "DIT.gpstyle.dit")
    assert payload["inputs"] == []
    assert [o["path"] for o in payload["outputs"]] == [
        str(style_dir / "DIT.gpstyle")
    ]

    mdp_dir = tmp_path / "mdp"
    mdp_dir.mkdir()
    monkeypatch.chdir(mdp_dir)
    _run_cli(monkeypatch, "mdp_gen")
    assert "nvt.mdp" in capsys.readouterr().out
    assert list(mdp_dir.glob("*.dit")) == []
    _run_cli(monkeypatch, "mdp_gen", "-o", "nvt.mdp")
    assert (mdp_dir / "nvt.mdp").is_file()
    mdp_payload, _ = _load(mdp_dir / "nvt.mdp.dit")
    assert mdp_payload["inputs"] == []
    assert [o["path"] for o in mdp_payload["outputs"]] == [
        str(mdp_dir / "nvt.mdp")
    ]


def test_direct_command_call_does_not_write_manifest(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    mdp_gen(SimpleNamespace(output="nvt.mdp"))()
    assert (tmp_path / "nvt.mdp").is_file()
    assert list(tmp_path.glob("*.dit")) == []
    assert Trace.current() is None
