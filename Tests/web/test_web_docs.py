"""
Test cases for web/docs.py, the loader of the bilingual parameter documentation,
and for the bilingual hover cards it feeds in workbench.html.

The fixture files here are built in ``tmp_path`` and pointed at through
``docs.DOCS_DIR``; the shipped ``data/docs`` tree is never written by a test.
The last group checks the real content once the three content files exist:
``pytest.skip("docs not written yet")`` keeps the foundation test green while the
content is still being written.

The transport module is loaded under the same private alias used by
``test_web_routes.py`` so that both files share one import of ``web.app`` (and,
more importantly, one ``web.docs`` module whose cache the route tests exercise).

Written for DuIvyTools unit testing.
"""

import importlib
import json
import logging
import os
import re
import sys
import types
from pathlib import Path

import pytest

# --------------------------------------------------------------------------- #
# Module loading: the real ``web`` package under a private alias
# --------------------------------------------------------------------------- #

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

# ``Tests/web`` must never shadow the DIT ``web`` package, so the real package is
# registered under a private alias whose ``__path__`` points at the source
# directory; ``app.py`` keeps its ordinary relative imports.
PACKAGE = "dit_web_transport"
_package = types.ModuleType(PACKAGE)
_package.__path__ = [os.path.join(SRC_PATH, "web")]
sys.modules.setdefault(PACKAGE, _package)

from fastapi.testclient import TestClient  # noqa: E402  (after the path setup)
from markupsafe import escape  # noqa: E402

app_module = importlib.import_module(f"{PACKAGE}.app")
core = importlib.import_module(f"{PACKAGE}.core")
docs = importlib.import_module(f"{PACKAGE}.docs")

REAL_DOCS_DIR = Path(SRC_PATH) / "data" / "docs"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _text(en, zh):
    """One bilingual field, the shape every English/Chinese pair has."""
    return {"en": en, "zh": zh}


def _write(directory, name, payload):
    """Write one JSON documentation file into the temporary docs directory."""
    path = Path(directory) / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _generic(entries):
    """The body of a ``params-*.json`` file."""
    return {"params": entries}


def _command(name, params=None, guide=None):
    """The body of one ``<command>.json`` file."""
    payload = {"command": name}
    if guide is not None:
        payload["guide"] = guide
    if params is not None:
        payload["params"] = params
    return payload


def _guide():
    return {
        "what": _text("Show one or more xvg curves", "绘制一条或多条 xvg 曲线"),
        "when": _text("When a run already produced an xvg", "当模拟已经生成 xvg 时"),
        "needs": _text("At least one .xvg file", "至少一个 .xvg 文件"),
    }


def _legends_generic():
    return {
        "plain": _text("Legend entries shown on the plot", "图中显示的图例文字"),
        "accepts": _text("One label per curve", "每条曲线一个标签"),
        "effect": _text("Generic effect", "通用效果"),
        "blank": _text("Keep the default labels", "留空时使用默认标签"),
        "pitfall": _text("Too many labels crowd the figure", "标签太多会挤占图面"),
    }


def _page(tmp_path, query="/"):
    """Build one application and return the HTML of one workbench page."""
    application = app_module.create_app(
        runs_dir=str(tmp_path / "runs"), browse_start=str(tmp_path)
    )
    with TestClient(application) as client:
        response = client.get(query)
    assert response.status_code == 200, response.text
    return response.text


def _visible_text(fragment):
    """Strip the markup of one snippet to compare rendered label text."""
    return re.sub(r"<[^>]+>", "", fragment)


def _param_tip(html, name):
    """Slice one rendered field from its ``data-param`` marker to its help line."""
    start = html.index(f'data-param="{name}"')
    tip_start = html.index('class="param-tip"', start)
    end = html.find('<p class="help"', tip_start)
    assert end != -1, f"parameter {name}: the field block was not closed"
    return html[tip_start:end]


