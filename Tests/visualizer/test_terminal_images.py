"""Protocol-level tests for ``Visualizer/terminal_images.py``.

These tests exercise the encoder byte streams and the environment-based
detection rules.  They never render to a real terminal: ``sys.stdout`` is
replaced by an in-memory fake and the terminal size is pinned.
"""

import base64
import io
import os
import random
import re
import sys
import zlib

import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

# Ensure source path is in sys.path
SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

import Visualizer.terminal_images as terminal_images
from Visualizer.terminal_images import (
    TerminalImageError,
    detect_terminal_protocol,
    encode_iterm2,
    encode_kitty,
    encode_sixel,
    render_terminal,
)

# Read-only identity variables used by detection.
_TERMINAL_ENV_VARS = (
    "TERM",
    "TERM_PROGRAM",
    "LC_TERMINAL",
    "KITTY_WINDOW_ID",
    "WT_SESSION",
)
_KITTY_CHUNK_RE = re.compile(rb"\x1b_G([^;]*);([^\x1b]*)\x1b\\")
_KITTY_PLACEMENT_RE = re.compile(rb"\x1b_Ga=p([^\x1b]*)\x1b\\")


class _FakeStdout:
    """In-memory stand-in for ``sys.stdout`` with a binary buffer."""

    def __init__(self, isatty=True):
        self.buffer = io.BytesIO()
        self.text_writes = []
        self._isatty = isatty

    def isatty(self):
        return self._isatty

    def write(self, text):
        self.text_writes.append(text)
        return len(text)

    def flush(self):
        pass


@pytest.fixture(autouse=True)
def clean_terminal_environment(monkeypatch):
    """Isolate detection from the developer's real terminal environment."""
    for name in _TERMINAL_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        terminal_images.shutil,
        "get_terminal_size",
        lambda fallback=(80, 24): os.terminal_size((80, 24)),
    )


def _fake_stdout(monkeypatch, isatty=True):
    """Install a fake stdout inside a test body.

    Pytest restores its capture stream after fixture setup, hence this cannot
    be done from a fixture.
    """
    fake = _FakeStdout(isatty=isatty)
    monkeypatch.setattr(sys, "stdout", fake)
    return fake


@pytest.fixture
def figure():
    """A real Agg-backed matplotlib figure; no GUI backend is opened."""
    fig = Figure(figsize=(2.0, 1.5), dpi=100)
    FigureCanvasAgg(fig)
    axes = fig.add_subplot(111)
    axes.plot([0, 1, 2], [0, 1, 4])
    axes.set_title("terminal image test")
    return fig


def _kitty_chunks(encoded):
    return _KITTY_CHUNK_RE.findall(encoded)


def _kitty_placement(encoded):
    matches = _KITTY_PLACEMENT_RE.findall(encoded)
    assert len(matches) == 1
    return matches[0]


# ============================================================================
# Detection
# ============================================================================


@pytest.mark.parametrize(
    ("variables", "expected"),
    [
        ({"TERM_PROGRAM": "iTerm.app"}, "iterm2"),
        ({"LC_TERMINAL": "iTerm2"}, "iterm2"),
        ({"TERM_PROGRAM": "WarpTerminal"}, "iterm2"),
        ({"TERM_PROGRAM": "warp"}, "iterm2"),
        ({"TERM": "xterm-kitty"}, "kitty"),
        ({"KITTY_WINDOW_ID": "1"}, "kitty"),
        ({"TERM_PROGRAM": "WezTerm"}, "kitty"),
        ({"TERM": "xterm-ghostty"}, "kitty"),
        ({"TERM_PROGRAM": "ghostty"}, "kitty"),
        ({"WT_SESSION": "abc"}, "sixel"),
        ({"TERM": "xterm-256color", "WT_SESSION": "abc"}, "sixel"),
        ({"TERM": "xterm-sixel"}, "sixel"),
        ({"TERM": "mlterm-256color"}, "sixel"),
        ({"TERM": "foot-extra"}, "sixel"),
    ],
)
def test_detect_terminal_protocol(monkeypatch, variables, expected):
    _fake_stdout(monkeypatch)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    assert detect_terminal_protocol() == expected


def test_detect_prefers_iterm2_identity(monkeypatch):
    _fake_stdout(monkeypatch)
    monkeypatch.setenv("TERM_PROGRAM", "iTerm.app")
    monkeypatch.setenv("KITTY_WINDOW_ID", "1")
    assert detect_terminal_protocol() == "iterm2"


