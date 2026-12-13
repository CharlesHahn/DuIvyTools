"""Which figure formats the installed matplotlib can write.

The list is probed from matplotlib at run time instead of being pinned in a
table, so the interface offers exactly what the user's installation can produce:
an older matplotlib shows fewer formats, a newer one shows more, and a missing
Pillow or TeX install drops out of the select instead of failing inside savefig.

Nothing else in the web layer imports matplotlib for this: the probe is cached on
first use, which is a page render, so a plain ``dit`` command never pays for it.
"""

from __future__ import annotations

import functools
import shutil

#: Probe results that are not a figure a person can open: raw bitmaps carry no
#: header, so neither a browser nor an image viewer can display them.
NOT_OPENABLE: frozenset[str] = frozenset({"raw", "rgba"})

#: The order the format select uses. A name the probe adds beyond this tuple is
#: appended alphabetically, so a new matplotlib build cannot reshuffle the list.
PREFERRED_ORDER: tuple[str, ...] = (
    "png", "svg", "webp", "jpg", "jpeg", "gif", "avif",
    "pdf", "eps", "ps", "svgz", "tif", "tiff",
)

#: The LaTeX engines matplotlib can compile a ``pgf`` figure with.
_TEX_ENGINES: tuple[str, ...] = ("xelatex", "lualatex", "pdflatex", "latex")


@functools.lru_cache(maxsize=1)
def supported_formats() -> tuple[str, ...]:
    """Ask the installed matplotlib which figure formats it can write.

    ``pgf`` is listed by every matplotlib build but is saved only when a TeX
    engine is installed, so it is offered only when one is on PATH.

    Returns:
        tuple[str, ...]: the writable formats in display order, or an empty
            tuple when matplotlib cannot be imported at all.
    """
    try:
        from matplotlib.figure import FigureCanvasBase

        found = set(FigureCanvasBase.get_supported_filetypes())
    except Exception:
        return ()
    found -= NOT_OPENABLE
    if "pgf" in found and not tex_engine():
        found.discard("pgf")
    ordered = [name for name in PREFERRED_ORDER if name in found]
    return tuple(ordered) + tuple(sorted(found - set(PREFERRED_ORDER)))


def tex_engine() -> str | None:
    """The LaTeX engine on PATH, or ``None`` when no TeX install was found."""
    for name in _TEX_ENGINES:
        found = shutil.which(name)
        if found:
            return found
    return None