@pytest.fixture
def docs_root(tmp_path, monkeypatch):
    """A temporary docs directory that the loader reads instead of the package."""
    root = tmp_path / "docs"
    root.mkdir()
    monkeypatch.setattr(docs, "DOCS_DIR", root)
    docs.reload()
    yield root
    docs.reload()


# --------------------------------------------------------------------------- #
# Merge
# --------------------------------------------------------------------------- #


def test_merge_param_overrides_field_by_field():
    """``override`` wins per field; an omitted field keeps the base value."""
    base = {"plain": _text("base en", "base zh"), "effect": _text("old", "旧")}
    override = {"effect": _text("new", "新"), "relates": []}

    merged = docs.merge_param(base, override)

    assert merged["plain"] == base["plain"]
    assert merged["effect"] == override["effect"]
    assert base["effect"] == _text("old", "旧")


def test_merge_param_handles_missing_sides():
    """An empty merge has no document, which the public API turns into ``None``."""
    assert docs.merge_param(None, None) is None
    assert docs.merge_param({"plain": _text("en", "zh")}, None) == {
        "plain": _text("en", "zh")
    }


# --------------------------------------------------------------------------- #
# Loading and merging real files
# --------------------------------------------------------------------------- #


def test_command_override_merges_with_generic_entry(docs_root):
    """The command file changes only the fields it defines."""
    _write(docs_root, "params-common.json", _generic({"legends": _legends_generic()}))
    override = {
        "effect": _text("Command effect", "命令效果"),
        "relates": [
            {
                "param": "xlabel",
                "note": _text("Name the x axis", "给 x 轴命名"),
            }
        ],
    }
    _write(
        docs_root,
        "xvg_show.json",
        _command("xvg_show", {"legends": override}, _guide()),
    )

    merged = docs.resolve_param("xvg_show", "legends")

    assert merged["plain"] == _legends_generic()["plain"]
    assert merged["accepts"] == _legends_generic()["accepts"]
    assert merged["blank"] == _legends_generic()["blank"]
    assert merged["pitfall"] == _legends_generic()["pitfall"]
    assert merged["effect"] == override["effect"]
    assert merged["relates"] == override["relates"]
    # Another command keeps the generic effect: overrides never leak sideways.
    assert docs.resolve_param("xvg_compare", "legends")["effect"] == _legends_generic()[
        "effect"
    ]


def test_parameter_absent_from_command_file_falls_back_to_generic(docs_root):
    """A command that documents only ``legends`` still inherits ``begin``."""
    _write(docs_root, "params-common.json", _generic({"begin": _legends_generic()}))
    _write(
        docs_root,
        "xvg_show.json",
        _command("xvg_show", {"legends": _legends_generic()}, _guide()),
    )

    assert docs.resolve_param("xvg_show", "begin") == _legends_generic()


def test_plain_is_required_and_must_be_bilingual(docs_root):
    """An entry without both languages is undocumented, not half rendered."""
    _write(
        docs_root,
        "params-common.json",
        _generic(
            {
                "zh-only": {"plain": {"zh": "只有中文"}},
                "empty-en": {"plain": {"en": "  ", "zh": "中文"}},
                "effect-only": {"effect": _text("effect", "效果")},
                "good": {"plain": _text("good", "好")},
            }
        ),
    )

    assert docs.resolve_param("xvg_show", "zh-only") is None
    assert docs.resolve_param("xvg_show", "empty-en") is None
    assert docs.resolve_param("xvg_show", "effect-only") is None
    assert docs.resolve_param("xvg_show", "good") == {"plain": _text("good", "好")}


def test_command_effect_without_any_plain_is_not_documentation(docs_root):
    """A refinement cannot create a card without the mandatory ``plain`` field."""
    _write(
        docs_root,
        "xvg_show.json",
        _command("xvg_show", {"legends": {"effect": _text("only", "只有")}}),
    )

    assert docs.resolve_param("xvg_show", "legends") is None