def test_detect_unknown_terminal_raises(monkeypatch):
    _fake_stdout(monkeypatch)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("TERM_PROGRAM", "Apple_Terminal")
    with pytest.raises(TerminalImageError) as excinfo:
        detect_terminal_protocol()
    assert str(excinfo.value) == (
        "terminal graphics protocol not detected; "
        "use -eg matplotlib/plotly/plotext/gnuplot or -o to save a file"
    )


def test_detect_ignores_dit_environment(monkeypatch):
    _fake_stdout(monkeypatch)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("DIT_TERMINAL_IMAGE_PROTOCOL", "kitty")
    monkeypatch.setenv("DIT_TERM_PROTOCOL", "kitty")
    with pytest.raises(TerminalImageError):
        detect_terminal_protocol()


@pytest.mark.parametrize(
    "variables",
    [
        {"TERM_PROGRAM": "iTerm.app"},
        {"TERM": "xterm-kitty"},
        {"WT_SESSION": "abc"},
    ],
)
def test_detect_requires_a_tty(monkeypatch, variables):
    _fake_stdout(monkeypatch, isatty=False)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(TerminalImageError) as excinfo:
        detect_terminal_protocol()
    assert "not a terminal" in str(excinfo.value)
    assert "-eg matplotlib/plotly/plotext/gnuplot" in str(excinfo.value)


# ============================================================================
# Kitty
# ============================================================================


def test_encode_kitty_round_trips_chunked_rgba():
    width = height = 128
    rgba = random.Random(42).randbytes(width * height * 4)
    encoded = encode_kitty(rgba, width, height)

    assert encoded.startswith(b"\x1b_G")
    assert b"a=t" in encoded
    assert b"f=32" in encoded
    assert b"o=z" in encoded
    assert encoded.endswith(b"\x1b\\")

    chunks = _kitty_chunks(encoded)
    payload_length = len(base64.b64encode(zlib.compress(rgba)))
    assert len(chunks) == (payload_length + 4095) // 4096
    assert len(chunks) > 1
    assert all(len(payload) <= 4096 for _, payload in chunks)
    assert all(len(payload) == 4096 for _, payload in chunks[:-1])

    first_control = chunks[0][0]
    assert b"s=128" in first_control
    assert b"v=128" in first_control
    assert b"i=1" in first_control
    assert b"m=1" in first_control
    assert chunks[-1][0] == b"m=0"

    combined = b"".join(payload for _, payload in chunks)
    assert zlib.decompress(base64.b64decode(combined)) == rgba
    assert b"\x1b_Ga=p,i=1,p=1,q=2\x1b\\" in encoded


def test_encode_kitty_scaling_keys_are_placement_parameters():
    rgba = bytes([10, 20, 30, 255]) * 4

    native = encode_kitty(rgba, 2, 2)
    native_upload = _kitty_chunks(native)[0][0]
    native_placement = _kitty_placement(native)
    assert b"c=" not in native_upload
    assert b"r=" not in native_upload
    assert b"c=" not in native_placement
    assert b"r=" not in native_placement

    columns_only = encode_kitty(rgba, 2, 2, columns=7)
    columns_upload = _kitty_chunks(columns_only)[0][0]
    columns_placement = _kitty_placement(columns_only)
    assert b"c=" not in columns_upload
    assert b"r=" not in columns_upload
    assert b"c=7" in columns_placement
    assert b"r=" not in columns_placement

    both = encode_kitty(rgba, 2, 2, columns=7, rows=3)
    both_upload = _kitty_chunks(both)[0][0]
    both_placement = _kitty_placement(both)
    assert b"c=" not in both_upload
    assert b"r=" not in both_upload
    assert b"c=7" in both_placement
    assert b"r=3" in both_placement


@pytest.mark.parametrize("bad_size", [{"columns": 0}, {"rows": -1}])
def test_encode_kitty_rejects_nonpositive_cell_size(bad_size):
    with pytest.raises(TerminalImageError):
        encode_kitty(bytes(16), 2, 2, **bad_size)


def test_encode_kitty_rejects_wrong_buffer_size():
    with pytest.raises(TerminalImageError):
        encode_kitty(b"\x00" * 15, 2, 2)


# ============================================================================
# iTerm2
# ============================================================================


def test_encode_iterm2_wraps_png():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
    encoded = encode_iterm2(png)

    assert encoded.startswith(
        b"\x1b]1337;File=inline=1;size=16;name="
    )
    assert encoded.endswith(b"\x07")

    header, separator, payload = encoded.partition(b":")
    assert separator == b":"
    assert base64.b64decode(payload[:-1]) == png

    name_match = re.search(rb"name=([^;:]+)", header)
    assert name_match is not None
    assert base64.b64decode(name_match.group(1)) == b"DIT figure"


