"""Per-command front-end contract tests for the workbench assets.

The page publishes the label / legend / mode policy of the selected command as
one ``#formPolicy`` JSON block, and ``static/app.js`` reads it instead of keeping
a hard-coded command list. These tests read the rendered page and the three
browser assets as text: they pin the policy the server publishes and the markers
the script needs, without turning a browser on. No DIT process is started.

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
PACKAGE = "dit_web_percmd"
_package = types.ModuleType(PACKAGE)
_package.__path__ = [os.path.join(SRC_PATH, "web")]
sys.modules.setdefault(PACKAGE, _package)

from fastapi.testclient import TestClient  # noqa: E402  (after the path setup)

app_module = importlib.import_module(f"{PACKAGE}.app")

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEMPLATE_DIR = os.path.join(ROOT, "DuIvyTools", "DuIvyTools", "web", "templates")
STATIC_DIR = os.path.join(ROOT, "DuIvyTools", "DuIvyTools", "web", "static")
WORKBENCH = os.path.join(TEMPLATE_DIR, "workbench.html")
SCRIPT = os.path.join(STATIC_DIR, "app.js")
STYLES = os.path.join(STATIC_DIR, "app.css")

#: One page per command the per-command policy has to prove.
COMMANDS = (
    "xvg_ave_bar",
    "xvg_show_stack",
    "xvg_rama",
    "xvg_energy_compute",
    "xvg_compare",
    "xvg_box_compare",
    "xvg_show_distribution",
    "xpm_show",
    "xpm_diff",
    "find_center",
    "dssp",
    "ndx_split",
)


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


def _format_options(html):
    """The option values of the rendered ``#formatSelect`` control."""
    if 'id="formatSelect"' not in html:
        return []
    select = html.split('id="formatSelect"', 1)[1].split("</select>", 1)[0]
    return re.findall(r'<option value="([^"]*)"', select)


def _function_body(script, name):
    """The body of one JS function, found by brace matching."""
    start = script.index("function %s(" % name)
    opening = script.index("{", start)
    depth = 0
    for index in range(opening, len(script)):
        if script[index] == "{":
            depth += 1
        elif script[index] == "}":
            depth -= 1
            if depth == 0:
                return script[opening + 1 : index]
    raise AssertionError("unbalanced function: %s" % name)


@pytest.fixture(scope="module")
def pages():
    """Render every command page once; the app owns a throwaway runs root."""
    runs_dir = tempfile.mkdtemp(prefix="dit-web-percmd-runs-")
    application = app_module.create_app(runs_dir=runs_dir)
    rendered = {}
    with TestClient(application) as client:
        for command in COMMANDS:
            response = client.get("/?command=" + command)
            assert response.status_code == 200, response.text
            rendered[command] = response.text
    yield rendered


# --------------------------------------------------------------------------- #
# The injected policy
# --------------------------------------------------------------------------- #


def test_the_page_publishes_the_per_command_policy_as_json(pages):
    """One JSON block carries the contract the script may not duplicate."""
    policy = _form_policy(pages["xvg_compare"])

    for key in (
        "command",
        "legend_scope",
        "legend_suffix",
        "label_mode",
        "auto_title",
        "auto_xlabel",
        "auto_ylabel",
        "input_roles",
        "formats",
        "param_modes",
        "mode_dependencies",
        "columns_shared",
        "multi_input",
    ):
        assert key in policy, key
    assert policy["command"] == "xvg_compare"
    assert policy["legend_scope"] == "per_column"
    assert policy["legend_suffix"] is True
    assert policy["formats"] == list(app_module._probed_formats())


def test_the_policy_block_sits_beside_the_command_guides():
    template = _read(WORKBENCH)

    assert 'id="formPolicy"' in template
    assert 'id="commandGuides"' in template
    assert template.index('id="formPolicy"') < template.index('id="commandGuides"')
    block = template.split('id="formPolicy"', 1)[1].split("</script>", 1)[0]
    for key in ("legend_scope", "param_modes", "input_roles", "formats"):
        assert '"%s"' % key in block, key
    # The command level dependency table is sliced for the current command.
    assert "mode_dependencies[spec.name]" in block


# --------------------------------------------------------------------------- #
# xvg_rama: png only
# --------------------------------------------------------------------------- #


def test_xvg_rama_publishes_png_as_its_only_format(pages):
    policy = _form_policy(pages["xvg_rama"])

    assert policy["formats"] == ["png"]
    assert policy["legend_scope"] == "none"
    assert policy["label_mode"] == "none"


