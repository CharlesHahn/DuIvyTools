"""Low-level terminal image output for the DuIvyTools ``term`` plot engine.

Three inline graphics protocols are supported:

* Kitty graphics, via :func:`encode_kitty`
* iTerm2 OSC 1337 inline images, via :func:`encode_iterm2`
* Sixel, via :func:`encode_sixel`

Protocol detection uses only read-only identity variables exported by the
terminal emulator itself.  It never performs an active escape-sequence query
and never reads stdin, because an unanswered query would block a CLI.  No
``DIT_*`` environment variable is involved.

Only the standard library is imported at module load time; matplotlib and
Pillow (a matplotlib dependency) are imported lazily when rasterizing and
encoding.  The encoders return the protocol byte string without a trailing
newline; :func:`render_terminal` is the only function that writes to stdout,
and it appends the final newline that keeps the image from covering the next
prompt.
"""

from __future__ import annotations

import base64
import io
import os
import shutil
import sys
import zlib
from collections.abc import Mapping

__all__ = [
    "TerminalImageError",
    "detect_terminal_protocol",
    "render_terminal",
    "encode_kitty",
    "encode_iterm2",
    "encode_sixel",
]


class TerminalImageError(RuntimeError):
    """Raised when an inline terminal image cannot be produced."""


_UNKNOWN_TERMINAL_MESSAGE = (
    "terminal graphics protocol not detected; "
    "use -eg matplotlib/plotly/plotext/gnuplot or -o to save a file"
)
_NOT_A_TTY_MESSAGE = (
    "standard output is not a terminal; "
    "use -eg matplotlib/plotly/plotext/gnuplot or -o to save a file"
)

# A conservative cell width.  Real terminals are usually 8-12 pixels wide, so
# limiting an image to columns * 8 keeps it from overflowing the right edge.
_CELL_WIDTH_PX = 8
_DEFAULT_TERMINAL_SIZE = (80, 24)

_KITTY_CHUNK_SIZE = 4096
_KITTY_IMAGE_ID = 1
_KITTY_PLACEMENT_ID = 1

# Well-known Sixel terminals that do not put "sixel" in TERM.
_SIXEL_TERM_NAMES = ("mlterm", "yaft", "foot", "contour")


def detect_terminal_protocol() -> str:
    """Return ``"kitty"``, ``"sixel"`` or ``"iterm2"`` for this terminal.

    Raises:
        TerminalImageError: if stdout is not a TTY or the terminal cannot be
            identified as supporting one of the three graphics protocols.
    """
    if not _stdout_is_a_tty():
        raise TerminalImageError(_NOT_A_TTY_MESSAGE)

    protocol = _protocol_from_environment(os.environ)
    if protocol is None:
        raise TerminalImageError(_UNKNOWN_TERMINAL_MESSAGE)
    return protocol


def render_terminal(figure, *, outfig: str | None = None) -> None:
    """Display a matplotlib *figure* inline in the current terminal.

    Args:
        figure: A matplotlib ``Figure``.  It is rasterized with the Agg canvas;
            no GUI window is opened.
        outfig: If non-empty, the figure is saved to this path (with
            ``bbox_inches="tight"``) before it is displayed.  Saving happens
            before protocol detection, so the file is produced even when the
            terminal cannot display the image.

    Raises:
        TerminalImageError: if no graphics protocol is available or if
            rasterizing, saving or writing the image fails.

    Only ``sys.stdout.buffer`` is written; no log text is emitted here.
    """
    if outfig:
        try:
            figure.savefig(outfig, bbox_inches="tight")
        except Exception as exc:
            raise TerminalImageError(
                f"failed to save figure to {outfig}: {exc}"
            ) from exc

    protocol = detect_terminal_protocol()
    stream = _stdout_binary_buffer()

    try:
        rgba, width, height = _figure_to_rgba(figure)
        columns, _lines = _terminal_size()
        max_width = max(1, columns * _CELL_WIDTH_PX)

        if protocol == "sixel":
            # encode_sixel flattens alpha on white and scales to max_columns
            # itself, which keeps transparent pixels from leaving dark fringes.
            payload = encode_sixel(rgba, width, height, max_columns=columns)
        else:
            target_width, target_height = _fit_to_width(
                width, height, max_width
            )
            if (target_width, target_height) != (width, height):
                rgba = _resize_rgba(
                    rgba, width, height, target_width, target_height
                )
                width, height = target_width, target_height

            if protocol == "kitty":
                payload = encode_kitty(rgba, width, height)
            else:
                png = _encode_png(_rgba_image(rgba, width, height))
                payload = encode_iterm2(png)
    except TerminalImageError:
        raise
    except Exception as exc:
        raise TerminalImageError(
            f"failed to prepare terminal image: {exc}"
        ) from exc

    try:
        stream.write(payload)
        stream.write(b"\n")
        stream.flush()
    except (BrokenPipeError, OSError, ValueError) as exc:
        raise TerminalImageError(f"failed to write terminal image: {exc}") from exc


