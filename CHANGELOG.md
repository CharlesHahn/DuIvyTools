# Changelog

All notable changes to DuIvyTools are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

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

[0.7.0]: https://github.com/CharlesHahn/DuIvyTools/compare/v0.6.0...v0.7.0