def test_bad_file_does_not_break_the_good_ones(docs_root, caplog):
    """Bad JSON is logged with its file name and skipped, the rest still loads."""
    _write(docs_root, "params-common.json", _generic({"begin": _legends_generic()}))
    (docs_root / "params-broken.json").write_text("{not json", encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger=docs.__name__):
        docs.reload()
        assert docs.resolve_param("xvg_show", "begin") is not None

    assert "params-broken.json" in caplog.text
    assert "invalid JSON" in caplog.text


def test_wrong_structure_is_ignored(docs_root, caplog):
    """A list at the top, a list for params and scalar entries never raise."""
    (docs_root / "params-list.json").write_text("[]", encoding="utf-8")
    _write(
        docs_root,
        "params-shapes.json",
        {"params": {"scalar": "nope", "list": [], "plain-only-en": {"plain": {"en": "x"}}}},
    )
    _write(docs_root, "params-params-list.json", {"params": []})

    with caplog.at_level(logging.WARNING, logger=docs.__name__):
        docs.reload()
        assert docs.resolve_param("xvg_show", "scalar") is None
        assert docs.resolve_param("xvg_show", "plain-only-en") is None

    assert "params-list.json" in caplog.text
    assert "params-params-list.json" in caplog.text


def test_malformed_optional_fields_are_dropped(docs_root, caplog):
    """One bad field or relate item is dropped; the rest of the card survives."""
    entry = {
        "plain": _text("good", "好"),
        "effect": "not a bilingual object",
        "relates": [
            "not an object",
            {"param": "", "note": _text("note", "备注")},
            {"param": "xlabel", "note": _text("Name it", "命名")},
            {"param": "ylabel"},
        ],
    }
    _write(docs_root, "params-common.json", _generic({"legends": entry}))

    with caplog.at_level(logging.WARNING, logger=docs.__name__):
        docs.reload()
        document = docs.resolve_param("xvg_show", "legends")

    assert document["plain"] == _text("good", "好")
    assert "effect" not in document
    assert document["relates"] == [
        {"param": "xlabel", "note": _text("Name it", "命名")}
    ]
    assert "relates[0]" in caplog.text


# --------------------------------------------------------------------------- #
# File naming
# --------------------------------------------------------------------------- #


def test_params_prefix_marks_a_generic_file(docs_root):
    """``params-*.json`` loads without a ``command`` key; other names need one."""
    _write(
        docs_root,
        "params-shared.json",
        {"command": "ignored-for-generic-files", "params": {"begin": _legends_generic()}},
    )

    assert docs.resolve_param("xvg_show", "begin") == _legends_generic()
    assert docs.command_guide("ignored-for-generic-files") is None


def test_command_file_without_declared_command_is_ignored(docs_root, caplog):
    """A command file must declare the command its file name spells."""
    _write(
        docs_root,
        "xvg_show.json",
        {"guide": _guide(), "params": {"legends": _legends_generic()}},
    )

    with caplog.at_level(logging.WARNING, logger=docs.__name__):
        docs.reload()
        assert docs.resolve_param("xvg_show", "legends") is None
        assert docs.command_guide("xvg_show") is None

    assert "xvg_show.json" in caplog.text
    assert "file name" in caplog.text


def test_command_name_must_match_the_file_name(docs_root, caplog):
    """A mismatched declaration is ignored as a whole, never rebound."""
    _write(
        docs_root,
        "xvg_show.json",
        _command("xvg_compare", {"legends": _legends_generic()}, _guide()),
    )

    with caplog.at_level(logging.WARNING, logger=docs.__name__):
        docs.reload()
        assert docs.resolve_param("xvg_show", "legends") is None
        assert docs.resolve_param("xvg_compare", "legends") is None
        assert docs.command_guide("xvg_show") is None
        assert docs.command_guide("xvg_compare") is None

    assert "xvg_show.json" in caplog.text
    assert "xvg_compare" in caplog.text


# --------------------------------------------------------------------------- #
# Guides and cache
# --------------------------------------------------------------------------- #


