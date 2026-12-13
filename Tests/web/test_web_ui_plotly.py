"""Front-end contract tests for the plotly engine switch.

The workbench publishes the engine list, the per-engine format catalogue and
the xpm mode catalogue as the ``#formPolicy`` JSON block; ``static/app.js``
switches the result area between the static image view and the sandboxed
interactive iframe. These tests read the rendered pages and the browser assets
as text: they pin the server rendered markers and the script hooks without
turning a browser on. No DIT process is started.

Written for DuIvyTools unit testing.
"""

import importlib
import json
import os
import re
import sys
import tempfile
import types

import pytest

SRC_PATH = os.path.realpath(
    os.path.join(
        os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools"
    )
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

# ``Tests/web`` must not shadow the DIT ``web`` package, so the real package is
# registered under a private alias whose ``__path__`` points at the sources.
PACKAGE = "dit_web_plotly_ui"
_package = types.ModuleType(PACKAGE)
_package.__path__ = [os.path.join(SRC_PATH, "web")]
sys.modules.setdefault(PACKAGE, _package)

from fastapi.testclient import TestClient  # noqa: E402  (after the path setup)

app_module = importlib.import_module(f"{PACKAGE}.app")

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", ".."))
STATIC_DIR = os.path.join(ROOT, "DuIvyTools", "DuIvyTools", "web", "static")
WORKBENCH = os.path.join(
    ROOT, "DuIvyTools", "DuIvyTools", "web", "templates", "workbench.html"
)
SCRIPT = os.path.join(STATIC_DIR, "app.js")
STYLES = os.path.join(STATIC_DIR, "app.css")


def _read(path):
    """Read one asset as UTF-8 text."""
    with open(path, "r", encoding="utf-8") as stream:
        return stream.read()


def _form_policy(html):
    """Parse the ``#formPolicy`` JSON block of one rendered page."""
    match = re.search(
        r'<script type="application/json" id="formPolicy">(.*?)</script>',
        html,
        re.S,
    )
    assert match, "the page carries no #formPolicy JSON block"
    return json.loads(match.group(1))


def _tag(html, element_id):
    """The opening tag that carries one id, attributes and newlines included."""
    match = re.search(
        r"<[a-z]+[^>]*\bid=\"%s\"[^>]*>" % re.escape(element_id), html
    )
    assert match, "the page carries no element with id=%s" % element_id
    return match.group(0)


def _select_options(html, element_id):
    """The option values of one rendered select, in document order."""
    block = html.split('id="%s"' % element_id, 1)[1].split("</select>", 1)[0]
    return re.findall(r'<option value="([^"]*)"', block)


def _function_body(script, name):
    """The braces delimited body of one named function."""
    opening = script.index("function " + name + "(")
    opening = script.index("{", opening)
    depth = 0
    for index in range(opening, len(script)):
        if script[index] == "{":
            depth += 1
        elif script[index] == "}":
            depth -= 1
            if depth == 0:
                return script[opening + 1:index]
    raise AssertionError("unbalanced function: %s" % name)


@pytest.fixture(scope="module")
def pages():
    """Render the three engine-relevant command pages once."""
    runs_dir = tempfile.mkdtemp(prefix="dit-web-plotly-runs-")
    application = app_module.create_app(runs_dir=runs_dir)
    rendered = {}
    with TestClient(application) as client:
        for command in ("xvg_show", "xvg_ave", "xpm_show"):
            response = client.get("/?command=" + command)
            assert response.status_code == 200, response.text
            rendered[command] = response.text
    yield rendered


# --------------------------------------------------------------------------- #
# Result toolbar: one switch for the two engines
# --------------------------------------------------------------------------- #


def test_xvg_show_renders_the_engine_switch_before_the_format(pages):
    html = pages["xvg_show"]
    field = _tag(html, "engineField")

    assert 'class="engine-field"' in field
    assert "hidden" not in field
    assert _select_options(html, "engineSelect") == ["matplotlib", "plotly"]
    select = html.split('id="engineSelect"', 1)[1].split("</select>", 1)[0]
    assert "Static (matplotlib)" in select
    assert "Interactive (plotly)" in select
    assert 'selected' in select.split('<option value="matplotlib"', 1)[1][:40]
    # The switch is the first result control, before the format selector.
    assert html.index('id="engineField"') < html.index('id="formatSelect"')


def test_the_result_area_mounts_the_sandboxed_interactive_frame(pages):
    html = pages["xvg_show"]
    frame = _tag(html, "chartFrame")

    assert 'class="chart-frame"' in frame
    assert 'sandbox="allow-scripts allow-downloads"' in frame
    assert "allow-same-origin" not in frame
    assert "hidden" in frame
    assert 'id="chartOpen"' in html


def test_the_page_publishes_the_engine_policy(pages):
    policy = _form_policy(pages["xvg_show"])

    assert policy["engines"] == ["matplotlib", "plotly"]
    assert policy["default_engine"] == "matplotlib"
    assert policy["engine_formats"]["matplotlib"] == list(
        app_module._probed_formats()
    )
    assert policy["engine_formats"]["plotly"] == ["html"]
    assert "mode_options" in policy


def test_a_plain_command_hides_the_engine_switch(pages):
    html = pages["xvg_ave"]

    assert "hidden" in _tag(html, "engineField")
    assert _select_options(html, "engineSelect") == ["matplotlib"]
    # A plain command has no chart card, so it has no interactive frame.
    assert 'id="chartFrame"' not in html


# --------------------------------------------------------------------------- #
# xpm_show: the mode default is spelled by the selected engine
# --------------------------------------------------------------------------- #


def test_xpm_show_never_sends_imshow_as_a_mode_value(pages):
    html = pages["xpm_show"]
    mode_field = html.split('data-param="mode"', 1)[1].split(
        'data-error-for="mode"', 1
    )[0]

    assert 'value=""' in mode_field
    assert 'value="imshow"' not in mode_field
    assert '<option value="imshow"' not in html
    policy = _form_policy(html)
    # The transport publishes the catalogue flat (engine -> modes); accept the
    # nested spelling too so this contract does not depend on that layout.
    options = policy["mode_options"]
    if "xpm_show" in options:
        options = options["xpm_show"]
    assert options["matplotlib"] == ["", "pcolormesh", "3d", "contour"]
    assert options["plotly"] == ["", "pcolormesh", "3d", "contour"]


def test_the_script_spells_both_default_mode_labels():
    script = _read(SCRIPT)
    label = _function_body(script, "modeDefaultLabel")

    assert "imshow (default)" in label
    assert "pcolormesh (default)" in label
    assert "'plotly'" in label
    # The rebuild reads the catalogue of the selected engine.
    assert "modeOptionsFor(engine)" in _function_body(script, "syncModeOptions")
    assert "buildModeSelect" in _function_body(script, "syncModeOptions")
    # Both the flat and the command-nested catalogue are accepted.
    assert "raw[command()]" in _function_body(script, "modeOptionsByEngine")


def test_plotly_empty_mode_keeps_the_interpolation_fold_available():
    script = _read(SCRIPT)
    sync = _function_body(script, "syncModeFields")

    # Plotly's empty mode is pcolormesh, so it must satisfy that dependency.
    assert "command() === 'xpm_show'" in sync
    assert "currentEngine() === 'plotly'" in sync
    assert "current === ''" in sync
    assert "current = 'pcolormesh'" in sync
    assert "allowed.indexOf(current)" in sync


def test_dat_matrix_empty_mode_on_plotly_also_means_pcolormesh():
    """``dat_matrix`` shares xpm_show's plotly default mode.

    A blank mode is matplotlib's imshow but plotly's pcolormesh, so the
    interpolation fold of ``dat_matrix`` must stay available there too; a check
    that only names ``xpm_show`` would wrongly disable it.
    """
    script = _read(SCRIPT)
    sync = _function_body(script, "syncModeFields")
    flat = " ".join(sync.split())

    assert "command() === 'dat_matrix'" in flat
    assert "(command() === 'xpm_show' || command() === 'dat_matrix')" in flat
    assert "currentEngine() === 'plotly'" in flat
    assert "current === ''" in flat
    assert "current = 'pcolormesh'" in flat


# --------------------------------------------------------------------------- #
# Script contract: payload, formats, frame and gallery
# --------------------------------------------------------------------------- #


def test_the_render_payload_carries_the_engine():
    script = _read(SCRIPT)

    for marker in ("currentEngine", "engine_formats", "chartFrame",
                   "interactives", "engine:"):
        assert marker in script, marker
    payload = _function_body(script, "payload")
    assert "engine: currentEngine()" in payload
    assert "format: formatValue()" in payload


def test_the_format_value_follows_the_engine():
    script = _read(SCRIPT)
    allowed = _function_body(script, "allowedFormats")
    value = _function_body(script, "formatValue")

    assert "engine_formats" in allowed
    assert "currentEngine()" in allowed
    assert "'plotly'" in value
    assert "'html'" in value


def test_switching_the_engine_refreshes_every_dependent_control():
    script = _read(SCRIPT)
    change = _function_body(script, "onEngineChange")

    for call in ("syncFormatOptions()", "saveFormat()",
                 "saveFormState()", "markSettingsChanged()"):
        assert call in change, call
    assert "syncModeOptions()" in _function_body(script, "applyEngineSelection")
    assert "syncStyleEngine()" in _function_body(script, "applyEngineSelection")


def test_the_interactive_view_uses_the_chart_route_and_clears_itself():
    script = _read(SCRIPT)

    assert "kind === 'html'" in _function_body(script, "isHtmlArtifact")
    frame = _function_body(script, "showChartFrame")
    assert "chartUrl(jobId, artifact.rel_path)" in frame
    hidden = _function_body(script, "hideChartFrame")
    assert "removeAttribute('src')" in hidden
    clear = _function_body(script, "clearResultDisplay")
    assert "hideChartFrame()" in clear
    assert "hideChartOpen()" in clear
    opened = _function_body(script, "setChartOpen")
    assert "chartUrl(jobId, artifact.rel_path)" in opened


def test_the_interactive_frame_is_shown_before_its_source_loads():
    script = _read(SCRIPT)
    frame = _function_body(script, "showChartFrame")

    # A hidden iframe finishes its first load invisibly and never paints when
    # it is only unhidden afterwards: show it, then load, then force a reflow.
    assert "frame.hidden = false" in frame
    assert "frame.src" in frame
    assert frame.index("frame.hidden = false") < frame.index("frame.src")
    assert "offsetWidth" in frame


def test_a_multi_html_run_builds_the_labelled_gallery():
    script = _read(SCRIPT)
    gallery = _function_body(script, "showChartHtmlArtifacts")
    label = _function_body(script, "htmlThumbLabel")

    assert "chart-html-thumb" in gallery
    assert "selectChartInteractive" in gallery
    assert "clearChartGallery" in gallery
    # xvg_rama_General.html -> General: drop the suffix, then the command.
    assert "replace(/\\.html$/i" in label
    assert "prefix + '_'" in label
    assert "setChartDownload" in _function_body(script, "selectChartInteractive")


def test_the_settled_run_accepts_html_or_image_artifacts():
    script = _read(SCRIPT)
    present = _function_body(script, "presentResult")

    assert "hasChartArtifacts(list)" in present
    assert "htmlArtifacts" in _function_body(script, "hasChartArtifacts")
    assert "interactives" in _function_body(script, "showChartArtifacts")


# --------------------------------------------------------------------------- #
# Style tab and sessionStorage
# --------------------------------------------------------------------------- #


def test_the_style_tab_is_locked_only_for_plotly(pages):
    html = pages["xvg_show"]
    script = _read(SCRIPT)

    assert 'id="styleEngineNote"' in html
    assert "Plotly uses its bundled template (DIT.json); matplotlib style " \
        "fields do not apply." in html
    sync = _function_body(script, "syncStyleEngine")
    assert "currentEngine() === 'plotly'" in sync
    assert "styleEngineNote" in sync
    assert "setStylePanelDisabled" in sync
    disabled = _function_body(script, "setStylePanelDisabled")
    assert "'input, select, button'" in disabled
    assert "control.disabled" in disabled


def test_the_form_snapshot_keeps_the_engine():
    script = _read(SCRIPT)
    collect = _function_body(script, "collectFormState")
    restore = _function_body(script, "restoreFormState")

    assert "engine: currentEngine()" in collect
    assert "applyEngineSelection" in restore
    assert "default_engine" in restore


# --------------------------------------------------------------------------- #
# Styles for the new blocks
# --------------------------------------------------------------------------- #


def test_the_stylesheet_has_rules_for_the_engine_blocks():
    css = _read(STYLES)

    for selector in (
        ".engine-field",
        ".chart-frame",
        ".chart-html-thumb",
        ".style-engine-note",
    ):
        assert selector in css, selector


def test_the_interactive_frame_fills_the_padded_chart_card():
    css = _read(STYLES)
    match = re.search(r"\.chart-frame\s*\{([^}]*)\}", css)

    assert match, "the stylesheet carries no .chart-frame rule"
    rule = match.group(1)
    assert "position: absolute" in rule
    assert "inset: 12px" in rule
    assert "calc(100% - 24px)" in rule
    assert "height: calc(100% - 24px)" in rule