def test_encode_iterm2_base64_encodes_custom_name():
    encoded = encode_iterm2(b"png", name="my plot; 1")
    header, separator, _ = encoded.partition(b":")
    assert separator == b":"
    name_match = re.search(rb"name=([^;:]+)", header)
    assert name_match is not None
    encoded_name = name_match.group(1)
    assert b";" not in encoded_name
    assert b" " not in encoded_name
    assert base64.b64decode(encoded_name) == b"my plot; 1"


def test_encode_iterm2_rejects_empty_png():
    with pytest.raises(TerminalImageError):
        encode_iterm2(b"")


# ============================================================================
# Sixel
# ============================================================================


def test_encode_sixel_structure_and_palette():
    rgba = bytes(
        [
            255, 0, 0, 255,
            0, 255, 0, 255,
            0, 0, 255, 255,
            255, 255, 255, 255,
        ]
    )
    encoded = encode_sixel(rgba, 2, 2)

    assert encoded.startswith(b"\x1bP0;1;q")
    assert encoded.endswith(b"\x1b\\")
    assert not encoded[:-2].endswith(b"-")
    assert b'"1;1;2;2' in encoded
    assert re.search(rb"#\d+;2;\d+;\d+;\d+", encoded) is not None


def test_encode_sixel_small_rgba_with_alpha_does_not_crash():
    width = height = 4
    rgba = bytes(
        (x * 17 + y * 31 + channel * 7) % 256
        for y in range(height)
        for x in range(width)
        for channel in range(4)
    )
    encoded = encode_sixel(rgba, width, height)

    assert encoded.startswith(b"\x1bP0;1;q")
    assert encoded.endswith(b"\x1b\\")
    assert b'"1;1;4;4' in encoded
    assert re.search(rb"#\d+;2;", encoded) is not None


def test_encode_sixel_composites_transparency_on_white():
    encoded = encode_sixel(bytes(2 * 2 * 4), 2, 2)
    assert b";2;100;100;100" in encoded


def test_sixel_has_transparent_background_and_no_trailing_band():
    single = encode_sixel(bytes([255, 0, 0, 255]) * 4, 2, 2)
    assert single.startswith(b"\x1bP0;1;q")
    assert single.endswith(b"\x1b\\")
    assert not single[:-2].endswith(b"-")
    assert b"-" not in single[:-2]

    width, height = 2, 7
    multi = encode_sixel(
        bytes([10, 20, 30, 255]) * width * height, width, height
    )
    assert multi.startswith(b"\x1bP0;1;q")
    assert multi.endswith(b"\x1b\\")
    assert not multi[:-2].endswith(b"-")
    assert multi[:-2].count(b"-") == 1
    separator = multi[:-2].index(b"-")
    assert multi[separator - 1 : separator] == b"$"


def test_encode_sixel_scales_to_max_columns():
    width, height = 20, 10
    rgba = bytes([200, 100, 50, 255]) * (width * height)
    encoded = encode_sixel(rgba, width, height, max_columns=1)

    match = re.search(rb'"1;1;(\d+);(\d+)', encoded)
    assert match is not None
    assert (int(match.group(1)), int(match.group(2))) == (8, 4)

    unscaled = encode_sixel(rgba, width, height, max_columns=80)
    assert b'"1;1;20;10' in unscaled


@pytest.mark.parametrize("bad_columns", [0, -3])
def test_encode_sixel_rejects_nonpositive_max_columns(bad_columns):
    with pytest.raises(TerminalImageError):
        encode_sixel(bytes(16), 2, 2, max_columns=bad_columns)


def test_encode_sixel_rejects_wrong_buffer_size():
    with pytest.raises(TerminalImageError):
        encode_sixel(b"\x00" * 3, 2, 2)


# ============================================================================
# render_terminal
# ============================================================================


@pytest.mark.parametrize(
    ("protocol", "prefix", "suffix"),
    [
        ("kitty", b"\x1b_G", b"\x1b\\\n"),
        ("iterm2", b"\x1b]1337;File=inline=1", b"\x07\n"),
        ("sixel", b"\x1bP0;1;q", b"\x1b\\\n"),
    ],
)
def test_render_terminal_writes_protocol(
    monkeypatch, figure, protocol, prefix, suffix
):
    fake_stdout = _fake_stdout(monkeypatch)
    monkeypatch.setattr(
        terminal_images, "detect_terminal_protocol", lambda: protocol
    )
    render_terminal(figure)

    payload = fake_stdout.buffer.getvalue()
    assert payload.startswith(prefix)
    assert payload.endswith(suffix)
    assert payload.count(b"\n") == 1
    assert fake_stdout.text_writes == []