def test_guides_are_loaded_per_command(docs_root):
    """``command_guide`` returns one guide, ``command_guides`` returns them all."""
    guide = _guide()
    _write(docs_root, "xvg_show.json", _command("xvg_show", None, guide))
    _write(docs_root, "xpm_show.json", _command("xpm_show", None, {
        "what": _text("Show a matrix", "绘制矩阵"),
        "when": _text("When an xpm exists", "存在 xpm 时"),
        "needs": _text("One .xpm file", "一个 .xpm 文件"),
    }))

    assert docs.command_guide("xvg_show") == guide
    assert docs.command_guide("xvg_compare") is None
    assert set(docs.command_guides()) == {"xvg_show", "xpm_show"}


def test_guide_fields_are_validated_independently(docs_root):
    """One malformed guide field is dropped, the other two still render."""
    _write(
        docs_root,
        "xvg_show.json",
        _command(
            "xvg_show",
            {"legends": _legends_generic()},
            {
                "what": _text("Show curves", "画曲线"),
                "when": {"en": "missing Chinese"},
                "needs": _text("An xvg file", "一个 xvg 文件"),
            },
        ),
    )

    guide = docs.command_guide("xvg_show")

    assert guide == {
        "what": _text("Show curves", "画曲线"),
        "needs": _text("An xvg file", "一个 xvg 文件"),
    }
    # A bad guide field does not take the parameter docs down with it.
    assert docs.resolve_param("xvg_show", "legends") is not None


def test_reload_picks_up_new_files(docs_root):
    """The cache is per call sequence: only ``reload`` sees a later file."""
    assert docs.resolve_param("xvg_show", "legends") is None

    _write(docs_root, "params-common.json", _generic({"legends": _legends_generic()}))

    assert docs.resolve_param("xvg_show", "legends") is None

    docs.reload()

    assert docs.resolve_param("xvg_show", "legends") == _legends_generic()


def test_missing_docs_directory_is_not_an_error(tmp_path, monkeypatch):
    """A directory that does not exist behaves like an empty docs tree."""
    missing = tmp_path / "docs-not-written"
    monkeypatch.setattr(docs, "DOCS_DIR", missing)
    docs.reload()

    assert docs.resolve_param("xvg_show", "legends") is None
    assert docs.command_guide("xvg_show") is None
    assert docs.command_guides() == {}


# --------------------------------------------------------------------------- #
# Route: a temporary docs tree reaches the page
# --------------------------------------------------------------------------- #


def test_page_renders_bilingual_structured_tip(docs_root, tmp_path):
    """With a temporary docs tree, the field card carries both languages."""
    generic = _legends_generic()
    del generic["blank"]
    _write(docs_root, "params-common.json", _generic({"legends": generic}))
    override = {
        "effect": _text("Command effect", "命令效果"),
        "relates": [
            {"param": "xlabel", "note": _text("Name the x axis", "给 x 轴命名")}
        ],
        "pitfall": _text("Labels may overlap", "标签可能重叠"),
    }
    _write(
        docs_root,
        "xvg_show.json",
        _command("xvg_show", {"legends": override}, _guide()),
    )

    html = _page(tmp_path, "/?command=xvg_show")
    tip = _param_tip(html, "legends")
    text = _visible_text(tip)

    assert "What / 是什么" in text
    assert "Legend entries shown on the plot" in text
    assert "图中显示的图例文字" in text
    assert "Fill / 怎么填" in text
    assert "One label per curve" in text
    assert "每条曲线一个标签" in text
    assert "Effect / 效果" in text
    assert "Command effect" in text
    assert "命令效果" in text
    assert "Related / 相关" in text
    assert "→ -x / xlabel：Name the x axis" in text
    assert "→ -x / xlabel：给 x 轴命名" in text
    assert "Warning / 注意" in text
    assert "Labels may overlap" in text
    assert "标签可能重叠" in text
    assert "Blank / 留空" not in text
    assert "param-tip-en" in tip
    assert 'class="doc-zh"' in tip
    assert re.search(
        r'<span class="doc-zh"[^>]*>图中显示的图例文字</span>', tip
    ), tip


