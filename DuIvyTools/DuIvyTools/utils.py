"""
utils module is part of DuIvyTools. This module provides log parent class.

Written by DuIvy and provided to you by GPLv3 license.
"""

import argparse
import logging
import os
import sys
import time
from typing import Callable, List, Optional

from colorama import Back, Fore, Style

base = os.path.dirname(os.path.realpath(__file__))
if base not in sys.path:
    sys.path.insert(0, base)

import Trace


class DITError(SystemExit):
    """A command level failure.

    The message has already been logged by ``error()``; the exit status is the
    part callers need. ``SystemExit`` keeps the historical behaviour of stopping
    the process at once and keeps the existing ``pytest.raises(SystemExit)``
    assertions valid, while the code finally tells a script that the command
    failed.
    """

    def __init__(self, message: str = "", code: int = 1) -> None:
        super().__init__(code)
        self.message = message


class log(object):
    """log class, a logging system parent class, provied five functions for output debug, info, warning, error, and critical messages."""

    logging.basicConfig(
        level=logging.INFO,
        ## TODO the line number
        ## format="%(asctime)s-%(filename)s[line:%(lineno)d]\n%(message)s",
        format="%(message)s",
    )
    logger = logging.getLogger(__name__)

    def debug(self, msg):
        time_info = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        self.logger.debug(
            Fore.CYAN + Back.WHITE + f"{time_info}\nDebug -> {msg}" + Style.RESET_ALL
        )

    def info(self, msg):
        time_info = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        self.logger.info(Fore.GREEN + f"{time_info}\nInfo -> {msg}" + Style.RESET_ALL)

    def warn(self, msg):
        Trace.record_warning(msg)
        time_info = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        self.logger.warning(
            Fore.YELLOW + f"{time_info}\nWarning -> {msg}" + Style.RESET_ALL
        )

    def error(self, msg):
        Trace.record_error(msg)
        time_info = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        self.logger.error(
            Fore.WHITE + Back.RED + f"{time_info}\nError -> {msg}" + Style.RESET_ALL
        )
        raise DITError(msg)

    def usage_error(self, msg):
        """Report a command line usage error and exit with status 2."""
        Trace.record_error(msg)
        print(f"Error -> {msg}", file=sys.stderr)
        raise DITError(msg, 2)

    def critical(self, msg):
        time_info = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        self.logger.critical(
            Fore.WHITE + Back.RED + f"{time_info}\nCRITICAL -> {msg}" + Style.RESET_ALL
        )
        raise DITError(msg)