def encode_kitty(
    rgba: bytes,
    width: int,
    height: int,
    *,
    columns: int | None = None,
    rows: int | None = None,
) -> bytes:
    """Encode raw RGBA pixels as a Kitty graphics APC sequence.

    The image is zlib-compressed and base64-encoded in chunks of 4096
    characters, transmitted with ``a=t`` and then placed at the cursor with
    ``a=p``.  Image id and placement id are fixed small integers so repeated
    renders replace their predecessor instead of accumulating images.

    ``columns``/``rows`` set the display size in terminal cells.  When neither
    is given, no ``c``/``r`` key is emitted and Kitty uses the image's native
    pixel size.  If only one is given, Kitty derives the other from the aspect
    ratio.

    The returned bytes form the complete sequence but do not include a
    trailing newline.
    """
    _check_rgba(rgba, width, height)
    if columns is not None and columns <= 0:
        raise TerminalImageError("columns must be a positive integer")
    if rows is not None and rows <= 0:
        raise TerminalImageError("rows must be a positive integer")

    payload = base64.b64encode(zlib.compress(rgba)).decode("ascii")
    chunks = [
        payload[start : start + _KITTY_CHUNK_SIZE]
        for start in range(0, len(payload), _KITTY_CHUNK_SIZE)
    ]

    first_control = (
        f"a=t,f=32,s={width},v={height},o=z,"
        f"i={_KITTY_IMAGE_ID},q=2"
    )

    sequence = []
    for index, chunk in enumerate(chunks):
        more = index < len(chunks) - 1
        if index == 0:
            control = f"{first_control},m={1 if more else 0}"
        else:
            control = f"m={1 if more else 0}"
        sequence.append(
            b"\x1b_G"
            + control.encode("ascii")
            + b";"
            + chunk.encode("ascii")
            + b"\x1b\\"
        )

    placement = f"a=p,i={_KITTY_IMAGE_ID},p={_KITTY_PLACEMENT_ID}"
    if columns is not None:
        placement += f",c={columns}"
    if rows is not None:
        placement += f",r={rows}"
    placement += ",q=2"
    sequence.append(b"\x1b_G" + placement.encode("ascii") + b"\x1b\\")
    return b"".join(sequence)


def encode_iterm2(png: bytes, *, name: str = "DIT figure") -> bytes:
    """Encode PNG bytes as an iTerm2 OSC 1337 inline-image sequence.

    The file name is base64-encoded as required by the protocol, so spaces and
    semicolons cannot break the control string.  The returned bytes end with
    BEL and do not include a trailing newline.
    """
    if not png:
        raise TerminalImageError("PNG payload is empty")

    encoded_name = base64.b64encode(name.encode("utf-8")).decode("ascii")
    encoded_png = base64.b64encode(png).decode("ascii")
    header = (
        f"\x1b]1337;File=inline=1;size={len(png)};"
        f"name={encoded_name}:"
    )
    return header.encode("ascii") + encoded_png.encode("ascii") + b"\x07"