def test_xvg_rama_offers_no_svg_or_pdf_option(pages):
    html = pages["xvg_rama"]

    assert _format_options(html) == ["png"]
    assert 'value="svg"' not in html
    assert 'value="pdf"' not in html
    # A single format hides the whole control instead of showing a one item menu.
    assert 'class="format-field" for="formatSelect" hidden' in html


# --------------------------------------------------------------------------- #
# Fixed count commands: the row is the role
# --------------------------------------------------------------------------- #


def test_xvg_energy_compute_labels_its_three_fixed_rows(pages):
    policy = _form_policy(pages["xvg_energy_compute"])
    html = pages["xvg_energy_compute"]

    assert policy["input_roles"] == ["prolig", "pro", "lig"]
    for role in ("prolig", "pro", "lig"):
        assert 'data-role="%s"' % role in html
        assert 'placeholder="%s.xvg"' % role in html
    assert "Row order matters" in html
    assert "This command takes exactly 3 files." in html


def test_a_fixed_role_command_hides_the_add_file_tile(pages):
    html = pages["xvg_energy_compute"]

    assert re.search(r'id="addFile"[^>]*hidden', html)
    # The tile stays in the markup for a script-less page, but it is hidden.
    assert "Add file" in html


# --------------------------------------------------------------------------- #
# Mode dependencies and legends
# --------------------------------------------------------------------------- #


def test_xvg_compare_publishes_its_show_mv_dependencies(pages):
    policy = _form_policy(pages["xvg_compare"])

    assert policy["param_modes"] == {}
    dependencies = policy["mode_dependencies"]
    assert dependencies["windowsize"] == ["origin", "CI", "SD", "SE"]
    assert dependencies["confidence"] == ["CI"]
    assert dependencies["alpha"] == ["CI", "SD", "SE"]


def test_xvg_show_distribution_uses_its_default_mode_for_the_bin_field(pages):
    policy = _form_policy(pages["xvg_show_distribution"])

    assert policy["param_modes"]["additional_list"] == [""]
    assert policy["mode_dependencies"]["additional_list"] == [""]
    assert policy["label_mode"] == "none"


def test_xpm_show_publishes_the_interpolation_fold_modes(pages):
    policy = _form_policy(pages["xpm_show"])

    assert policy["param_modes"]["interpolation_fold"] == [
        "pcolormesh",
        "3d",
        "contour",
    ]
    assert policy["mode_dependencies"]["interpolation_fold"] == [
        "pcolormesh",
        "3d",
        "contour",
    ]


def test_xvg_ave_bar_reads_one_group_per_row_with_the_file_suffix(pages):
    policy = _form_policy(pages["xvg_ave_bar"])

    assert policy["legend_scope"] == "per_group"
    assert policy["legend_suffix"] is True
    assert policy["columns_shared"] is True
    assert policy["multi_input"] is True


def test_the_shared_column_panel_uses_the_unified_model():
    """The shared ``-c`` panel must render ``shared_columns``, not one file."""
    script = _read(SCRIPT)
    entries = _function_body(script, "sharedColumnEntries")
    render = _function_body(script, "renderSharedColumns")
    check = _function_body(script, "sharedColumnCheck")

    assert "data.shared_columns" in entries
    assert "SHARED_COLUMNS_NOTE" in render
    assert "One list for every file of every group" in script
    assert "present_in" in render
    assert "column-mixed" in check
    assert "files)" in check


def test_a_mixed_shared_column_is_disabled_and_explained():
    script = _read(SCRIPT)
    styles = _read(STYLES)
    check = _function_body(script, "sharedColumnCheck")

    assert "input.disabled = !compatible" in check
    assert ".column-mixed" in styles
    assert ".columns-warning" in styles
    hint = _function_body(script, "showMixedColumnHint")
    assert "hint.hidden = false" in hint


def test_ave_bar_additional_list_comes_from_the_shared_column_labels():
    """``-al`` names the selected columns, and stays empty when one is mixed."""
    script = _read(SCRIPT)
    linkage = _function_body(script, "columnLinkage")
    branch = linkage.split("command === 'xvg_ave_bar'", 1)[1]

    assert "additionalList" in branch
    assert "first.mixed" in branch
    assert "first.labels.slice()" in branch
    assert "return out" in branch
    assert "data-column-label" in _function_body(script, "columnCheck")
    # A column edit never derives a y label for this command.
    sync = _function_body(script, "syncColumnDependentFields")
    assert "command() === 'xvg_ave_bar'" in sync