def test_undocumented_parameter_keeps_the_old_help_tip(docs_root, tmp_path):
    """A parameter without a document falls back to flags, help and default."""
    _write(docs_root, "params-common.json", _generic({"legends": _legends_generic()}))
    _write(docs_root, "xvg_show.json", _command("xvg_show", None, _guide()))

    html = _page(tmp_path, "/?command=xvg_show")
    tip = _param_tip(html, "begin")

    assert "param-tip-help" in tip
    assert "specify the index for beginning" in tip
    assert "What / 是什么" not in tip


def test_page_injects_the_command_guides_json(docs_root, tmp_path):
    """The guide block is valid JSON and carries the current command's guide."""
    _write(docs_root, "xvg_show.json", _command("xvg_show", None, _guide()))

    html = _page(tmp_path, "/?command=xvg_show")
    match = re.search(
        r'<script type="application/json" id="commandGuides">(.*?)</script>',
        html,
        re.S,
    )

    assert match is not None
    guides = json.loads(match.group(1))
    assert guides["xvg_show"] == _guide()


# --------------------------------------------------------------------------- #
# Real content
# --------------------------------------------------------------------------- #


def _real_command_files():
    """The command files actually written under ``data/docs``."""
    if not REAL_DOCS_DIR.is_dir():
        return []
    return [
        path
        for path in REAL_DOCS_DIR.glob("*.json")
        if not path.name.startswith(docs.GENERIC_PREFIX)
    ]


def test_real_docs_cover_every_figure_command(monkeypatch):
    """Every command and every one of its parameters has bilingual docs.

    ``plain`` is checked for every parameter of the command spec, hidden ones
    included, because the task requires the whole schema to be documented even
    though ``input`` has no field of its own in the panel.
    """
    if not _real_command_files():
        pytest.skip("docs not written yet")

    monkeypatch.setattr(docs, "DOCS_DIR", REAL_DOCS_DIR)
    docs.reload()

    for command in sorted(core.FIGURE_COMMANDS):
        guide = docs.command_guide(command)
        assert guide is not None, f"{command}: missing guide"
        for field in docs.GUIDE_FIELDS:
            text = guide.get(field)
            assert text, f"{command}: guide.{field} is missing"
            assert text["en"].strip(), f"{command}: guide.{field}.en is empty"
            assert text["zh"].strip(), f"{command}: guide.{field}.zh is empty"

        for param in core.COMMANDS[command].params:
            document = docs.resolve_param(command, param.name)
            assert document is not None, f"{command}: {param.name} has no docs"
            for language in ("en", "zh"):
                assert document["plain"][language].strip(), (
                    f"{command}: {param.name}.plain.{language} is empty"
                )


def test_real_xvg_show_page_shows_bilingual_tips(monkeypatch, tmp_path):
    """The shipped docs reach the page; skip while ``xvg_show.json`` is absent."""
    command_file = REAL_DOCS_DIR / "xvg_show.json"
    if not command_file.is_file():
        pytest.skip("docs not written yet")

    monkeypatch.setattr(docs, "DOCS_DIR", REAL_DOCS_DIR)
    docs.reload()

    spec = core.COMMANDS["xvg_show"]
    visible, advanced = app_module._param_layout(spec)
    documented = [
        (param.name, docs.resolve_param("xvg_show", param.name))
        for param in (*visible, *advanced)
    ]
    documented = [(name, document) for name, document in documented if document]
    assert documented, "xvg_show.json defines no parameter documentation"

    html = _page(tmp_path, "/?command=xvg_show")

    for name, document in documented:
        tip = _param_tip(html, name)
        assert str(escape(document["plain"]["en"])) in tip, (
            f"{name}: English plain text missing from the page"
        )
        assert str(escape(document["plain"]["zh"])) in tip, (
            f"{name}: Chinese plain text missing from the page"
        )


# --------------------------------------------------------------------------- #
# Real content: the plain commands
# --------------------------------------------------------------------------- #

