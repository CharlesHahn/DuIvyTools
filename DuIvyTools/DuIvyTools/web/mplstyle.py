"""
mplstyle module is part of DuIvyTools. This module owns the matplotlib style
sheet the web interface edits: the declarative table of the parameters the Plot
style panel renders, the parser and serialiser of the mplstyle format, the
per-kind validation rules and the style names a session can carry.

The style is a session state of the web layer, not a file of the user: whenever
a run is started, ``app.py`` writes the current values into that run directory
as ``<preset>.mplstyle``. DIT's ``Visualizer_matplotlib.load_style()`` scans the
working directory for ``*.mplstyle`` and picks up the one file it finds, so the
style reaches the figure without a single change inside DIT.

The defaults are not written here by hand: ``data/mplstyle/blank.mplstyle`` is
the commented out table matplotlib itself ships, and every key of the panel is
found in it. The table and the parser are both exercised by
``Tests/web/test_web_mplstyle.py``.

Written by DuIvy and provided to you by GPLv3 license.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

base = os.path.dirname(os.path.realpath(os.path.join(__file__, "..")))
if base not in sys.path:
    sys.path.insert(0, base)

from . import core  # noqa: E402  (after the sys.path set up, like core.py)

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

#: Package data directory holding the shipped style sheets.
STYLE_DIR = Path(__file__).resolve().parent.parent / "data" / "mplstyle"

#: The full matplotlib parameter table, every line commented out. It is the one
#: source of the ``default`` of each panel entry, so a matplotlib upgrade that
#: renames a parameter surfaces here instead of silently blanking a placeholder.
BLANK_STYLE_NAME = "blank.mplstyle"

#: Suffix of every style sheet; a run directory must end up with one such file.
_STYLE_SUFFIX = "mplstyle"

#: Preset a session opens on, and the one the selector lists first.
DEFAULT_PRESET = "DIT"

#: ``custom`` is not a shipped file: it is the name the sheet is written under
#: once the user edits any value.
CUSTOM_PRESET = "custom"

#: Groups of the panel, in display order. ``STYLE_PARAMS`` is ordered so that the
#: entries of one group are contiguous. The interface is English throughout, so
#: the headings are too.
GROUP_FONT = "Font & text"
GROUP_AXES = "Axes & ticks"
GROUP_LINES = "Lines & grid"
GROUP_LEGEND = "Legend"
GROUP_IMAGE = "Image & color"
GROUP_FIGURE = "Figure & output"

GROUPS: tuple[str, ...] = (
    # Output settings are the ones people touch on every run, so they come first.
    GROUP_FIGURE,
    GROUP_FONT,
    GROUP_AXES,
    GROUP_LINES,
    GROUP_LEGEND,
    GROUP_IMAGE,
)

#: Kinds the panel knows how to render and ``validate`` knows how to check.
KINDS: frozenset[str] = frozenset(
    {"number", "int", "bool", "text", "choice", "colors", "cmap", "pair"}
)

#: Matplotlib's own default of ``text.latex.preamble`` is the empty string, and
#: the table in ``blank.mplstyle`` carries no value for it either. The panel
#: still needs a non-empty placeholder, so an empty entry falls back to this
#: marker, which says exactly what the default is.
EMPTY_DEFAULT = "(empty)"

#: Upper bound of a free text value, so a pasted log cannot bloat the state.
TEXT_LIMIT = 2000

#: matplotlib accepts ``#RRGGBB`` and ``RRGGBB``; the cycler list the panel
#: writes uses the bare form, which is what the shipped DIT sheet uses too.
_HEX_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")

#: ``cycler('color', ['38A7D0', ...])``, the spelling matplotlib.rcsetup uses.
_CYCLER_RE = re.compile(
    r"^cycler\(\s*(['\"])color\1\s*,\s*\[(.*)\]\s*\)$", re.DOTALL
)

#: One parameter line of the blank matplotlibrc table. The file ships every
#: parameter commented out (``#font.size: 10.0``), so the default reader strips
#: the marker of a line that really declares a parameter and leaves the prose
#: comments (``##``, indented notes) alone.
_BLANK_KEY_RE = re.compile(r"^#\s*([A-Za-z][\w.-]*)\s*:")

_QUOTES = ("'", '"')

#: Placeholder of a key the table cannot answer for; the test suite pins that
#: every panel key is present in ``blank.mplstyle``, so this is a safety net.
MISSING_DEFAULT = EMPTY_DEFAULT


# --------------------------------------------------------------------------- #
# Data classes
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class StyleParam:
    """One mplstyle parameter the Plot style panel exposes.

    ``kind`` drives the widget, the value handling and the validation rule, and
    is one of ``KINDS``. ``choices`` is the closed list of a ``choice`` (and the
    list of colormaps for a ``cmap``; ``app.py`` fills the latter from
    ``core.py``). ``group`` is one of ``GROUPS``, and ``default`` is the value
    matplotlib uses when the line is absent, read from ``blank.mplstyle``.

    ``width`` says how much of a panel row the field takes: ``"half"`` fields
    are laid out two per row and therefore must be authored as a pair that
    belongs together (``xtick.major.size`` next to ``xtick.major.width``,
    ``xtick.direction`` next to ``ytick.direction``), while ``"full"`` fields
    occupy the whole row. That pairing lives in the order of ``STYLE_PARAMS``,
    not in the template.
    """

    key: str
    kind: str
    group: str
    choices: tuple[str, ...] = ()
    default: str = ""
    width: str = "half"


@dataclass(frozen=True)
class StyleError:
    """A field level validation error, addressed by ``StyleParam.key``."""

    key: str
    message: str


# --------------------------------------------------------------------------- #
# Defaults: read out of the commented out matplotlibrc table
# --------------------------------------------------------------------------- #


def parse(text: str) -> dict[str, str]:
    """Parse mplstyle text into a ``key -> value`` mapping.

    The format is the matplotlibrc one: blank lines and ``#`` comment lines are
    skipped, a line is split at its first colon, an inline comment (``#`` to the
    end of the line) is dropped and both sides are stripped. A value keeps its
    spelling otherwise -- ``6.4, 4.8`` and ``cycler(...)`` must stay what they
    are. A user sheet is read with exactly these rules; the commented out blank
    table is uncommented first (``_blank_defaults``) and then read the same way.

    Args:
        text (str): the content of one mplstyle file.

    Returns:
        dict[str, str]: the parameters in file order (later duplicates win).
    """
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition(":")
        if not separator:
            continue
        name = key.strip()
        if not name:
            continue
        values[name] = value.split("#", 1)[0].strip()
    return values


def _read_style_file(name: str) -> str:
    """Read one shipped style sheet (a broken install raises ``OSError``)."""
    return (STYLE_DIR / name).read_text(encoding="utf-8")


def _blank_defaults() -> dict[str, str]:
    """The matplotlib default of every parameter, read once at import time.

    ``blank.mplstyle`` is the table matplotlib ships: every parameter line is
    commented out, so the ordinary ``parse`` (which skips comments) would return
    nothing. A line that declares a parameter is recognised by the shape
    ``#key: value``, uncommented and then read with the very same value rules.
    """
    defaults: dict[str, str] = {}
    for raw_line in _read_style_file(BLANK_STYLE_NAME).splitlines():
        line = raw_line.strip()
        if not _BLANK_KEY_RE.match(line):
            continue
        defaults.update(parse(line.lstrip("#").strip()))
    return defaults


_BLANK_DEFAULTS: dict[str, str] = _blank_defaults()


def _default_of(key: str) -> str:
    """The placeholder of one key: the matplotlibrc value, or its empty marker."""
    return _BLANK_DEFAULTS.get(key, "").strip() or MISSING_DEFAULT


def _param(
    key: str,
    kind: str,
    group: str,
    choices: Sequence[str] = (),
    width: str = "half",
) -> StyleParam:
    """Build one panel entry, filling its default from ``blank.mplstyle``."""
    return StyleParam(
        key=key,
        kind=kind,
        group=group,
        choices=tuple(choices),
        default=_default_of(key),
        width=width,
    )


# --------------------------------------------------------------------------- #
# The 41 panel parameters, in panel order
# --------------------------------------------------------------------------- #

STYLE_PARAMS: tuple[StyleParam, ...] = (
    # --------------------------------------------------- figure and output ---
    _param("figure.figsize", "pair", GROUP_FIGURE, width="full"),
    _param("figure.dpi", "int", GROUP_FIGURE),
    _param("savefig.dpi", "int", GROUP_FIGURE),
    _param("savefig.bbox", "choice", GROUP_FIGURE, ("standard", "tight")),
    _param("savefig.pad_inches", "number", GROUP_FIGURE),
    # The order is the layout: two ``half`` entries in a row share a row, so a
    # pair here must be a pair a user would read together (x next to y, size
    # next to width). Anything whose meaning stands alone is ``full``.
    # ------------------------------------------------------- font and text ---
    _param("font.family", "text", GROUP_FONT, width="full"),
    _param("font.size", "number", GROUP_FONT),
    _param("axes.labelsize", "number", GROUP_FONT),
    _param("xtick.labelsize", "number", GROUP_FONT),
    _param("ytick.labelsize", "number", GROUP_FONT),
    _param("legend.fontsize", "number", GROUP_FONT, width="full"),
    _param("font.serif", "text", GROUP_FONT, width="full"),
    _param("font.sans-serif", "text", GROUP_FONT, width="full"),
    _param(
        "mathtext.fontset",
        "choice",
        GROUP_FONT,
        ("dejavusans", "dejavuserif", "cm", "stix", "stixsans", "custom"),
        width="full",
    ),
    _param("text.latex.preamble", "text", GROUP_FONT, width="full"),
    # ------------------------------------------------------ axes and ticks ---
    # The frame width is not a tick property, so it keeps its own row; the rest
    # is paired x-with-y and size-with-width, which is how a user reads them.
    _param("axes.linewidth", "number", GROUP_AXES, width="full"),
    _param("xtick.direction", "choice", GROUP_AXES, ("in", "out", "inout")),
    _param("ytick.direction", "choice", GROUP_AXES, ("in", "out", "inout")),
    _param("xtick.bottom", "bool", GROUP_AXES),
    _param("xtick.top", "bool", GROUP_AXES),
    _param("ytick.left", "bool", GROUP_AXES),
    _param("ytick.right", "bool", GROUP_AXES),
    _param("xtick.minor.visible", "bool", GROUP_AXES),
    _param("ytick.minor.visible", "bool", GROUP_AXES),
    _param("xtick.major.size", "number", GROUP_AXES),
    _param("xtick.major.width", "number", GROUP_AXES),
    _param("ytick.major.size", "number", GROUP_AXES),
    _param("ytick.major.width", "number", GROUP_AXES),
    _param("xtick.minor.size", "number", GROUP_AXES),
    _param("xtick.minor.width", "number", GROUP_AXES),
    _param("ytick.minor.size", "number", GROUP_AXES),
    _param("ytick.minor.width", "number", GROUP_AXES),
    # --------------------------------------------------- lines and grid -----
    _param("lines.linewidth", "number", GROUP_LINES),
    _param("lines.markersize", "number", GROUP_LINES),
    _param("grid.linewidth", "number", GROUP_LINES, width="full"),
    # ----------------------------------------------------------- legend -----
    _param(
        "legend.loc",
        "choice",
        GROUP_LEGEND,
        (
            "best",
            "upper right",
            "upper left",
            "lower left",
            "lower right",
            "right",
            "center left",
            "center right",
            "lower center",
            "upper center",
            "center",
        ),
        width="full",
    ),
    _param("legend.frameon", "bool", GROUP_LEGEND),
    _param("legend.fancybox", "bool", GROUP_LEGEND),
    # -------------------------------------------------- image and colour -----
    _param("axes.prop_cycle", "colors", GROUP_IMAGE, width="full"),
    _param("image.cmap", "cmap", GROUP_IMAGE, width="full"),
    _param("image.aspect", "choice", GROUP_IMAGE, ("auto", "equal"), width="full"),
)


def _colormap_choices() -> tuple[str, ...]:
    """The colormap whitelist, read off the ``-cmap`` option declared in core.

    ``image.cmap`` of a style sheet and ``-cmap`` of a command are the same
    closed list, and ``core.py`` already owns it. Reading it there keeps the two
    from drifting apart, and no arbitration between them happens here.
    """
    for spec in core.COMMANDS.values():
        for param in spec.params:
            if param.name == "colormap":
                return param.choices
    return ()


#: The colormap names ``image.cmap`` accepts (the ``-cmap`` whitelist: every
#: matplotlib colormap, reversed variants included).
COLORMAPS: tuple[str, ...] = _colormap_choices()


# --------------------------------------------------------------------------- #
# Presets and file names
# --------------------------------------------------------------------------- #


def _discover_presets() -> tuple[str, ...]:
    """The shipped preset names, discovered from ``STYLE_DIR``.

    Every ``*.mplstyle`` shipped next to this module is a preset, except
    ``blank.mplstyle``: that is the commented out matplotlib table the panel
    defaults are read from, not a sheet a session may carry. ``DEFAULT_PRESET``
    comes first, so a fresh session opens on it; the rest follow in case
    insensitive alphabetical order, which keeps the selector stable however the
    filesystem lists the directory.
    """
    return tuple(
        sorted(
            (
                path.stem
                for path in STYLE_DIR.glob(f"*.{_STYLE_SUFFIX}")
                if path.name != BLANK_STYLE_NAME
            ),
            key=lambda name: (name != DEFAULT_PRESET, name.lower()),
        )
    )


#: Style names a session can carry, in selector order: the discovered sheets.
PRESET_NAMES: tuple[str, ...] = _discover_presets()


def load_preset(name: str) -> dict[str, str]:
    """Read and parse one shipped preset.

    Args:
        name (str): one of ``PRESET_NAMES``. ``custom`` is not a shipped file:
            the session starts it from the DIT sheet, so asking for it is an
            error here.

    Returns:
        dict[str, str]: the parameters of the preset, in file order.

    Raises:
        ValueError: ``name`` is not a shipped preset.
    """
    if name not in PRESET_NAMES:
        raise ValueError(f"unknown style preset: {name}")
    return parse(_read_style_file(f"{name}.{_STYLE_SUFFIX}"))


def file_name(preset: str) -> str:
    """The file a run directory receives for one preset.

    Args:
        preset (str): one of ``PRESET_NAMES`` or ``custom``.

    Returns:
        str: ``"<preset>.mplstyle"``.

    Raises:
        ValueError: ``preset`` is no shipped name and not ``custom``.
    """
    if preset not in PRESET_NAMES and preset != CUSTOM_PRESET:
        raise ValueError(f"unknown style preset: {preset}")
    return f"{preset}.{_STYLE_SUFFIX}"


# --------------------------------------------------------------------------- #
# Serialisation
# --------------------------------------------------------------------------- #


def serialize(values: Mapping[str, str]) -> str:
    """Render ``key -> value`` as mplstyle text, in mapping order.

    An empty value means "do not write this line", so matplotlib keeps its own
    default. The text ends with a newline; an all-empty mapping is the empty
    string.
    """
    lines = [
        f"{key}: {value}"
        for key, value in values.items()
        if value is not None and str(value) != ""
    ]
    return "\n".join(lines) + "\n" if lines else ""


def parse_colors(value: str) -> list[str]:
    """Split a ``cycler('color', [...])`` value into bare hex strings.

    Returns ``[]`` for anything that is not a colour cycle, so the panel of a
    broken value simply starts empty instead of raising inside a template.
    """
    text = "" if value is None else str(value).strip()
    match = _CYCLER_RE.match(text)
    if not match:
        return []
    colors: list[str] = []
    for token in _color_tokens(match.group(2)):
        color = _hex_color(token)
        if color is None:
            return []
        colors.append(color)
    return colors


def join_colors(colors: Sequence[str]) -> str:
    """Render colour hex strings as the ``cycler('color', [...])`` spelling."""
    items = [f"'{_bare_hex(color)}'" for color in colors]
    return "cycler('color', [" + ", ".join(items) + "])"


def _color_tokens(body: str) -> list[str]:
    """The non-empty comma separated tokens inside a cycler colour list."""
    return [token.strip() for token in body.split(",") if token.strip()]


def _hex_color(token: str) -> str | None:
    """Strip the quotes of one token; ``None`` when it is not a 6 digit hex."""
    text = token.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in _QUOTES:
        text = text[1:-1].strip()
    return _bare_hex(text) if _HEX_RE.match(text) else None


def _bare_hex(color: str) -> str:
    """The hex spelling matplotlib writes: six digits, no leading ``#``."""
    text = "" if color is None else str(color).strip()
    return text[1:] if text.startswith("#") else text


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #


def validate(values: Mapping[str, object]) -> list[StyleError]:
    """Check submitted style values, one error per offending key.

    An empty value is always legal: it means "do not write this line", and
    matplotlib then uses its own default. Unknown keys are ignored here; the
    route drops them before this call.

    Args:
        values (Mapping[str, object]): ``key -> submitted value``.

    Returns:
        list[StyleError]: one error per offending key, empty when valid.
    """
    errors: list[StyleError] = []
    for param in STYLE_PARAMS:
        if param.key not in values:
            continue
        message = _validate_value(param, values[param.key])
        if message is not None:
            errors.append(StyleError(param.key, message))
    return errors


def _validate_value(param: StyleParam, raw: object) -> str | None:
    """Return the error message of one value, ``None`` when it is valid."""
    text = "" if raw is None else str(raw)
    value = text.strip()
    if not value:
        return None
    if param.kind == "number":
        return None if _is_number(value) else "must be a number"
    if param.kind == "int":
        return None if _is_int(value) else "must be an integer"
    if param.kind == "bool":
        return None if value in ("True", "False") else "must be True or False"
    if param.kind == "choice":
        if value in param.choices:
            return None
        return "choose one of: " + " / ".join(param.choices)
    if param.kind == "cmap":
        if value in COLORMAPS:
            return None
        return f"unknown colormap: {value}"
    if param.kind == "colors":
        if parse_colors(value):
            return None
        return "must be a cycler('color', ['RRGGBB', ...]) list"
    if param.kind == "pair":
        return None if _is_pair(value) else "must be two numbers, comma separated"
    if param.kind == "text":
        if len(text) <= TEXT_LIMIT:
            return None
        return f"must be at most {TEXT_LIMIT} characters"
    return None


def _is_number(value: str) -> bool:
    """Tell whether matplotlib would read the value as a float."""
    try:
        float(value)
    except ValueError:
        return False
    return True


def _is_int(value: str) -> bool:
    """Tell whether matplotlib would read the value as an int."""
    try:
        int(value)
    except ValueError:
        return False
    return True


def _is_pair(value: str) -> bool:
    """Tell whether the value is exactly two comma separated numbers."""
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 2 or not all(parts):
        return False
    return all(_is_number(part) for part in parts)