def encode_sixel(
    rgba: bytes,
    width: int,
    height: int,
    *,
    max_columns: int | None = None,
) -> bytes:
    """Encode raw RGBA pixels as a complete Sixel DCS sequence.

    Alpha is composited onto white so transparent matplotlib backgrounds do not
    leave dark fringes, then the image is quantized to at most 256 colours.
    Runs of identical sixel characters are emitted with the ``!`` repeat
    introducer to keep the control sequence compact.

    ``max_columns`` limits the image to ``max_columns * 8`` pixels wide, with
    the height scaled proportionally.  The returned bytes end with the DCS
    string terminator and do not include a trailing newline.
    """
    _check_rgba(rgba, width, height)
    if max_columns is not None and max_columns <= 0:
        raise TerminalImageError("max_columns must be a positive integer")

    image = _composite_on_white(_rgba_image(rgba, width, height))
    if max_columns is not None:
        max_width = max_columns * _CELL_WIDTH_PX
        if image.width > max_width:
            scaled_height = max(1, round(image.height * max_width / image.width))
            image = image.resize((max_width, scaled_height), _lanczos())

    quantized = _quantize(image)
    palette = quantized.getpalette() or []
    palette += [0] * (768 - len(palette))
    indices = quantized.tobytes()
    image_width, image_height = quantized.size

    sequence = [b"\x1bP0;1;q", f'"1;1;{image_width};{image_height}'.encode("ascii")]
    for color_index in sorted(set(indices)):
        red, green, blue = palette[color_index * 3 : color_index * 3 + 3]
        sequence.append(
            (
                f"#{color_index};2;{_sixel_channel(red)};"
                f"{_sixel_channel(green)};{_sixel_channel(blue)}"
            ).encode("ascii")
        )

    for top in range(0, image_height, 6):
        sequence.extend(
            _sixel_band(indices, image_width, image_height, top)
        )
        if top + 6 < image_height:
            sequence.append(b"-")

    return b"".join(sequence) + b"\x1b\\"


# ---------------------------------------------------------------------------
# Detection helpers
# ---------------------------------------------------------------------------


def _stdout_is_a_tty() -> bool:
    try:
        return bool(sys.stdout.isatty())
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def _protocol_from_environment(environ: Mapping[str, str]) -> str | None:
    term = environ.get("TERM", "").strip().lower()
    term_program = environ.get("TERM_PROGRAM", "").strip().lower()
    lc_terminal = environ.get("LC_TERMINAL", "").strip().lower()

    # iTerm2 is checked first: some terminals can forward both identities.
    # Warp reports TERM_PROGRAM=WarpTerminal and uses the iTerm2 protocol.
    if (
        term_program in {"iterm.app", "warp", "warpterminal"}
        or lc_terminal == "iterm2"
    ):
        return "iterm2"

    # WezTerm and Ghostty both implement the Kitty graphics protocol.
    if (
        term == "xterm-kitty"
        or environ.get("KITTY_WINDOW_ID")
        or term_program == "wezterm"
        or term == "xterm-ghostty"
        or term_program == "ghostty"
    ):
        return "kitty"

    # Windows Terminal exposes WT_SESSION; it has basic Sixel support.
    if environ.get("WT_SESSION") or "sixel" in term:
        return "sixel"

    if any(
        term == name or term.startswith(f"{name}-")
        for name in _SIXEL_TERM_NAMES
    ):
        return "sixel"

    return None


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------


def _stdout_binary_buffer():
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:
        raise TerminalImageError(
            "standard output has no binary buffer; cannot render terminal images"
        )
    return stream


def _terminal_size() -> tuple[int, int]:
    size = shutil.get_terminal_size(fallback=_DEFAULT_TERMINAL_SIZE)
    return max(1, int(size.columns)), max(1, int(size.lines))


