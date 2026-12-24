"""Terminal-image versions of the matplotlib visualizer classes.

The classes in this module reuse the drawing code of ``Visualizer_matplotlib``
and only replace the final display step: instead of calling ``plt.show()``,
``TerminalFinalMixin.final`` renders the figure inline through the Kitty,
iTerm2, or Sixel protocol layer in :mod:`Visualizer.terminal_images`.
"""

import os
import time

import matplotlib.pyplot as plt

import Trace

from Visualizer.terminal_images import TerminalImageError, render_terminal
from Visualizer.Visualizer_matplotlib import (
    BarMatplotlib,
    BoxMatplotlib,
    ContourMatplotlib,
    ImshowMatplotlib,
    LineMatplotlib,
    PcolormeshMatplotlib,
    RamachandranMatplotlib,
    ScatterMatplotlib,
    StackMatplotlib,
    ThreeDimensionMatplotlib,
    _resolve_savefig_path,
)

__all__ = [
    "TerminalFinalMixin",
    "LineTerminal",
    "ScatterTerminal",
    "StackTerminal",
    "BarTerminal",
    "BoxTerminal",
    "RamachandranTerminal",
    "ImshowTerminal",
    "PcolormeshTerminal",
    "ThreeDimensionTerminal",
    "ContourTerminal",
]


class TerminalFinalMixin:
    """Replace matplotlib's ``plt.show()`` with inline terminal rendering.

    ``outfig`` handling intentionally follows ``ParentMatplotlib.final``:
    an existing file is renamed with a timestamp and a warning is emitted.
    """

    def final(self, outfig: str, noshow: bool) -> None:
        """save and/or display the figure with the terminal image protocol

        Args:
            outfig (str): the user specified output figure name
            noshow (bool): True for not displaying the figure in the terminal
        """
        plt.tight_layout()
        if outfig is not None and outfig != "":
            original_outfig = outfig
            resolved_outfig = _resolve_savefig_path(outfig)
            display_outfig = original_outfig
            if Trace.output_exists(resolved_outfig):
                time_info = time.strftime("%Y%m%d%H%M%S", time.localtime())
                new_outfig, _ = Trace.unique_timestamped_output(
                    resolved_outfig, time_info
                )
                self.warn(
                    f"{resolved_outfig} is already in current directory, save to {new_outfig} for instead."
                )
                resolved_outfig = new_outfig
                display_outfig = new_outfig
            Trace.register_output(resolved_outfig)
            self.figure.savefig(resolved_outfig)
            self.info(f"save figure to {display_outfig} successfully")
        if not noshow:
            try:
                render_terminal(self.figure)
            except TerminalImageError as exc:
                self.error(str(exc))


class LineTerminal(TerminalFinalMixin, LineMatplotlib):
    """Terminal line plot."""


class ScatterTerminal(TerminalFinalMixin, ScatterMatplotlib):
    """Terminal scatter plot."""


class StackTerminal(TerminalFinalMixin, StackMatplotlib):
    """Terminal stack plot."""


class BarTerminal(TerminalFinalMixin, BarMatplotlib):
    """Terminal bar plot."""


class BoxTerminal(TerminalFinalMixin, BoxMatplotlib):
    """Terminal box plot."""


class RamachandranTerminal(TerminalFinalMixin, RamachandranMatplotlib):
    """Terminal Ramachandran plot.

    ``RamachandranMatplotlib`` saves and shows each of its four sub-figures
    from inside ``__init__`` rather than through ``final``.  Overriding
    ``show`` routes those calls to ``render_terminal`` so all four
    sub-figures are still emitted in order.
    """

    def show(self) -> None:
        try:
            render_terminal(self.figure)
        except TerminalImageError as exc:
            self.error(str(exc))


class ImshowTerminal(TerminalFinalMixin, ImshowMatplotlib):
    """Terminal heatmap (imshow)."""


class PcolormeshTerminal(TerminalFinalMixin, PcolormeshMatplotlib):
    """Terminal heatmap (pcolormesh)."""


class ThreeDimensionTerminal(TerminalFinalMixin, ThreeDimensionMatplotlib):
    """Terminal 3D surface plot."""


class ContourTerminal(TerminalFinalMixin, ContourMatplotlib):
    """Terminal contour plot."""
