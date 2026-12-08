"""Phase 4 contract tests for the workbench browser assets.

The recent-run strip, the keyboard shortcuts, the labelling pass and the narrow
screen action bar all live in the template, ``static/app.js`` and
``static/app.css``. Like ``test_web_ui_contracts.py`` these tests read those
three files as text: they pin the markers the browser needs without importing
``app.py`` or starting the server, so a concurrent transport change cannot hide
a missing front-end hook behind a skipped fixture.

Written for DuIvyTools unit testing.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = ROOT / "DuIvyTools" / "DuIvyTools" / "web" / "templates"
STATIC_DIR = ROOT / "DuIvyTools" / "DuIvyTools" / "web" / "static"
WORKBENCH = TEMPLATE_DIR / "workbench.html"
SCRIPT = STATIC_DIR / "app.js"
STYLES = STATIC_DIR / "app.css"


def _read(path):
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Recent runs: GET /api/jobs, at most eight thumbnails, click to restore
# --------------------------------------------------------------------------- #


def test_the_recent_pane_is_a_hidden_strip_below_the_result_area():
    html = _read(WORKBENCH)

    assert re.search(
        r'<section class="recent-pane" id="recentPane" hidden', html
    )
    assert 'id="recentStrip"' in html
    assert ">Recent<" in html
    # The strip sits under the result area (echo/details), not above it.
    assert html.index('id="recentPane"') > html.index('id="echo"')


def test_the_script_reads_at_most_eight_runs_from_the_jobs_api():
    script = _read(SCRIPT)

    assert "/api/jobs" in script
    assert "RECENT_LIMIT = 8" in script
    render = _function_body(script, "renderRecent")
    assert "slice(0, RECENT_LIMIT)" in render
    assert "function refreshRecent" in script
    assert "function restoreRecent" in script
    assert "function applyRecentResult" in script


def test_a_recent_run_with_a_figure_uses_the_chart_route_as_its_thumbnail():
    script = _read(SCRIPT)

    thumbnail = _function_body(script, "recentThumbUrl")
    assert "'/chart/'" in thumbnail
    item = _function_body(script, "recentItem")
    assert "recentThumbUrl" in item
    assert "recentIcon" in item
    icon = _function_body(script, "recentIcon")
    assert "recent-icon" in icon
    assert "aria-hidden" in icon


def test_clicking_a_recent_run_restores_it_through_the_job_api():
    script = _read(SCRIPT)

    restore = _function_body(script, "restoreRecent")
    assert "/api/job/" in restore
    apply = _function_body(script, "applyRecentResult")
    assert "showChartArtifacts" in apply
    assert "showTextOutput" in apply
    assert "showArtifactFiles" in apply


def test_history_is_refreshed_once_on_boot_and_after_every_settle():
    script = _read(SCRIPT)

    boot = _function_body(script, "boot")
    assert "refreshRecent()" in boot
    assert "draw(" not in boot
    assert "refreshRecent()" in _function_body(script, "settle")
    assert "refreshRecent()" in _function_body(script, "settleCancelled")


# --------------------------------------------------------------------------- #
# xvg_combine: the first ticked column is the output x axis
# --------------------------------------------------------------------------- #


def test_combine_asks_for_one_legend_per_data_column():
    script = _read(SCRIPT)

    count = _function_body(script, "legendCount")
    assert "name === 'xvg_combine'" in count
    assert "Math.max(total - 1, 0)" in count


def test_combine_legends_drop_the_first_ticked_column_in_order():
    script = _read(SCRIPT)

    linkage = _function_body(script, "columnLinkage")
    assert "command === 'xvg_combine'" in linkage
    branch = linkage.split("command === 'xvg_combine'", 1)[1]
    assert "flat.slice(1)" in branch
    assert "return out" in branch.split("flat.slice(1)", 1)[1]


def test_the_inspected_legends_trim_the_default_rows_to_their_count():
    script = _read(SCRIPT)

    defaults = _function_body(script, "setMultiDefault")
    assert "while (rows.length < items.length)" in defaults
    assert "host.removeChild(rows[i])" in defaults
    assert "setMultiDefault(field, value)" in _function_body(
        script, "applyDefaults"
    )


# --------------------------------------------------------------------------- #
# Keyboard access
# --------------------------------------------------------------------------- #


def test_ctrl_enter_draws_from_the_parameter_column_without_double_start():
    html = _read(WORKBENCH)
    script = _read(SCRIPT)

    assert "Ctrl+Enter" in script
    assert 'aria-keyshortcuts="Control+Enter Meta+Enter"' in html
    shortcuts = _function_body(script, "initShortcuts")
    assert "event.ctrlKey || event.metaKey" in shortcuts
    assert "closest(event.target, '#params')" in shortcuts
    assert "state.busy || state.drawPending" in shortcuts
    assert "draw();" in shortcuts


def test_the_parameter_tabs_switch_with_arrow_keys():
    html = _read(WORKBENCH)
    script = _read(SCRIPT)

    assert 'aria-controls="commandPanel"' in html
    assert 'aria-controls="stylePanel"' in html
    assert 'aria-labelledby="tabCommand"' in html
    assert 'aria-labelledby="tabStyle"' in html
    tabs = _function_body(script, "initTabs")
    for key in ("ArrowLeft", "ArrowRight", "Home", "End"):
        assert key in tabs, key
    assert "aria-selected" in _function_body(script, "setTab")


def test_the_file_browser_traps_tab_and_returns_focus_on_escape():
    script = _read(SCRIPT)

    init = _function_body(script, "initFilepick")
    assert "trapFilepickFocus" in init
    assert "Escape" in init
    close = _function_body(script, "closeFilepick")
    assert "filepick.opener" in close
    assert "opener.focus()" in close
    trap = _function_body(script, "trapFilepickFocus")
    assert "event.preventDefault()" in trap
    assert "first.focus()" in trap
    assert "last.focus()" in trap


def test_a_tooltip_card_opens_on_click_and_focus_and_closes_on_escape():
    script = _read(SCRIPT)

    tips = _function_body(script, "initParamTips")
    assert "addEventListener('click'" in tips
    assert "addEventListener('focus'" in tips
    shortcuts = _function_body(script, "initShortcuts")
    assert "Escape" in shortcuts
    assert "hideParamTip()" in shortcuts
    assert "hideCommandTip()" in shortcuts


# --------------------------------------------------------------------------- #
# Accessibility
# --------------------------------------------------------------------------- #


def test_a_skip_link_jumps_to_the_parameter_column():
    html = _read(WORKBENCH)

    assert (
        '<a class="skip-link" href="#params">Skip to parameters</a>' in html
    )
    assert 'id="params" tabindex="-1"' in html


def test_every_parameter_control_is_labelled_by_its_visible_label():
    html = _read(WORKBENCH)

    assert 'id="label_{{ param.name }}"' in html
    assert html.count('aria-labelledby="label_{{ param.name }}"') >= 5
    # The file rows have a label of their own.
    assert 'aria-label="Input file path"' in html


def test_error_messages_are_alert_text_and_their_fields_are_invalid():
    html = _read(WORKBENCH)
    script = _read(SCRIPT)

    assert html.count('role="alert"') >= 3
    assert 'aria-invalid' in script
    assert "function markInvalid" in script
    assert "setInvalid(qsa('[aria-invalid=\"true\"]'), false)" in script


def test_the_style_panel_says_the_sheet_is_shared():
    html = _read(WORKBENCH)
    styles = _read(STYLES)

    note = "This style sheet is shared by every tab of this browser session."
    assert note in html
    assert ".style-shared-note" in styles
    panel = html.split('id="stylePanel"', 1)[1]
    assert "style-shared-note" in panel.split('{% include "_style.html" %}', 1)[0]


# --------------------------------------------------------------------------- #
# Narrow screens and result reveal
# --------------------------------------------------------------------------- #


def test_the_narrow_layout_gets_a_second_draw_button_and_a_fixed_bar():
    html = _read(WORKBENCH)
    styles = _read(STYLES)

    assert html.count('id="renderBtnBottom"') == 1
    assert html.count('id="renderBtn"') == 1
    assert 'data-label="Draw"' in html
    assert ".draw-bar" in styles
    assert "@media (max-width: 1100px)" in styles
    narrow = styles.split("@media (max-width: 1100px)", 1)[1]
    assert ".draw-bar" in narrow
    assert "position: fixed" in styles.split(".draw-bar {", 1)[1]


def test_a_finished_render_reveals_and_focuses_the_result_heading():
    html = _read(WORKBENCH)
    script = _read(SCRIPT)

    assert 'id="resultTitle"' in html
    assert 'tabindex="-1"' in html
    assert "function scrollSnapshot" in script
    assert "function revealResult" in script
    assert "renderStartScroll" in script
    assert "revealResult()" in _function_body(script, "settle")


def test_the_style_sheet_carries_the_new_browser_blocks():
    styles = _read(STYLES)

    for selector in (
        ".skip-link",
        ".skip-link:focus",
        ".result-title",
        ".recent-pane",
        ".recent-strip",
        ".recent-item",
        ".recent-thumb",
        ".recent-icon",
        ".draw-bar",
        '[aria-invalid="true"]',
    ):
        assert selector in styles, selector


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _function_body(script, name):
    """The body of one JS function, found by brace matching (indent agnostic)."""
    start = script.index("function %s(" % name)
    opening = script.index("{", start)
    depth = 0
    for index in range(opening, len(script)):
        if script[index] == "{":
            depth += 1
        elif script[index] == "}":
            depth -= 1
            if depth == 0:
                return script[opening + 1:index]
    raise AssertionError("unbalanced function: %s" % name)


# --------------------------------------------------------------------------- #
# Polish pass: the style field names and the run log of a successful run
# --------------------------------------------------------------------------- #

STYLE = TEMPLATE_DIR / "_style.html"

_STYLE_FIXTURE_GROUPS = [
    {
        "title": "Fixture",
        "params": [
            {
                "key": "figure.figsize", "kind": "pair", "width": "full",
                "choices": [], "default": "6.4, 4.8", "value": "6.4, 4.8",
                "colors": [],
            },
            {
                "key": "figure.dpi", "kind": "int", "width": "half",
                "choices": [], "default": "100", "value": "", "colors": [],
            },
            {
                "key": "savefig.pad_inches", "kind": "number", "width": "half",
                "choices": [], "default": "0.1", "value": "", "colors": [],
            },
            {
                "key": "savefig.bbox", "kind": "choice", "width": "full",
                "choices": ["standard", "tight"], "default": "standard",
                "value": "", "colors": [],
            },
            {
                "key": "mathtext.fontset", "kind": "choice", "width": "full",
                "choices": [
                    "dejavusans", "dejavuserif", "cm", "stix", "stixsans",
                ],
                "default": "", "value": "", "colors": [],
            },
            {
                "key": "image.cmap", "kind": "cmap", "width": "full",
                "choices": ["viridis", "magma"], "default": "viridis",
                "value": "", "colors": [],
            },
            {
                "key": "axes.prop_cycle", "kind": "colors", "width": "full",
                "choices": [], "default": "",
                "value": "cycler('color', ['1f77b4', 'ff7f0e'])",
                "colors": ["1f77b4", "ff7f0e"],
            },
            {
                "key": "font.family", "kind": "text", "width": "full",
                "choices": [], "default": "", "value": "", "colors": [],
            },
            {
                "key": "xtick.bottom", "kind": "bool", "width": "half",
                "choices": [], "default": "True", "value": "True", "colors": [],
            },
        ],
    }
]


def _render_style_sheet():
    """Render ``_style.html`` with one field of every widget kind."""
    import jinja2

    environment = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=True,
    )
    return environment.get_template("_style.html").render(
        style_presets=["default"],
        style_preset="default",
        style_groups=_STYLE_FIXTURE_GROUPS,
    )


def test_every_style_field_block_is_labelled_by_its_visible_field_label():
    html = _render_style_sheet()

    blocks = html.split('data-style-key="')[1:]
    assert len(blocks) == len(_STYLE_FIXTURE_GROUPS[0]["params"])
    for block in blocks:
        field = block.split('<div class="field style-field', 1)[0]
        assert 'aria-labelledby="style_label_' in field


def test_the_style_field_labels_carry_unique_style_label_ids():
    html = _render_style_sheet()

    assert "style_label_" in _read(STYLE)
    ids = re.findall(r'id="(style_label_[^"]+)"', html)
    assert len(ids) == len(_STYLE_FIXTURE_GROUPS[0]["params"])
    assert len(set(ids)) == len(ids)
    for value in ids:
        assert re.fullmatch(r"style_label_[A-Za-z0-9_]+", value)


def test_a_successful_run_lists_its_full_log_after_the_artifacts():
    script = _read(SCRIPT)

    assert "'Run log'" in _function_body(script, "runLogRow")
    assert "jobLogUrl" in _function_body(script, "runLogRow")
    assert "'/log'" in _function_body(script, "jobLogUrl")
    assert "runLogRow" in _function_body(script, "appendRunLogRow")
    assert "appendRunLogRow(jobId)" in _function_body(
        script, "presentTextResult"
    )
    assert "appendRunLogRow(jobId)" in _function_body(script, "presentResult")
    # A failed or cancelled run keeps its existing chart link, not a second row.
    assert "appendRunLogRow" not in _function_body(script, "settle")
    assert "appendRunLogRow" not in _function_body(script, "settleCancelled")
