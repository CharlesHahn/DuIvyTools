"""
Test cases for web/mplstyle.py, the style sheet layer of the DIT web interface.

The Plot style panel is driven by one declarative table, one parser/serialiser
pair for the mplstyle format and one validation rule per kind. The tests here
pin down the table (41 entries, six contiguous groups, a matplotlib default for
every key), the format (comments, spacing, round trip of a shipped preset), the
validation rules and the discovered preset names.

The module is loaded through the same private alias package the other web tests
use, so ``Tests/web`` never shadows the real ``web`` package and no FastAPI
import is needed to test a pure module.

Written for DuIvyTools unit testing.
"""

import importlib
import os
import re
import sys
import types

import pytest

# --------------------------------------------------------------------------- #
# Module loading: the real ``web`` package under a private alias
# --------------------------------------------------------------------------- #

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

PACKAGE = "dit_web_transport"
if PACKAGE not in sys.modules:
    _package = types.ModuleType(PACKAGE)
    _package.__path__ = [os.path.join(SRC_PATH, "web")]
    sys.modules[PACKAGE] = _package

mplstyle = importlib.import_module(f"{PACKAGE}.mplstyle")

ALLOWED_KINDS = frozenset(
    {"number", "int", "bool", "text", "choice", "colors", "cmap", "pair"}
)

#: The approved panel, key for key. The table is what the browser renders, so a
#: renamed or dropped entry must fail here instead of silently shrinking the UI.
EXPECTED_KEYS = (
    "figure.figsize",
    "figure.dpi",
    "savefig.dpi",
    "savefig.bbox",
    "savefig.pad_inches",
    "font.family",
    "font.size",
    "axes.labelsize",
    "xtick.labelsize",
    "ytick.labelsize",
    "legend.fontsize",
    "font.serif",
    "font.sans-serif",
    "mathtext.fontset",
    "text.latex.preamble",
    "axes.linewidth",
    "xtick.direction",
    "ytick.direction",
    "xtick.bottom",
    "xtick.top",
    "ytick.left",
    "ytick.right",
    "xtick.minor.visible",
    "ytick.minor.visible",
    "xtick.major.size",
    "xtick.major.width",
    "ytick.major.size",
    "ytick.major.width",
    "xtick.minor.size",
    "xtick.minor.width",
    "ytick.minor.size",
    "ytick.minor.width",
    "lines.linewidth",
    "lines.markersize",
    "grid.linewidth",
    "legend.loc",
    "legend.frameon",
    "legend.fancybox",
    "axes.prop_cycle",
    "image.cmap",
    "image.aspect",)

GROUP_TITLES = (
    "Figure & output",
    "Font & text",
    "Axes & ticks",
    "Lines & grid",
    "Legend",
    "Image & color",
)


# --------------------------------------------------------------------------- #
# The table
# --------------------------------------------------------------------------- #


def test_half_width_fields_are_authored_as_pairs():
    """Two halves share a row, so each run of halves must be an even pair."""
    for group in mplstyle.GROUPS:
        flags = [p.width == "half" for p in mplstyle.STYLE_PARAMS if p.group == group]
        runs, current = [], 0
        for is_half in flags:
            if is_half:
                current += 1
            elif current:
                runs.append(current)
                current = 0
        if current:
            runs.append(current)
        assert all(length % 2 == 0 for length in runs), (group, runs)


def test_a_field_is_paired_with_what_it_belongs_to():
    """The order is the layout: twins sit together, a lone field takes a row."""
    order = [param.key for param in mplstyle.STYLE_PARAMS]
    by_key = {param.key: param for param in mplstyle.STYLE_PARAMS}
    for left, right in (
        ("xtick.direction", "ytick.direction"),
        ("xtick.major.size", "xtick.major.width"),
        ("ytick.minor.size", "ytick.minor.width"),
        ("figure.dpi", "savefig.dpi"),
        ("lines.linewidth", "lines.markersize"),
    ):
        assert order.index(right) == order.index(left) + 1, (left, right)
    assert by_key["axes.linewidth"].width == "full"
    assert by_key["font.family"].width == "full"


def test_the_panel_declares_the_41_approved_parameters():
    """Exactly the approved keys, in the approved order, with no duplicate."""
    keys = [param.key for param in mplstyle.STYLE_PARAMS]

    assert len(mplstyle.STYLE_PARAMS) == 41
    assert tuple(keys) == EXPECTED_KEYS
    assert len(set(keys)) == len(keys)


def test_every_parameter_declares_a_known_kind_and_a_default():
    """A widget rule exists for every kind, and no placeholder is blank."""
    for param in mplstyle.STYLE_PARAMS:
        assert param.kind in ALLOWED_KINDS, param.key
        if param.kind == "choice":
            assert param.choices, param.key
        assert param.default, param.key