@pytest.mark.parametrize(
    ("protocol", "prefix"),
    [
        ("kitty", b"\x1b_G"),
        ("iterm2", b"\x1b]1337;File=inline=1"),
        ("sixel", b"\x1bP0;1;q"),
    ],
)
def test_render_terminal_saves_outfig_and_displays(
    monkeypatch, figure, tmp_path, protocol, prefix
):
    fake_stdout = _fake_stdout(monkeypatch)
    monkeypatch.setattr(
        terminal_images, "detect_terminal_protocol", lambda: protocol
    )
    outfig = tmp_path / "figure.png"
    render_terminal(figure, outfig=str(outfig))

    assert outfig.is_file()
    assert outfig.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert fake_stdout.buffer.getvalue().startswith(prefix)


def test_render_terminal_scales_kitty_to_terminal_width(
    monkeypatch, figure
):
    fake_stdout = _fake_stdout(monkeypatch)
    monkeypatch.setattr(
        terminal_images, "detect_terminal_protocol", lambda: "kitty"
    )
    monkeypatch.setattr(
        terminal_images.shutil,
        "get_terminal_size",
        lambda fallback=(80, 24): os.terminal_size((10, 24)),
    )
    render_terminal(figure)

    control = _kitty_chunks(fake_stdout.buffer.getvalue())[0][0]
    match = re.search(rb"s=(\d+),v=(\d+)", control)
    assert match is not None
    assert (int(match.group(1)), int(match.group(2))) == (80, 60)


def test_render_terminal_writes_nothing_when_detection_fails(
    monkeypatch, figure
):
    fake_stdout = _fake_stdout(monkeypatch)

    def fail_detection():
        raise TerminalImageError("no protocol")

    monkeypatch.setattr(
        terminal_images, "detect_terminal_protocol", fail_detection
    )
    with pytest.raises(TerminalImageError):
        render_terminal(figure)
    assert fake_stdout.buffer.getvalue() == b""


def test_render_terminal_saves_outfig_before_detection_failure(
    monkeypatch, figure, tmp_path
):
    fake_stdout = _fake_stdout(monkeypatch)

    def fail_detection():
        raise TerminalImageError("no protocol")

    monkeypatch.setattr(
        terminal_images, "detect_terminal_protocol", fail_detection
    )
    outfig = tmp_path / "figure.png"
    with pytest.raises(TerminalImageError):
        render_terminal(figure, outfig=str(outfig))

    assert outfig.is_file()
    assert outfig.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert fake_stdout.buffer.getvalue() == b""


def test_render_terminal_wraps_save_errors(
    monkeypatch, figure, tmp_path
):
    fake_stdout = _fake_stdout(monkeypatch)
    monkeypatch.setattr(
        terminal_images, "detect_terminal_protocol", lambda: "kitty"
    )
    outfig = tmp_path / "missing" / "figure.png"
    with pytest.raises(TerminalImageError, match="failed to save figure"):
        render_terminal(figure, outfig=str(outfig))
    assert fake_stdout.buffer.getvalue() == b""


def test_render_terminal_uses_detected_protocol(monkeypatch, figure):
    fake_stdout = _fake_stdout(monkeypatch)
    monkeypatch.setenv("TERM", "xterm-kitty")
    render_terminal(figure)
    assert fake_stdout.buffer.getvalue().startswith(b"\x1b_G")


def test_render_terminal_scales_sixel_to_terminal_width(
    monkeypatch, figure
):
    fake_stdout = _fake_stdout(monkeypatch)
    monkeypatch.setattr(
        terminal_images, "detect_terminal_protocol", lambda: "sixel"
    )
    monkeypatch.setattr(
        terminal_images.shutil,
        "get_terminal_size",
        lambda fallback=(80, 24): os.terminal_size((10, 24)),
    )
    render_terminal(figure)

    payload = fake_stdout.buffer.getvalue()
    match = re.search(rb'"1;1;(\d+);(\d+)', payload)
    assert match is not None
    assert (int(match.group(1)), int(match.group(2))) == (80, 60)


def test_render_terminal_scales_iterm2_png_to_terminal_width(
    monkeypatch, figure
):
    fake_stdout = _fake_stdout(monkeypatch)
    monkeypatch.setattr(
        terminal_images, "detect_terminal_protocol", lambda: "iterm2"
    )
    monkeypatch.setattr(
        terminal_images.shutil,
        "get_terminal_size",
        lambda fallback=(80, 24): os.terminal_size((10, 24)),
    )
    render_terminal(figure)

    payload = fake_stdout.buffer.getvalue()
    _, separator, body = payload.partition(b":")
    assert separator == b":"
    png = base64.b64decode(body[:-2])
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")) == (
        80,
        60,
    )
