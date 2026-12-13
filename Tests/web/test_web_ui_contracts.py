"""Contract tests for the browser assets of the workbench.

These tests read the template and the two static assets as text and pin down the
markers the browser side needs: the containers a later script looks up by id,
the sessionStorage keys of the form snapshot, the cancellation and download
hooks and the live-region vocabulary of the result area. They deliberately do
not import ``app.py`` or start the server, so a concurrent transport change
cannot hide a missing front-end hook behind a skipped fixture.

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
# Result area: containers looked up by the script
# --------------------------------------------------------------------------- #


def test_the_result_area_has_the_download_and_files_hooks():
    html = _read(WORKBENCH)

    assert 'id="chartDownload"' in html
    assert 'id="filesPane"' in html
    assert 'id="filesList"' in html
    assert ">Files<" in html


def test_the_draw_row_has_a_cancel_button_next_to_draw():
    html = _read(WORKBENCH)
    topbar = html.split('class="params-topbar"', 1)[1].split("</div>", 1)[0]

    assert 'id="cancelBtn"' in topbar
    assert 'id="renderBtn"' in topbar


def test_the_output_format_selector_is_built_from_the_probed_list():
    """The options cannot be a copy of the list: matplotlib is probed at run time."""
    html = _read(WORKBENCH)
    selector = html.split('id="formatSelect"', 1)[1].split("</select>", 1)[0]

    assert "{% for name in formats %}" in selector
    assert 'value="{{ name }}"' in selector
    assert "{% if name == 'png' %} selected{% endif %}" in selector


def test_a_document_result_has_a_card_instead_of_an_image():
    html = _read(WORKBENCH)

    assert 'id="chartDocument"' in html
    assert 'id="documentDownload"' in html
    assert 'id="documentTitle"' in html


def test_each_path_row_offers_a_picker_button():
    """The text field keeps its caret, so the picker gets a target of its own."""
    html = _read(WORKBENCH)
    script = _read(SCRIPT)

    assert 'class="path-browse"' in html
    assert 'aria-label="Choose a file"' in html
    assert "path-browse" in _read(STYLES)
    click = _function_body(script, "handleClick")
    assert ".path-browse" in click
    assert "browse(" in click


def test_the_interactive_frame_gets_a_height_grip():
    """Only a plotly frame is resizable; an image keeps the fixed card.

    The grip sits outside .chart-card because that card clips its overflow, and
    the workspace column is a flex container that collapses a shrinkable item to
    zero height, so ``flex: none`` is part of the contract rather than styling.
    """
    html = _read(WORKBENCH)
    styles = _read(STYLES)

    assert 'id="chartResizer"' in html
    assert 'aria-orientation="horizontal"' in html
    rule = styles.split(".chart-resizer {", 1)[1].split("}", 1)[0]
    assert "flex: none" in rule
    assert "height: 14px" in rule
    assert "ns-resize" in rule


def test_the_height_grip_follows_the_frame():
    """The grip appears with an interactive figure and clears the card height."""
    script = _read(SCRIPT)

    sync = _function_body(script, "syncChartResizer")
    assert "frame.hidden" in sync
    assert "card.style.height = ''" in sync
    assert "CHART_HEIGHT_KEY" in script
    drag = _function_body(script, "initChartResizer")
    assert "pointerdown" in drag
    assert "dblclick" in drag
    assert "ArrowUp" in drag


def test_the_failure_block_can_show_a_full_log_link():
    html = _read(WORKBENCH)
    script = _read(SCRIPT)

    assert 'id="chartError"' in html
    assert "Download full log" in script
    assert "/api/job/" in script
    assert "'/log'" in script


def test_the_validation_summary_and_stale_badge_have_mount_points():
    html = _read(WORKBENCH)
    script = _read(SCRIPT)

    assert 'id="drawErrorSummary"' in html
    assert 'id="settingsBadge"' in html
    assert "Settings changed — Draw again" in html
    assert "field needs attention" in script
    assert "function showDrawSummary" in script


# --------------------------------------------------------------------------- #
# Running feedback and accessibility
# --------------------------------------------------------------------------- #


def test_the_overlay_carries_elapsed_time_and_a_log_tail():
    html = _read(WORKBENCH)
    script = _read(SCRIPT)

    assert 'id="chartElapsed"' in html
    assert 'id="chartLogTail"' in html
    assert "OVERLAY_TAIL = 3" in script
    assert "function updateOverlayFeedback" in script


def test_the_result_area_is_a_polite_live_region():
    html = _read(WORKBENCH)

    assert 'aria-live="polite"' in html
    assert 'role="status"' in html
    assert 'aria-live="polite"' in html.split('id="chartError"', 1)[1][:40]


def test_the_chinese_document_spans_declare_their_language():
    html = _read(WORKBENCH)

    assert 'class="doc-zh" lang="zh-CN"' in html
    assert not re.search(r'<span class="doc-zh"(?![^>]*\blang=)', html)


# --------------------------------------------------------------------------- #
# Script behaviour: polling, cancellation, format, sessionStorage
# --------------------------------------------------------------------------- #


def test_polling_stops_on_a_terminal_http_status():
    script = _read(SCRIPT)

    assert "if (!response.ok)" in script
    assert "This run is no longer available — press Draw again" in script
    assert "state.pollErrors" in script
    assert "function stopPolling" in script


def test_cancelling_posts_to_the_cancel_route_and_keeps_the_logs():
    script = _read(SCRIPT)

    assert "/cancel" in script
    assert "function cancelJob" in script
    assert "function settleCancelled" in script
    assert "showChartNotice('Cancelled'" in script
    assert "state.lines" in _function_body(script, "settleCancelled")


def test_the_render_payload_carries_the_selected_format():
    script = _read(SCRIPT)

    assert "format: formatValue()" in script
    assert "state.renderFormat = body.format" in script
    assert "documentFormat(state.renderFormat)" in script
    assert "documentArtifact" in script


def test_the_session_form_is_restored_without_ever_drawing():
    html = _read(WORKBENCH)
    script = _read(SCRIPT)
    restore = _function_body(script, "restoreFormState")

    assert "sessionStorage" in script
    assert "FORM_STORAGE_PREFIX = 'dit.web.form.v1.'" in script
    assert "function collectFormState" in script
    assert "function saveFormState" in script
    assert "function clearFormState" in script
    assert "scheduleInspect" in restore
    assert "draw(" not in restore
    # mount points the stored snapshot addresses
    assert 'data-command="{{ spec.name }}"' in html
    assert 'id="pathRows"' in html
    assert 'class="field" data-param="{{ param.name }}"' in html
    assert 'id="clearStateBtn"' in html


def test_the_draw_click_flushes_a_pending_style_save_first():
    script = _read(SCRIPT)
    draw = _function_body(script, "draw")

    assert "function flushStyleSave" in script
    assert "flushStyleSave().then" in draw
    assert "drawNow()" in draw
    assert "state.drawPending" in draw


def test_the_artifact_list_prefers_images_and_uses_the_download_route():
    script = _read(SCRIPT)

    assert "function showArtifactFiles" in script
    assert "'/download/'" in script
    assert "function artifactSizeText" in script
    assert "function artifactRank" in script
    assert "isImageArtifact" in script


def test_the_browser_dialog_opens_on_the_server_remembered_directory():
    """The first open sends an empty path; the server answers with its memory."""
    script = _read(SCRIPT)
    open_picker = _function_body(script, "openFilepick")

    assert "loadDir(filepick.current || '')" in open_picker
    assert "data-start" not in open_picker


# --------------------------------------------------------------------------- #
# Styles for the new blocks
# --------------------------------------------------------------------------- #


def test_the_stylesheet_has_rules_for_the_new_result_blocks():
    css = _read(STYLES)

    for selector in (
        ".result-toolbar",
        ".files-pane",
        ".file-row",
        ".chart-document",
        ".chart-stale",
        ".chart-notice",
        ".overlay-log",
        ".draw-summary",
        ".draw-actions",
    ):
        assert selector in css, selector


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