def test_xvg_show_stack_is_one_file_with_layer_scoped_legends(pages):
    policy = _form_policy(pages["xvg_show_stack"])

    assert policy["legend_scope"] == "per_layer"
    assert policy["label_mode"] == "none"
    assert policy["multi_input"] is False


# --------------------------------------------------------------------------- #
# Per-command hints: CLI default titles and the dssp residue count
# --------------------------------------------------------------------------- #


def test_the_comparison_commands_hint_the_cli_default_title(pages):
    """A blank ``-t`` gets the CLI caption, so the placeholder repeats it."""
    for command, caption in (
        ("xvg_compare", "XVG Comparison"),
        ("xvg_box_compare", "XVG box comparison"),
        ("xvg_ave_bar", "XVG ave bar comparison"),
    ):
        match = re.search(r'<input[^>]*id="f_title"[^>]*>', pages[command])
        assert match, command
        assert 'placeholder="%s"' % caption in match.group(0), command


def test_dssp_mounts_the_residue_count_hint_fed_by_inspect(pages):
    """Only the dssp page has the hint; inspect supplies the residue count."""
    assert 'id="datShapeHint"' in pages["dssp"]
    assert 'id="datShapeHint"' not in pages["xvg_compare"]

    script = _read(SCRIPT)
    hint = _function_body(script, "showDatShape")
    assert "dat_shape" in hint
    assert "residues" in hint
    assert "residues + 1" in hint
    assert "showDatShape(data)" in _function_body(script, "inspect")


def test_a_free_columns_command_keeps_the_server_error_in_its_field(pages):
    """The dssp field owns the count error; the hidden panel must not swallow it."""
    free = re.search(r'id="columnsError"[^>]*>', pages["dssp"]).group(0)
    assert "data-error-for" not in free
    panel = re.search(r'id="columnsError"[^>]*>', pages["xvg_compare"]).group(0)
    assert 'data-error-for="columns"' in panel


# --------------------------------------------------------------------------- #
# The script consumes the policy
# --------------------------------------------------------------------------- #


def test_the_script_reads_the_injected_policy():
    script = _read(SCRIPT)
    policy = _function_body(script, "readFormPolicy")
    assert "formPolicy" in policy
    assert "JSON.parse" in policy

    for marker in (
        "legend_scope",
        "per_group",
        "per_layer",
        "ndx_groups",
        "is-mode-disabled",
        "Not used in this mode",
        "param_modes",
        "mode_dependencies",
        "input_roles",
    ):
        assert marker in script, marker


def test_the_legend_rule_follows_the_scope_not_the_command_name():
    script = _read(SCRIPT)
    rule = _function_body(script, "legendRule")

    for scope in ("per_column", "per_file", "per_group", "per_layer"):
        assert scope in rule, scope
    assert "legend_scope" in rule
    assert "legend_suffix" in rule
    linkage = _function_body(script, "columnLinkage")
    assert "legendRule(" in linkage
    # xvg_combine is the one deliberate exception: its first ticked column is
    # the output x axis, so the legend list drops it.
    assert "command === 'xvg_combine'" in linkage
    assert "flat.slice(1)" in linkage


def test_the_inspected_legends_are_not_rebuilt_during_apply_defaults():
    script = _read(SCRIPT)
    inspect = _function_body(script, "inspect")

    assert "applyDefaults(" in inspect
    # The linkage pass is guarded by an explicit column edit: a fresh page keeps
    # exactly the legends / title / labels inspect just derived.
    tail = inspect.split("applyDefaults(", 1)[1]
    before_call = tail.split("syncColumnDependentFields(", 1)[0]
    assert "columnsUserEdited" in before_call
    assert "applyDefaults(" not in before_call


def test_the_mode_sync_disables_and_clears_the_invalid_payloads():
    script = _read(SCRIPT)
    sync = _function_body(script, "syncModeFields")
    payload = _function_body(script, "valuesPayload")

    assert "modeDependencies(" in sync
    assert "setModeAvailability(" in sync
    assert "input.disabled" in payload
    assert "function updateDrawAvailability" in script
    assert "function drawBlocked" in script


def test_the_ndx_groups_drive_a_datalist_and_the_split_check():
    script = _read(SCRIPT)

    for marker in (
        "ndxGroupList",
        "ndxSplitGroups",
        "ndxSplitHint",
        "ndxSplitError",
        "createElement('datalist')",
        "fillNdxDatalist",
    ):
        assert marker in script, marker
    split = _function_body(script, "syncNdxSplit")
    assert "group.count" in split
    assert "%" in split
    validate = _function_body(script, "validate")
    assert "ndxSplitError()" in validate