PLAIN_COMMANDS = (
    "xpm2csv",
    "xpm2dat",
    "xvg_ave",
    "xvg_combine",
    "xvg_energy_compute",
    "xpm_diff",
    "xpm_merge",
    "ndx_show",
    "find_center",
    "dssp",
    "dccm_ascii",
    "ndx_add",
    "ndx_split",
    "mdp_gen",
    "show_style",
)
_CJK = re.compile(r"[\u4e00-\u9fff]")
MAX_DOC_CHARS = 200


def _real_docs_loaded(monkeypatch):
    """Point the loader at the shipped tree (``docs.reload`` drops its cache)."""
    monkeypatch.setattr(docs, "DOCS_DIR", REAL_DOCS_DIR)
    docs.reload()


def test_real_docs_cover_every_plain_command(monkeypatch):
    """Every plain pilot has its what / when / needs guide and all params."""
    if not _real_command_files():
        pytest.skip("docs not written yet")
    _real_docs_loaded(monkeypatch)

    for command in PLAIN_COMMANDS:
        guide = docs.command_guide(command)
        assert guide is not None, f"{command}: missing guide"
        for field in docs.GUIDE_FIELDS:
            text = guide.get(field)
            assert text, f"{command}: guide.{field} is missing"
            assert text["en"].strip(), f"{command}: guide.{field}.en"
            assert text["zh"].strip(), f"{command}: guide.{field}.zh"

        for param in core.COMMANDS[command].params:
            document = docs.resolve_param(command, param.name)
            assert document is not None, f"{command}: {param.name} has no docs"
            assert document["plain"]["en"].strip(), (command, param.name)
            assert document["plain"]["zh"].strip(), (command, param.name)


def test_the_new_generic_parameter_file_documents_output(monkeypatch):
    """``params-plain.json`` supplies the shared ``-o`` entry of the pilots."""
    _real_docs_loaded(monkeypatch)

    document = docs.resolve_param("xvg_ave", "output")
    assert document is not None
    assert {"en", "zh"} == set(document["plain"])
    assert document["plain"]["en"] != ""


def test_the_real_docs_are_short_and_bilingual(monkeypatch):
    """Every shipped string is at most 200 chars: en ASCII, zh with Chinese."""
    if not _real_command_files():
        pytest.skip("docs not written yet")
    _real_docs_loaded(monkeypatch)

    for command in PLAIN_COMMANDS:
        guide = docs.command_guide(command) or {}
        for field in docs.GUIDE_FIELDS:
            _check_doc_text(guide.get(field), f"{command}.guide.{field}")
        for param in core.COMMANDS[command].params:
            document = docs.resolve_param(command, param.name) or {}
            for field, text in document.items():
                if field == "relates":
                    continue
                _check_doc_text(text, f"{command}.{param.name}.{field}")

    generic = docs.resolve_param("xvg_ave", "output")
    for field, text in generic.items():
        if field == "relates":
            continue
        _check_doc_text(text, f"params-plain.output.{field}")


def test_a_plain_command_page_shows_its_bilingual_tips(monkeypatch, tmp_path):
    """The shipped guide and parameter text reach the rendered page."""
    command_file = REAL_DOCS_DIR / "mdp_gen.json"
    if not command_file.is_file():
        pytest.skip("docs not written yet")
    _real_docs_loaded(monkeypatch)

    html = _page(tmp_path, "/?command=mdp_gen")
    tip = _param_tip(html, "output")
    text = _visible_text(tip)
    document = docs.resolve_param("mdp_gen", "output")

    assert str(escape(document["plain"]["en"])) in text
    assert str(escape(document["plain"]["zh"])) in text


def _check_doc_text(text, label):
    """One bilingual field: both non empty, short, and in the right language."""
    assert isinstance(text, dict), label
    en = text.get("en", "")
    zh = text.get("zh", "")
    assert len(en) <= MAX_DOC_CHARS, (label, len(en))
    assert len(zh) <= MAX_DOC_CHARS, (label, len(zh))
    assert not _CJK.search(en), (label, en)
    assert _CJK.search(zh), (label, zh)