def test_the_parameters_are_grouped_in_the_six_groups_in_order():
    """Six groups, and every entry of a group sits in one contiguous block."""
    assert mplstyle.GROUPS == GROUP_TITLES

    seen = []
    for param in mplstyle.STYLE_PARAMS:
        assert param.group in mplstyle.GROUPS, param.key
        if not seen or seen[-1] != param.group:
            assert param.group not in seen, param.group
            seen.append(param.group)
    assert tuple(seen) == GROUP_TITLES


# --------------------------------------------------------------------------- #
# Presets
# --------------------------------------------------------------------------- #

#: The keys a shipped preset may carry although the panel never renders them.
#: ``POST /api/style`` loads a preset whole, so such a key reaches the run sheet
#: intact; the panel only ever shows the declared ones.
OUTSIDE_PANEL_KEYS = {
    "colorblind": frozenset({"axes.formatter.limits"}),
}


def test_the_presets_are_discovered_from_the_data_directory():
    """Every sheet next to the module is a preset, ``blank`` excepted."""
    discovered = {
        path.stem
        for path in mplstyle.STYLE_DIR.glob("*.mplstyle")
        if path.stem != "blank"
    }

    assert set(mplstyle.PRESET_NAMES) == discovered
    assert mplstyle.PRESET_NAMES[0] == mplstyle.DEFAULT_PRESET == "DIT"
    rest = sorted(
        (name for name in discovered if name != mplstyle.DEFAULT_PRESET),
        key=str.lower,
    )
    assert mplstyle.PRESET_NAMES == (mplstyle.DEFAULT_PRESET, *rest)
    assert "colorblind" in mplstyle.PRESET_NAMES
    assert "ieee" in mplstyle.PRESET_NAMES


def test_the_shipped_presets_only_use_panel_keys():
    """Every shipped preset is a sheet the panel can show and edit; the one
    ``colorblind`` key outside the panel is listed explicitly."""
    panel_keys = {param.key for param in mplstyle.STYLE_PARAMS}

    for name in mplstyle.PRESET_NAMES:
        values = mplstyle.load_preset(name)
        assert values, name
        outside = set(values) - panel_keys
        assert outside == OUTSIDE_PANEL_KEYS.get(name, frozenset()), name

    assert mplstyle.load_preset("DIT")["font.size"] == "16"
    assert mplstyle.load_preset("nature")["font.size"] == "7"


def test_the_colorblind_preset_keeps_its_key_outside_the_panel():
    """The sheet parses, validates, and its six colours reach the panel."""
    values = mplstyle.load_preset("colorblind")

    assert values["axes.formatter.limits"] == "-3, 4"
    assert values["image.cmap"] == "cividis"
    assert mplstyle.validate(values) == []
    assert mplstyle.parse_colors(values["axes.prop_cycle"]) == [
        "0072B2",
        "009E73",
        "D55E00",
        "CC79A7",
        "F0E442",
        "56B4E9",
    ]


def test_the_ieee_preset_parses_and_validates():
    """The sheet is a legal panel sheet: figsize, fonts and four colours."""
    values = mplstyle.load_preset("ieee")

    assert values["figure.figsize"] == "3.3, 2.5"
    assert values["font.size"] == "8"
    assert mplstyle.validate(values) == []
    assert mplstyle.parse_colors(values["axes.prop_cycle"]) == [
        "000000",
        "D62728",
        "1F77B4",
        "2CA02C",
    ]


def test_load_preset_rejects_an_unknown_name():
    """A name outside the shipped sheets is refused."""
    for name in ("fancy", "", "custom"):
        with pytest.raises(ValueError):
            mplstyle.load_preset(name)


# --------------------------------------------------------------------------- #
# The mplstyle format
# --------------------------------------------------------------------------- #


def test_parse_skips_comments_and_blank_lines():
    """Comment lines vanish, inline comments are cut, spacing is irrelevant."""
    text = (
        "# a comment\n"
        "\n"
        "font.size : 16   # the base size\n"
        "axes.linewidth:1.5\n"
        "  ytick.left: True  \n"
    )

    assert mplstyle.parse(text) == {
        "font.size": "16",
        "axes.linewidth": "1.5",
        "ytick.left": "True",
    }


def test_parse_keeps_the_value_text_verbatim():
    """A cycler value and a pair keep their spelling and inner spaces."""
    values = mplstyle.parse(
        "axes.prop_cycle: cycler('color', ['38A7D0', 'F67088'])\n"
        "figure.figsize: 6.4, 4.8\n"
    )

    assert values["axes.prop_cycle"] == "cycler('color', ['38A7D0', 'F67088'])"
    assert values["figure.figsize"] == "6.4, 4.8"


def test_serialize_round_trips_the_dit_preset():
    """DIT.mplstyle survives serialize -> parse unchanged."""
    values = mplstyle.load_preset("DIT")

    text = mplstyle.serialize(values)

    assert text.endswith("\n")
    assert mplstyle.parse(text) == values


def test_serialize_skips_the_empty_values():
    """An empty value means "write no line", so matplotlib keeps its default."""
    assert mplstyle.serialize({"font.size": "16", "font.family": ""}) == (
        "font.size: 16\n"
    )
    assert mplstyle.serialize({}) == ""


