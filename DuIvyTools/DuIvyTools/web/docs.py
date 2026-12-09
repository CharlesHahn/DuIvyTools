"""
docs module is part of DuIvyTools. This module loads the bilingual parameter
documentation of the web interface: one plain parameter entry is the English and
Chinese text shown in the hover card of a form field, and one command guide is
the what / when / needs block shown in the hover tip of a command name.

The data is deliberately kept out of Python: ``data/docs/params-*.json`` holds the
generic entries shared by every command, and ``data/docs/<command>.json`` holds
the guide and the overrides of one command. A command file wins over a generic
one field by field, so a command may refine only ``effect`` and keep every other
field of the shared entry. ``plain`` (``en`` and ``zh``, both non empty) is the
only mandatory field of a resolved entry: it is what the hover card always shows,
and an entry without it is treated as undocumented.

The loader is forgiving on purpose. A missing directory, an unreadable file, bad
JSON, a malformed entry or a command file whose declared name does not match its
file name never reaches the request: the affected command or parameter simply
falls back to the old argparse help, and a warning with the file name and the
reason is logged here.

Only the standard library is used, and nothing in this module reads a workspace,
starts a process or writes a file.

Written by DuIvy and provided to you by GPLv3 license.
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import Any, Mapping

_LOGGER = logging.getLogger(__name__)

#: Directory of the shipped JSON documentation, resolved against the package so
#: that an installed wheel finds it through ``package_data`` as well.
DOCS_DIR = Path(__file__).resolve().parent.parent / "data" / "docs"

#: A file whose name starts with this prefix is a generic parameter file; every
#: other JSON file is the file of the command it is named after.
GENERIC_PREFIX = "params-"

#: Optional bilingual fields of one parameter, in the order the card renders.
TEXT_FIELDS: tuple[str, ...] = ("plain", "accepts", "blank", "effect", "pitfall")

#: The three bilingual fields of a command guide.
GUIDE_FIELDS: tuple[str, ...] = ("what", "when", "needs")

RELATES_FIELD = "relates"

#: Parameters whose text matplotlib renders as maths when it is wrapped in
#: dollar signs. The user types these values straight into the argv, so DIT's
#: own header shorthand (``\s`` … ``\N``) never reaches them: only ``$…$`` works.
MATH_TEXT_FIELDS: frozenset[str] = frozenset(
    {"title", "xlabel", "ylabel", "zlabel", "legends"}
)

#: The one list-bearing text parameter: the bar labels of a figure command.
MATH_LABEL_LIST = "additional_list"

#: The hint every maths-capable parameter carries. One wording, one example,
#: so the card cannot drift from command to command.
MATH_HINT: dict[str, str] = {
    "en": "Wrap it in $…$ for maths, e.g. $x_1$ renders a subscript.",
    "zh": "用 $…$ 包起来就是数学公式，例如 $x_1$ 是下标。",
}

#: A resolved parameter entry: ``plain`` plus any of the optional fields, where
#: every text field is ``{"en": str, "zh": str}`` and ``relates`` is a list of
#: ``{"param": str, "note": {"en": str, "zh": str}}``.
ParamDoc = dict[str, Any]

#: A command guide: any of ``what`` / ``when`` / ``needs``.
CommandGuide = dict[str, Any]

_Store = tuple[
    dict[str, ParamDoc],  # generic parameters
    dict[str, dict[str, ParamDoc]],  # command -> parameter -> override
    dict[str, CommandGuide],  # command -> guide
]

_store: _Store | None = None
_store_dir: str | None = None


# --------------------------------------------------------------------------- #
# Validation: never let a malformed file reach a request
# --------------------------------------------------------------------------- #


def uses_math(name: str, *, figure: bool) -> bool:
    """Whether this parameter's text is rendered as maths by the plot engine.

    Args:
        name (str): the parameter name, not its flag.
        figure (bool): whether the command draws a figure. ``additional_list``
            only carries text on a figure command; ``ndx_add`` takes atom
            indices with the same option.
    """
    return name in MATH_TEXT_FIELDS or (figure and name == MATH_LABEL_LIST)


def _bilingual(value: object) -> dict[str, str] | None:
    """Return a bilingual text when both languages are non empty, else ``None``."""
    if not isinstance(value, Mapping):
        return None
    en = value.get("en")
    zh = value.get("zh")
    if not isinstance(en, str) or not en.strip():
        return None
    if not isinstance(zh, str) or not zh.strip():
        return None
    return {"en": en.strip(), "zh": zh.strip()}


def _validated_relates(
    value: object, filename: str, param_name: str
) -> list[dict[str, Any]] | None:
    """Validate the ``relates`` list, dropping the items that are malformed."""
    if not isinstance(value, list):
        _LOGGER.warning(
            "ignoring relates of parameter %r in %s: expected a list",
            param_name,
            filename,
        )
        return None
    relates: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, Mapping):
            _LOGGER.warning(
                "ignoring relates[%d] of parameter %r in %s: expected an object",
                index,
                param_name,
                filename,
            )
            continue
        related = item.get("param")
        note = _bilingual(item.get("note"))
        if not isinstance(related, str) or not related.strip():
            _LOGGER.warning(
                "ignoring relates[%d] of parameter %r in %s: 'param' is missing",
                index,
                param_name,
                filename,
            )
            continue
        if note is None:
            _LOGGER.warning(
                "ignoring relates[%d] of parameter %r in %s: "
                "'note' needs non empty 'en' and 'zh'",
                index,
                param_name,
                filename,
            )
            continue
        relates.append({"param": related.strip(), "note": note})
    return relates


def _validated_param(
    filename: str,
    name: object,
    raw: object,
    *,
    require_plain: bool,
) -> ParamDoc | None:
    """Validate one parameter entry; ``None`` means it must be ignored.

    ``require_plain`` is true for a generic entry, which is the base of the merge
    and therefore has to carry the mandatory field. A command override may refine
    any subset of fields, ``plain`` included.
    """
    if not isinstance(name, str) or not name.strip():
        _LOGGER.warning("ignoring a parameter in %s: the name is empty", filename)
        return None
    if not isinstance(raw, Mapping):
        _LOGGER.warning(
            "ignoring parameter %r in %s: expected an object", name, filename
        )
        return None

    entry: ParamDoc = {}
    for field in TEXT_FIELDS:
        if field not in raw:
            continue
        text = _bilingual(raw[field])
        if text is None:
            _LOGGER.warning(
                "ignoring %s of parameter %r in %s: "
                "expected non empty 'en' and 'zh'",
                field,
                name,
                filename,
            )
            continue
        entry[field] = text

    if RELATES_FIELD in raw:
        relates = _validated_relates(raw[RELATES_FIELD], filename, name)
        if relates:
            entry[RELATES_FIELD] = relates

    if require_plain and "plain" not in entry:
        _LOGGER.warning(
            "ignoring parameter %r in %s: 'plain' is required",
            name,
            filename,
        )
        return None
    return entry or None


def _validated_params(
    filename: str, value: object, *, require_plain: bool
) -> dict[str, ParamDoc]:
    """Validate the ``params`` mapping of one file, entry by entry."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        _LOGGER.warning(
            "ignoring params of %s: expected an object, got %s",
            filename,
            type(value).__name__,
        )
        return {}
    params: dict[str, ParamDoc] = {}
    for name, raw in value.items():
        entry = _validated_param(
            filename, name, raw, require_plain=require_plain
        )
        if entry is not None:
            params[str(name).strip()] = entry
    return params