# --------------------------------------------------------------------------- #
# Real content: the Phase 3B plain commands
# --------------------------------------------------------------------------- #


def test_the_engine_parameter_is_documented(monkeypatch):
    """``params-plain.json`` explains the new engine choice of show_style."""
    _real_docs_loaded(monkeypatch)

    document = docs.resolve_param("show_style", "engine")
    assert document is not None
    assert "plotly" in document["accepts"]["en"]
    assert "matplotlib" in document["accepts"]["en"]
    _check_doc_text(document["plain"], "params-plain.engine.plain")


def test_show_style_documents_its_output_as_a_bundled_sheet(monkeypatch):
    """The command override refines the generic -o text for show_style."""
    _real_docs_loaded(monkeypatch)

    document = docs.resolve_param("show_style", "output")
    assert document is not None
    assert "style sheet" in document["plain"]["en"]
    assert "DIT.mplstyle" in document["accepts"]["en"]
    assert "engine" in document["pitfall"]["en"]


def test_the_new_guides_state_their_file_counts(monkeypatch):
    """Two xpm files, three energy xvg files: the guides say so up front."""
    _real_docs_loaded(monkeypatch)

    for command, word in (
        ("xpm_diff", "two"),
        ("xpm_merge", "two"),
        ("xvg_energy_compute", "three"),
    ):
        guide = docs.command_guide(command)
        assert guide is not None, command
        assert word in guide["needs"]["en"], command


# --------------------------------------------------------------------------- #
# Maths: the hint every free-text parameter carries
# --------------------------------------------------------------------------- #


def test_the_free_text_parameters_are_marked_as_maths():
    """A title, an axis label and a legend all reach the engine as mathtext."""
    for name in ("title", "xlabel", "ylabel", "zlabel", "legends"):
        assert docs.uses_math(name, figure=True), name
        assert docs.uses_math(name, figure=False), name


def test_a_figure_command_marks_its_label_list_as_maths():
    """``-al`` is a list of bar labels on a figure command such as ave_bar."""
    assert docs.uses_math("additional_list", figure=True)


def test_a_plain_command_does_not_mark_its_list_as_maths():
    """``ndx_add -al`` takes atom indices, so it is not a maths field."""
    assert not docs.uses_math("additional_list", figure=False)
    assert not docs.uses_math("input", figure=True)


def test_the_math_hint_is_bilingual_with_a_single_example():
    """One wording for every card: both languages, one subscript example."""
    hint = docs.MATH_HINT

    assert set(hint) == {"en", "zh"}
    assert "$x_1$" in hint["en"]
    assert "$x_1$" in hint["zh"]
    assert not _CJK.search(hint["en"])
    assert _CJK.search(hint["zh"])


def test_a_math_parameter_carries_the_hint_in_its_card(tmp_path, monkeypatch):
    """The hover card of ``-t`` explains that ``$…$`` turns text into maths."""
    _real_docs_loaded(monkeypatch)

    html = _page(tmp_path, "/?command=xvg_show")
    tip = _visible_text(_param_tip(html, "title"))

    assert "$x_1$" in tip
    assert "Math" in tip


def test_a_non_text_parameter_has_no_math_hint(tmp_path, monkeypatch):
    """``-l`` gets the hint, ``-b`` (begin) does not: it is not rendered text."""
    _real_docs_loaded(monkeypatch)

    html = _page(tmp_path, "/?command=xvg_show")

    assert "$x_1$" in _visible_text(_param_tip(html, "legends"))
    assert "$x_1$" not in _visible_text(_param_tip(html, "begin"))


def test_a_plain_command_never_shows_the_math_hint(tmp_path, monkeypatch):
    """``ndx_add`` writes text files, so nothing on that page carries maths."""
    _real_docs_loaded(monkeypatch)

    html = _page(tmp_path, "/?command=ndx_add")

    assert "$x_1$" not in _visible_text(_param_tip(html, "additional_list"))