class Parameters(log):
    """A class to deal with and store user-input parameters"""

    def __init__(
        self, pre_dispatch: Optional[Callable[["Parameters"], None]] = None
    ) -> None:
        parser = argparse.ArgumentParser(
            prog="dit",
            description="DuIvyTools: A Simple MD Analysis Tool",
            allow_abbrev=False,
        )
        parser.add_argument("cmd", type=str, help="command of DIT to run")
        parser.add_argument(
            "-f", "--input", nargs="+", help="specify the input file or files"
        )
        parser.add_argument("-o", "--output", type=str, help="specify the output file")
        parser.add_argument(
            "-ns", "--noshow", action="store_true", help="not to show figure"
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="output statistics as strict JSON on stdout (only for xvg_ave and xvg_ave_bar)",
        )
        parser.add_argument(
            "-c",
            "--columns",
            nargs="+",
            help="select the column indexs for visualization or calculation, or input numerical list",
        )
        parser.add_argument(
            "-l", "--legends", nargs="+", help="specify the legends of figure or data"
        )
        parser.add_argument(
            "-b", "--begin", type=int, help="specify the index for beginning (include)"
        )
        parser.add_argument(
            "-e", "--end", type=int, help="specify the index for ending (not include)"
        )
        parser.add_argument(
            "-dt",
            "--dt",
            type=int,
            default=1,
            help="specify the index step, default to 1",
        )
        parser.add_argument(
            "-x", "--xlabel", type=str, help="specify the xlabel of figure or data"
        )
        parser.add_argument(
            "-y", "--ylabel", type=str, help="specify the ylabel of figure or data"
        )
        parser.add_argument(
            "-z", "--zlabel", type=str, help="specify the zlabel of figure or data"
        )
        parser.add_argument(
            "-t", "--title", type=str, help="specify the title of figure or data"
        )
        parser.add_argument(
            "-xmin", "--xmin", type=float, help="specify the X value limitation, x_min"
        )
        parser.add_argument(
            "-xmax", "--xmax", type=float, help="specify the X value limitation, x_max"
        )
        parser.add_argument(
            "-ymin", "--ymin", type=float, help="specify the Y value limitation, y_min"
        )
        parser.add_argument(
            "-ymax", "--ymax", type=float, help="specify the Y value limitation, y_max"
        )
        parser.add_argument(
            "-zmin", "--zmin", type=float, help="specify the Z value limitation, z_min"
        )
        parser.add_argument(
            "-zmax", "--zmax", type=float, help="specify the Z value limitation, z_max"
        )
        parser.add_argument(
            "--x_precision",
            type=int,
            help="specify the precision of X values for visualization",
        )
        parser.add_argument(
            "--y_precision",
            type=int,
            help="specify the precision of Y values for visualization",
        )
        parser.add_argument(
            "--z_precision",
            type=int,
            help="specify the precision of Z values for visualization",
        )
        parser.add_argument(
            "-xs",
            "--xshrink",
            type=float,
            default=1.0,
            help="modify X values by multipling xshrink, default to 1.0",
        )
        parser.add_argument(
            "-ys",
            "--yshrink",
            type=float,
            default=1.0,
            help="modify Y values by multipling yshrink, default to 1.0",
        )
        parser.add_argument(
            "-zs",
            "--zshrink",
            type=float,
            default=1.0,
            help="modify Z values by multipling zshrink, default to 1.0",
        )
        parser.add_argument(
            "-xp",
            "--xplus",
            type=float,
            default=0.0,
            help="modify X values by plusing xplus, default to 0.0",
        )
        parser.add_argument(
            "-yp",
            "--yplus",
            type=float,
            default=0.0,
            help="modify Y values by plusing yplus, default to 0.0",
        )
        parser.add_argument(
            "-zp",
            "--zplus",
            type=float,
            default=0.0,
            help="modify Z values by plusing zplus, default to 0.0",
        )
        parser.add_argument(
            "--x_numticks",
            type=int,
            help="specify the xtick number for visualization",
        )
        parser.add_argument(
            "--y_numticks",
            type=int,
            help="specify the ytick number for visualization",
        )
        parser.add_argument(
            "--z_numticks",
            type=int,
            help="specify the ztick number for visualization",
        )
        parser.add_argument(
            "-smv",
            "--showMV",
            type=str,
            nargs="?",
            const="origin",
            default="",
            choices=["", "CI", "SD", "SE", "origin"],
            help="whether to show moving averages of data, default is no; if -smv is set, the original data will be shown as background; 'CI' for showing the moving averages with confidence interval; 'SD' for showing the moving averages with standard deviation band; 'SE' for showing the moving averages with standard error band",
        )
        parser.add_argument(
            "-ws",
            "--windowsize",
            type=int,
            default=50,
            help="window size for moving average calculation, default to 50",
        )
        parser.add_argument(
            "-cf",
            "--confidence",
            type=float,
            default=0.95,
            help="confidence for confidence interval calculation, default to 0.95",
        )
        parser.add_argument("--alpha", type=float, help="the alpha of figure items")
        parser.add_argument("-csv", "--csv", type=str, help="store data into csv file")
        parser.add_argument(
            "-eg",
            "--engine",
            type=str,
            default="matplotlib",
            choices=["matplotlib", "term", "plotext", "plotly", "gnuplot"],
            help="specify the engine for plotting: 'matplotlib', 'term' (inline terminal image), 'plotext', 'plotly', 'gnuplot'",
        )
        parser.add_argument(
            "-cmap",
            "--colormap",
            help="specify the colormap applied for figures, available for 'matplotlib', 'term' and 'plotly' engine",
        )
        parser.add_argument(
            "--colorbar_location",
            type=str,
            default=None,
            choices=[None, "left", "top", "bottom", "right"],
            help="the location of colorbar, also determining the orientation of colorbar, ['left', 'top', 'bottom', 'right'], available for 'matplotlib'",
        )
        parser.add_argument(
            "--legend_location",
            type=str,
            default=None,
            choices=["inside", "outside"],
            help="the location of legend box, ['inside', 'outside'], available for 'matplotlib' and 'gnuplot'",
        )
        parser.add_argument(
            "--legend_ncol",
            type=int,
            default=1,
            help="the number of columns of legend, default to 1, available for 'matplotlib'",
        )
        parser.add_argument(
            "-m",
            "--mode",
            type=str,
            choices=[
                "withoutScatter",
                "pcolormesh",
                "3d",
                "contour",
                "AllAtoms",
                "pdf",
                "cdf",
            ],
            help="additional parameter: 'withoutScatter' will NOT show scatter plot for 'xvg_box_compare'; for 'xpm_show' command, 'imshow' is the default mode when '-m' is omitted and is not accepted as a '-m' value, while 'pcolormesh', '3d', 'contour' are accepted by '-m'; 'AllAtoms' were used for 'find_center' command; 'cdf' and 'pdf' are for 'xvg_show_distribution' command;",
        )
        parser.add_argument(
            "-al",
            "--additional_list",
            nargs="+",
            help="additional parameters. Used to set xtitles for 'xvg_ave_bar'",
        )
        parser.add_argument(
            "-ip",
            "--interpolation",
            type=str,
            default=None,
            help="specify the interpolation method, default to None",
        )
        parser.add_argument(
            "-ipf",
            "--interpolation_fold",
            type=int,
            default=10,
            help="specify the interpolation fold, default to 10",
        )

        args = parser.parse_args()
        self.__dict__ = args.__dict__
        self.provided_flags, self.flag_labels = self.__scan_option_tokens(parser)
        if pre_dispatch is not None:
            pre_dispatch(self)
        self.__check_convert()

    @staticmethod
    def __scan_option_tokens(parser) -> tuple:
        """Record which options the user actually typed, for the command check.

        ``argparse`` fills defaults into every namespace, so comparing values
        cannot tell "the user asked for this" from "this is the default". The
        tokens are resolved with the parser's own option rules so attached
        short-option values (``-c1``, ``-lfoo``) are recorded exactly when
        ``argparse`` reads them as options, while values such as ``-1`` are
        ignored.
        """
        label_of_dest = {}
        for action in parser._actions:
            if action.option_strings:
                label_of_dest[action.dest] = max(action.option_strings, key=len)
        provided = set()
        for token in sys.argv[1:]:
            if token == "--":
                break
            if not token.startswith("-") or token == "-":
                continue
            parsed = parser._parse_optional(token)
            if not parsed:
                continue
            if isinstance(parsed, list):
                if len(parsed) != 1:
                    continue
                action = parsed[0][0]
            else:
                action = parsed[0]
            if action is not None:
                provided.add(action.dest)
        return provided, label_of_dest

    def __parse_column(self, msg_line: str) -> List[int]:
        """parse column selections, generate List[int]"""
        lis: List[int] = []
        try:
            for msg in msg_line.strip(",").split(","):
                if msg.strip("-").count("-") == 2:
                    b, e = int(msg.split("-")[0]), int(msg.split("-")[1])
                    dt = int(msg.split("-")[2])
                    lis += [i for i in range(b, e, dt)]
                elif msg.strip("-").count("-") == 1:
                    b, e = int(msg.split("-")[0]), int(msg.split("-")[1])
                    lis += [i for i in range(b, e)]
                elif msg.strip("-").count("-") == 0:
                    lis.append(int(msg))
                else:
                    self.usage_error(
                        f"wrong in parsing {msg}. '1-10', '1-10-2', or '10' were supported for input"
                    )
        except ValueError as verr:
            self.usage_error(
                f"Error occured in parsing column selections, please input INTEGER ! \n {verr}"
            )
        except Exception as ex:
            self.usage_error(f"Error occured in parsing column selections. {ex}")
        return lis

    def __check_convert(self) -> None:
        """check part of parameters and deal with parameter format"""
        ## deal parameters
        if self.input is not None and "," in "".join(self.input):
            self.input = [fs.strip(",").split(",") for fs in self.input]
        column_select = []
        if self.columns is not None:
            for columns in self.columns:
                column_select.append(self.__parse_column(columns))
        self.columns = column_select
        if self.legends is not None and "," in "".join(self.legends):
            self.legends = [ls.strip(",").split(",") for ls in self.legends]
        ## check parameters
        if self.begin and self.begin < 0:
            self.warn(
                "parameter 'begin' should not be a minus, BE SURE for what you are doing"
            )
        if self.end and self.end < 0:
            self.warn(
                "parameter 'end' should not be a minus, BE SURE for what you are doing"
            )
        if self.dt and self.dt < 0:
            self.warn(
                "parameter 'dt' should not be a minus, BE SURE for what you are doing"
            )
        if self.x_precision and self.x_precision < 0:
            self.usage_error("parameter 'x_precision' should not be a minus")
        if self.y_precision and self.y_precision < 0:
            self.usage_error("parameter 'y_precision' should not be a minus")
        if self.z_precision and self.z_precision < 0:
            self.usage_error("parameter 'z_precision' should not be a minus")