def _validated_guide(filename: str, value: object) -> CommandGuide | None:
    """Validate the ``guide`` mapping of a command file."""
    if value is None:
        return None
    if not isinstance(value, Mapping):
        _LOGGER.warning(
            "ignoring guide of %s: expected an object, got %s",
            filename,
            type(value).__name__,
        )
        return None
    guide: CommandGuide = {}
    for field in GUIDE_FIELDS:
        if field not in value:
            continue
        text = _bilingual(value[field])
        if text is None:
            _LOGGER.warning(
                "ignoring guide.%s of %s: expected non empty 'en' and 'zh'",
                field,
                filename,
            )
            continue
        guide[field] = text
    return guide or None


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def _read_json(path: Path) -> dict[str, Any] | None:
    """Read one JSON object, warning instead of raising on any failure."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except json.JSONDecodeError as error:
        _LOGGER.warning(
            "ignoring docs file %s: invalid JSON (%s)", path.name, error
        )
        return None
    except OSError as error:
        _LOGGER.warning(
            "ignoring docs file %s: cannot read it (%s)", path.name, error
        )
        return None
    if not isinstance(payload, dict):
        _LOGGER.warning(
            "ignoring docs file %s: expected a JSON object, got %s",
            path.name,
            type(payload).__name__,
        )
        return None
    return payload


def _merge_into(
    target: dict[str, ParamDoc], filename: str, params: Mapping[str, ParamDoc]
) -> None:
    """Merge validated entries into ``target`` field by field."""
    for name, entry in params.items():
        target[name] = merge_param(target.get(name), entry) or entry


def _load_generic(path: Path, payload: Mapping[str, Any]) -> dict[str, ParamDoc]:
    """Load a ``params-*.json`` file: every entry must carry ``plain``."""
    return _validated_params(
        path.name, payload.get("params"), require_plain=True
    )


def _load_command(
    path: Path, payload: Mapping[str, Any]
) -> tuple[dict[str, ParamDoc], CommandGuide | None]:
    """Load one ``<command>.json`` file, refusing a mismatched command name."""
    command = path.stem
    declared = payload.get("command")
    if declared != command:
        _LOGGER.warning(
            "ignoring docs file %s: 'command' is %r but the file name says %r",
            path.name,
            declared,
            command,
        )
        return {}, None
    overrides = _validated_params(
        path.name, payload.get("params"), require_plain=False
    )
    guide = _validated_guide(path.name, payload.get("guide"))
    return overrides, guide


def _load() -> _Store:
    """Load every JSON file of ``DOCS_DIR``, reusing the cached result."""
    global _store, _store_dir
    directory = str(Path(DOCS_DIR))
    if _store is not None and _store_dir == directory:
        return _store

    generic: dict[str, ParamDoc] = {}
    overrides: dict[str, dict[str, ParamDoc]] = {}
    guides: dict[str, CommandGuide] = {}

    root = Path(DOCS_DIR)
    try:
        paths = sorted(root.glob("*.json")) if root.is_dir() else []
    except OSError as error:
        _LOGGER.warning("cannot list docs directory %s: %s", root, error)
        paths = []

    for path in paths:
        payload = _read_json(path)
        if payload is None:
            continue
        if path.name.startswith(GENERIC_PREFIX):
            _merge_into(generic, path.name, _load_generic(path, payload))
            continue
        command_overrides, guide = _load_command(path, payload)
        if command_overrides:
            _merge_into(
                overrides.setdefault(path.stem, {}),
                path.name,
                command_overrides,
            )
        if guide is not None:
            guides[path.stem] = guide

    _store = (generic, overrides, guides)
    _store_dir = directory
    return _store


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #


def merge_param(
    base: Mapping[str, Any] | None, override: Mapping[str, Any] | None
) -> ParamDoc | None:
    """Merge one parameter entry over another, field by field.

    ``override`` wins on every field it defines; a field it omits keeps the value
    from ``base``. ``relates`` is a whole field too, so a command that lists its
    own related parameters replaces the generic list instead of appending to it.
    """
    merged: ParamDoc = dict(base or {})
    merged.update(dict(override or {}))
    return merged or None


def resolve_param(command: str, name: str) -> ParamDoc | None:
    """Return the merged documentation of one parameter, or ``None``.

    ``None`` means "undocumented": the command override only refines the generic
    entry, and an entry without a valid ``plain`` never reaches the interface, so
    the template keeps rendering the old argparse help instead.
    """
    generic, overrides, _guides = _load()
    override = overrides.get(command, {}).get(name)
    merged = merge_param(generic.get(name), override)
    if not merged or "plain" not in merged:
        return None
    return copy.deepcopy(merged)


def command_guide(command: str) -> CommandGuide | None:
    """Return the guide of one command, or ``None`` when it is undocumented."""
    _generic, _overrides, guides = _load()
    guide = guides.get(command)
    return copy.deepcopy(guide) if guide is not None else None


def command_guides() -> dict[str, CommandGuide]:
    """Return every command guide, for the JSON block the page injects."""
    _generic, _overrides, guides = _load()
    return copy.deepcopy(guides)


def reload() -> None:
    """Drop the cache so the next call reads ``DOCS_DIR`` again (tests, tools)."""
    global _store, _store_dir
    _store = None
    _store_dir = None
