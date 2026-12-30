# Changelog

All notable changes to DuIvyTools are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.8.0] - 2026-12-18

### Added

- `dit --version` (`-V`) prints the installed version; extra arguments after it are usage errors (exit 2).
- Per-command option validation: options a command does not accept are reported as usage errors instead of being silently ignored. Validation follows options reachable from each command, so parent-only options no longer leak into commands such as `xvg_box_compare` and `xvg_show_distribution`, and attached short-option values (`-c1`, `-lfoo`) are validated like their spaced forms. `-eg` is accepted only by plotting commands and `show_style`. Unknown commands, unsupported or unknown options, invalid choices, and invalid parameter values (`-c abc`, `--x_precision -1`) are usage errors (exit 2); dispatch-time rejection precedes value conversion. `dit <command> -h` still prints command help when extra arguments follow.
- GitHub Actions CI that runs the tests on Python 3.11, 3.12, and 3.13, checks `dit --version`, and verifies the contents of the built wheel.
- `-smv SD` and `-smv SE` bands for `xvg_compare`, `dat_show`, and `agr_show`: `SD` is `mean ± 1×std(ddof=1)` and `SE` is `mean ± 1×std(ddof=1)/√ws`; `SD`/`SE` draw bands only without the original-data background, zero-width windows give `high = low = mean` while `CI` remains NaN, `-cf` affects `CI` only, and CSV columns remain `mvave,high,low`. Web choices/mode dependencies, help text, manuals, skills, data docs, and command docstrings are synchronized.
- `--json` for `xvg_ave` and `xvg_ave_bar`: prints one strict JSON document (`schema_version: 1`) on stdout only, containing `dit_version`, options, files/groups, and per-column `column_index`, `legend`, `average`, `std_dev`, `std_err` (plus `final` `average`/`std_err` for `xvg_ave_bar`); non-finite values are written as `null`. `--json` never writes JSON through `-o` and does not change `-o`, `--csv`, `-ns`, plotting, or the default text tables; other commands reject `--json` with exit 2. Web does not expose it.
- Automatic `.dit` trace manifests: every CLI/Web command that actually writes at least one output file writes a strict JSON `<primary-output>.dit` sidecar (fixed schema: `schema_version`, `kind`, `run_id`, `created_at`, `dit_version`, `git_commit`/`git_dirty`, `command`, raw `argv`, normalized `cwd`, actual `inputs`/`outputs` with size and streamed SHA-256, `result` status/exit_code/warnings/errors, and `environment`) with no new CLI option; normal successful runs with no colliding paths keep existing stdout, artifacts, and exit codes. Primary output selection prefers the actual written `-o` file (with matplotlib's implicit `savefig.format` suffix and plotly's automatic `.html`), then actual `--csv`, then the first actual output, with no per-command special cases (`dssp -o out` anchors to `out.xpm.dit`); `xvg_rama` is the only exception anchored to the requested `-o` path (`<requested -o>.dit`, so plotly `-o rama` anchors to `rama.dit`), while listing all derived plots. Outputs and their `.dit` are protected as a pair: if either exists, both use the timestamp rename rule and warn (safer than the old silent overwrite/failure), with shared bases for `dssp` (counter suffix) and colliding `xvg_rama` derived plots; `xvg_rama` warnings name the actual conflicting derived file when only a derived plot or its `.dit` exists, and no-collision legacy naming keeps dotted directories. Extensionless text output collisions now use `name_<ts>` in the same directory (fixing the old `_<ts>.<name>` directory loss), and gnuplot `-ns` script collisions use `_2`/`_3` counters. `inputs` covers command-line data inputs plus local style/template files actually loaded from the current directory (built-in resources excluded); `git_commit`/`git_dirty` are recorded only when DIT's own `DuIvyTools/DuIvyTools/Trace.py` is tracked by a git repository, otherwise `null` (a copy installed in a user project's `.venv` never records the user's commit). Commands that write at least one output before failing still write a `failure` manifest with the actual exit code and cleaned error text; hash read failures and manifest write failures only warn on stderr (without entering `errors`, flipping `status`, or altering products/exit codes). Web runs get the sidecar through the normal subprocess command layer, list `.dit` as a text artifact in `Files`, and serve it as `application/json`.

### Changed