# --------------------------------------------------------------------------- #
# Colours
# --------------------------------------------------------------------------- #


def test_colors_round_trip_through_the_cycler_spelling():
    """The hidden input carries exactly the spelling the sheet needs."""
    colors = ["38A7D0", "F67088"]

    value = mplstyle.join_colors(colors)

    assert value == "cycler('color', ['38A7D0', 'F67088'])"
    assert mplstyle.parse_colors(value) == colors


def test_colors_accept_a_leading_hash():
    """A colour widget submits ``#RRGGBB``; the sheet uses the bare spelling."""
    assert mplstyle.join_colors(["#38a7d0"]) == "cycler('color', ['38a7d0'])"
    assert mplstyle.parse_colors("cycler('color', ['#38a7d0'])") == ["38a7d0"]


def test_parse_colors_returns_nothing_for_a_broken_value():
    """A value the panel cannot read becomes an empty colour list."""
    for value in ("", "not a cycler", "cycler('color', ['12345'])", "cycler('x', [])"):
        assert mplstyle.parse_colors(value) == [], value


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #


def test_validate_accepts_a_valid_value_of_every_kind():
    """The six kinds of widget all have a value the server accepts."""
    values = {
        "font.size": "16",
        "figure.dpi": "100",
        "xtick.top": "True",
        "mathtext.fontset": "stix",
        "image.cmap": "viridis",
        "axes.prop_cycle": "cycler('color', ['38A7D0', '#F67088'])",
        "figure.figsize": "3.3, 2.5",
        "font.family": "Arial",
    }

    assert mplstyle.validate(values) == []


@pytest.mark.parametrize(
    "key, value",
    (
        ("font.size", "big"),
        ("figure.dpi", "100.5"),
        ("xtick.top", "true"),
        ("mathtext.fontset", "comic"),
        ("image.cmap", "not-a-colormap"),
        ("axes.prop_cycle", "cycler('color', ['12345'])"),
        ("figure.figsize", "3.3"),
        ("font.family", "x" * (mplstyle.TEXT_LIMIT + 1)),
    ),
)
def test_validate_reports_one_error_for_a_bad_value(key, value):
    """One error per offending field, carrying the key and a message."""
    errors = mplstyle.validate({key: value})

    assert len(errors) == 1
    assert errors[0].key == key
    assert errors[0].message


def test_validate_accepts_an_empty_value_for_every_kind():
    """Empty means "use the matplotlib default", which is always legal."""
    assert mplstyle.validate({param.key: "" for param in mplstyle.STYLE_PARAMS}) == []
    assert mplstyle.validate({}) == []


def test_the_colormap_whitelist_is_the_command_line_one():
    """``image.cmap`` shares the names of ``-cmap``, not a second list."""
    assert len(mplstyle.COLORMAPS) == len(set(mplstyle.COLORMAPS))
    assert len(mplstyle.COLORMAPS) > 100
    assert "viridis" in mplstyle.COLORMAPS
    assert "coolwarm" in mplstyle.COLORMAPS
    assert "Blues_r" in mplstyle.COLORMAPS
    assert mplstyle.validate({"image.cmap": "rainbow"}) == []
    assert mplstyle.validate({"image.cmap": "rainbow_deluxe"})[0].key == "image.cmap"


# --------------------------------------------------------------------------- #
# File names
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "preset, name",
    (
        ("DIT", "DIT.mplstyle"),
        ("science", "science.mplstyle"),
        ("nature", "nature.mplstyle"),
        ("custom", "custom.mplstyle"),
    ),
)
def test_file_name_of_each_preset(preset, name):
    """A run directory receives exactly this file name."""
    assert mplstyle.file_name(preset) == name


@pytest.mark.parametrize("preset", ("fancy", "", "dit", "Science"))
def test_file_name_rejects_an_unknown_preset(preset):
    """Anything outside the shipped names and ``custom`` is refused, case included."""
    with pytest.raises(ValueError):
        mplstyle.file_name(preset)


# --------------------------------------------------------------------------- #
# The defaults of the panel
# --------------------------------------------------------------------------- #


def test_every_panel_key_has_a_default_in_the_blank_sheet():
    """The matplotlib default of each key is read, never typed into the module.

    ``blank.mplstyle`` ships every parameter commented out, so the assertion
    looks for the parameter line itself and compares the value the module
    resolved against the value written in the file.
    """
    text = (mplstyle.STYLE_DIR / mplstyle.BLANK_STYLE_NAME).read_text(
        encoding="utf-8"
    )

    for param in mplstyle.STYLE_PARAMS:
        line = re.search(
            rf"^#\s*{re.escape(param.key)}\s*:\s*(.*)$", text, re.MULTILINE
        )
        assert line, param.key
        value = line.group(1).split("#", 1)[0].strip()
        if value:
            assert param.default == value, param.key

    assert mplstyle.STYLE_DIR.joinpath("DIT.mplstyle").is_file()