def test_the_scatter_groups_use_their_own_file_default():
    script = _read(SCRIPT)
    render = _function_body(script, "renderXyColumns")

    assert "defaultColumnToken(data, fileIndex)" in render
    assert "|| fallback" not in render
    assert "columns.length === 2" in render
    assert "[0, 1]" in render


# --------------------------------------------------------------------------- #
# Inspect errors / warnings and the styles of the new states
# --------------------------------------------------------------------------- #


def test_inspect_errors_block_draw_and_warnings_do_not():
    script = _read(SCRIPT)
    template = _read(WORKBENCH)
    status = _function_body(script, "showInspectStatus")
    draw = _function_body(script, "drawNow")

    assert "state.inspectErrors" in status
    assert "showPathWarnings" in status
    assert "updateDrawAvailability()" in status
    assert "drawBlocked()" in draw
    assert 'id="pathWarnings"' in template


def test_the_page_has_the_file_error_and_warning_mount_points(pages):
    html = pages["xpm_diff"]

    assert 'id="pathError"' in html
    assert 'id="pathWarnings"' in html
    assert 'role="status"' in html.split('id="pathWarnings"', 1)[1][:60]


def test_the_stylesheet_carries_the_new_states():
    styles = _read(STYLES)

    for selector in (
        ".path-role",
        ".path-warnings",
        ".field-hint",
        ".field.is-mode-disabled",
    ):
        assert selector in styles, selector


# --------------------------------------------------------------------------- #
# File derived legend fields follow the inspected file list
# --------------------------------------------------------------------------- #


def test_a_changed_file_list_resets_the_legends_before_the_new_defaults():
    script = _read(SCRIPT)

    assert "filesChanged" in script
    assert "function resetFileDerivedFields(" in script
    reset = _function_body(script, "resetFileDerivedFields")
    for name in ("legends", "additional_list"):
        assert "'%s'" % name in reset, name
    # Title and axis labels are wording the user owns: only the two file
    # derived lists may be reset when the inspected files change.
    for name in ("title", "xlabel", "ylabel", "zlabel"):
        assert "'%s'" % name not in reset, name

    inspect = _function_body(script, "inspect")
    assert "var filesChanged = signature !== state.inspectedSignature;" in inspect
    call = "if (filesChanged) { resetFileDerivedFields(); }"
    assert call in inspect
    assert inspect.index(call) < inspect.index("applyDefaults(")
    assert "applyDefaults(" not in inspect.split(call, 1)[0]


def test_a_cleared_path_list_resets_the_legends_too():
    script = _read(SCRIPT)

    inspect = _function_body(script, "inspect")
    early = inspect.split("if (!files.length)", 1)[1].split("return", 1)[0]
    assert "resetFileDerivedFields();" in early


def test_an_empty_default_list_clears_the_rows_without_adding_any():
    script = _read(SCRIPT)

    defaults = _function_body(script, "setMultiDefault")
    empty = defaults.split("if (!items.length)", 1)[1]
    assert "while (rows.length > 1)" in empty.split("return", 1)[0]
    assert "input.value = ''" in empty
    assert "host.appendChild(cloneMultiRow(sample))" in empty.split("return", 1)[0]
    # The non-empty path still trims/extends the rows to the inspected count.
    assert "while (rows.length < items.length)" in defaults
    assert "host.removeChild(rows[i])" in defaults


def test_resetting_the_file_derived_fields_leaves_one_empty_row():
    script = _read(SCRIPT)

    reset = _function_body(script, "resetFileDerivedFields")
    # A file without legend defaults shows one empty row, not the row count of
    # the previous file: the reset shrinks the list and clears that last row.
    assert "while (rows.length > 1)" in reset
    assert "host.removeChild(rows[rows.length - 1])" in reset
    assert "input.value = ''" in reset


# --------------------------------------------------------------------------- #
# The multi figure gallery keeps its natural height
# --------------------------------------------------------------------------- #


def test_the_chart_gallery_does_not_shrink_below_its_thumbnails():
    """A fixed-height flex column squashes a scroller, so the strip must not flex."""
    match = re.search(r"\.chart-gallery\s*\{([^}]*)\}", _read(STYLES))
    assert match, "the stylesheet carries no .chart-gallery rule"
    # The comment inside the block explains the property; only declarations count.
    block = re.sub(r"/\*.*?\*/", "", match.group(1), flags=re.S)

    assert re.search(r"flex:\s*none\s*;", block), block
    # It is still the horizontal scroller of the strip, now sized by its content.
    assert "overflow-x: auto" in block