def _fit_to_width(width: int, height: int, max_width: int) -> tuple[int, int]:
    if width <= max_width:
        return width, height
    scaled_height = max(1, round(height * max_width / width))
    return max_width, scaled_height


def _figure_to_rgba(figure) -> tuple[bytes, int, int]:
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        canvas = getattr(figure, "canvas", None)
        if not isinstance(canvas, FigureCanvasAgg):
            canvas = FigureCanvasAgg(figure)
        canvas.draw()
        width, height = (
            int(value) for value in canvas.get_width_height()
        )
        rgba = bytes(canvas.buffer_rgba())
        _check_rgba(rgba, width, height)
        return rgba, width, height
    except TerminalImageError:
        raise
    except Exception as exc:
        raise TerminalImageError(f"failed to rasterize figure: {exc}") from exc


def _check_rgba(rgba: bytes, width: int, height: int) -> None:
    if width <= 0 or height <= 0:
        raise TerminalImageError("image width and height must be positive")
    expected = width * height * 4
    if len(rgba) != expected:
        raise TerminalImageError(
            f"RGBA buffer has {len(rgba)} bytes, expected {expected} "
            f"for {width}x{height}"
        )


def _resize_rgba(
    rgba: bytes,
    width: int,
    height: int,
    new_width: int,
    new_height: int,
) -> bytes:
    image = _rgba_image(rgba, width, height)
    return image.resize((new_width, new_height), _lanczos()).tobytes()


def _rgba_image(rgba: bytes, width: int, height: int):
    from PIL import Image

    return Image.frombytes("RGBA", (width, height), rgba)


def _composite_on_white(image):
    from PIL import Image

    background = Image.new("RGB", image.size, (255, 255, 255))
    background.paste(image, mask=image.getchannel("A"))
    return background


def _encode_png(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _lanczos():
    from PIL import Image

    resampling = getattr(Image, "Resampling", Image)
    return resampling.LANCZOS


def _quantize(image):
    from PIL import Image

    options = {"colors": 256}
    dither = getattr(Image, "Dither", None)
    if dither is not None:
        options["dither"] = dither.NONE
    return image.quantize(**options)


# ---------------------------------------------------------------------------
# Sixel helpers
# ---------------------------------------------------------------------------


def _sixel_channel(value: int) -> int:
    """Convert an 8-bit RGB channel to the 0-100 percentage Sixel expects."""
    return (value * 100 + 127) // 255


def _sixel_band(
    indices: bytes,
    width: int,
    height: int,
    top: int,
) -> list[bytes]:
    """Encode one Sixel band (six pixel rows) as colour layers."""
    rows = [
        indices[y * width : (y + 1) * width]
        for y in range(top, min(top + 6, height))
    ]

    layers: dict[int, bytearray] = {}
    for x, column in enumerate(zip(*rows)):
        masks: dict[int, int] = {}
        for offset, color_index in enumerate(column):
            masks[color_index] = masks.get(color_index, 0) | (1 << offset)
        for color_index, mask in masks.items():
            layer = layers.get(color_index)
            if layer is None:
                layer = bytearray(b"?" * width)
                layers[color_index] = layer
            layer[x] = 0x3F + mask

    band = []
    for color_index in sorted(layers):
        band.append(f"#{color_index}".encode("ascii"))
        band.append(_sixel_run_length_encode(bytes(layers[color_index])))
        band.append(b"$")
    return band


def _sixel_run_length_encode(data: bytes) -> bytes:
    """Apply the Sixel ``!<count><char>`` repeat notation where worthwhile."""
    encoded = bytearray()
    start = 0
    length = len(data)
    while start < length:
        end = start + 1
        while end < length and data[end] == data[start]:
            end += 1
        count = end - start
        if count >= 4:
            encoded += f"!{count}".encode("ascii")
            encoded.append(data[start])
        else:
            encoded += data[start:end]
        start = end
    return bytes(encoded)