- Exit codes: success is `0`; command-level runtime failures (missing files, out-of-range columns, unsupported engines, etc.) exit `1` with `Error -> ...` on `stderr`; usage/parameter errors exit `2`. Exit `2` may print `Error -> ...` (pre-dispatch rejection or `Parameters` validation) or argparse's `error: ...`; `dit web` and `dit skills` follow the same conventions (`dit skills install` command errors and missing web dependencies now print `Error -> ...` and exit `1`).
- `dit web` job failure reasons now prefer the logged `Error ->`/`CRITICAL ->` line when one exists.
- Argument parsing disables option abbreviation (`allow_abbrev=False`) in the main CLI and in the `dit web` and `dit skills` parsers.
- `dssp -o` preserves dots in the output file name; when outputs collide, all three files share one timestamped `<base>_<timestamp>` base name (appending a counter if a collision remains) instead of renaming only some files.
- `xpm_show` help now documents the `term` engine and the corrected `-m` modes (`pcolormesh`, `3d`, `contour`; `imshow` is the default when `-m` is omitted and is not a valid `-m` value), and `ndx_show` help documents multiple `.ndx` files.
- Version metadata has a single source (`DuIvyTools/DuIvyTools/version.py`): both Sphinx configs read it, package docstrings and `skills/README.md` target the current release, and the `[test]` extra lists `pytest`, `httpx`, and `setuptools`.
- Documentation, citations CSV, QR assets, and the agent skill references/evals are updated to match the CLI contract.
- Manuals, skills, and command docstrings document the intentional design semantics: `xvg_ave` includes column 0 and skips untitled numeric columns, NaN or single-point windows yield `nan`, `xvg_ave_bar` reports replica-level standard error, XVG `-c -1` selects the last column, and negative `-b/-e/-dt` values follow Python slice semantics (including reverse slicing with an informational warning; `-dt 0` is invalid). The `xvg_compare --csv` skill reference now describes its actual wide table, plotext limitations list CI/SD/SE bands, and `agr_show`/`dat_show` data docs include the `-smv` CSV columns.
- Internal refactors: file header/shape helpers exposed through a header API, canonical command index/family formatting in `cli_schema`, and unified visualizer dispatch.
- `python_requires` is now `>=3.11`, with `matplotlib>=3.10` and `plotext<6`.
- `argparse` (standard library) and `httpx` (test-only) are removed from runtime dependencies.

### Fixed

- Moving averages (`-smv`) now use a standard trailing window including the current frame: the first `ws-1` points are NaN and each following point averages `data[i-ws+1:i+1]`. This fixes the omitted last row and the previous one-frame extra lag; means use pandas rolling and standard deviations use chunked NumPy sliding windows, keeping large windows memory-bounded and avoiding pandas rolling-variance drift on near-constant windows.
- The built wheel no longer includes `__pycache__`, `.pyc` files, or the removed `console.html`.
- Stale files in `build/lib` are cleaned before building.
- The `.pytest_cash` typo in `.gitignore` is corrected, and general ignore entries are added.

## [0.7.0] - 2026-12-11

### Added

- Local web workbench `dit web` that runs every command in the browser: per-command forms with parameter help, local path browsing and drag-and-drop upload, plot style editing written to an editable `mplstyle` for each run, a gallery of every figure a run produced, and plotly as an interactive output mode.
- Amber support: `dat_show`, `dat_matrix`, and `agr_show` for cpptraj `.dat` and Grace `.agr` files, available from both the CLI and the web workbench.
- `-eg term` inline terminal image engine: Kitty graphics protocol (Kitty, WezTerm, Ghostty), iTerm2 OSC 1337 (iTerm2, Warp), and Sixel (Windows Terminal 1.22+, foot, mlterm, yaft, contour).
- Plotly engine can write a self-contained HTML file: `-o figure.html` embeds plotly.js, so the figure opens offline and can be shared as a single file.
- Bilingual (Chinese and English) web interface guides with screenshots.
- DIT-specific agent skill is now maintained in-repo under `skills/duivytools-skills`, versioned with the CLI.
- `dit skills install` installs the bundled DIT skill into the current project's `.agents/skills` directory; the skill is included in the wheel and can be installed offline.

### Changed

- Web interface dependencies (`fastapi`, `uvicorn`, `jinja2`, `httpx`, `python-multipart`) are part of the base install; the `[viz]` extra is removed, so `pip install DuIvyTools` covers both the CLI and `dit web`.
- Command and engine documentation updated for the web workbench, the Amber commands, the `term` engine, and interactive HTML output.
- Test suite extended with web, terminal-image, Amber, and parser cases, plus new xvg and xpm fixtures.

### Removed

- The bundled legacy v0.4.8 `DuIvyTools_old` package and the `dito` console entry point are no longer shipped. The modern `dit` CLI is the only installed entry point.

### Fixed

- Sixel images no longer show a black strip at the bottom.
- Amber legend tests now expect the path DIT normalises, so they pass on Windows.
- Blank lines in xvg files are ignored while parsing.
- The web colormap help stays in sync with the CLI.
- The web interface hides the legend with the right number of empty labels.

[0.8.0]: https://github.com/CharlesHahn/DuIvyTools/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/CharlesHahn/DuIvyTools/compare/v0.6.0...v0.7.0
