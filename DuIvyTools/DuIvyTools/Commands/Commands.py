"""
Commands module is part of DuIvyTools providing basic Commands class.

Written by DuIvy and provided to you by GPLv3 license.
"""

import os
import sys
import time
from typing import Any, Callable, List

base = os.path.dirname(os.path.realpath(os.path.join(__file__, "..")))
if base not in sys.path:
    sys.path.insert(0, base)

from utils import log
import Trace


def dispatch_visualizer(
    parm: Any,
    mapping: dict,
    kwargs: dict,
    on_error: Callable[[str], Any],
    error_message: str = "wrong selection of plot engine",
    finalize: bool = True,
) -> Any:
    """instantiate the Visualizer class mapped to parm.engine, then finalize it

    Args:
        parm: the parameters object providing engine, output and noshow
        mapping (dict): plot engine name to Visualizer class
        kwargs (dict): keyword arguments for the Visualizer class
        on_error (Callable[[str], Any]): callback reporting an unsupported engine.
            It must raise (current callers raise DITError/ValueError); a callback
            that returns cannot produce a Visualizer and triggers RuntimeError.
        error_message (str, optional): message passed to on_error. Defaults to "wrong selection of plot engine".
        finalize (bool, optional): whether to call final(output, noshow). Defaults to True.

    Returns:
        Any: the instantiated Visualizer

    Raises:
        RuntimeError: if on_error returns instead of raising for an unsupported engine.
    """
    visualizer = mapping.get(parm.engine)
    if visualizer is None:
        on_error(error_message)
        raise RuntimeError(
            "on_error must raise for an unsupported engine; returning leaves "
            "no Visualizer to instantiate"
        )
    figure = visualizer(**kwargs)
    if finalize:
        figure.final(parm.output, parm.noshow)
    return figure


class Command(log):
    """Command class was desiged as parent class for all commands"""

    def __init__(self) -> None:
        pass

    def sel_parm(self, *args) -> Any:
        """select the first parameters which is not None from *args, return the first item if all None

        Returns:
            Any: the first not None parm, or the first item if all None
        """
        if len(args) < 1:
            self.critical("wrong length of parameters selcetion")
        for item in args:
            if item is not None:
                return item
        else:
            return args[0]

    def get_parm(self, key: str) -> Any:
        """get parm from user input (self.parm) or data file (self.file), user input with higher priority

        Args:
            key (str): properties of class

        Returns:
            Any: value of class properties
        """
        value = self.parm.__dict__.get(key, None)
        if value is not None:
            return value
        value = self.file.__dict__.get(key, None)
        if value is not None:
            return value
        return None

    def deal_latex(
        self, ori: str, with_dollar: bool = True, ignore_slash: bool = False
    ) -> str:
        """deal with subscripts or superscripts inside strings

        Args:
            ori (str): the string to process
            with_dollar (bool, optional): add $ around result. Defaults to True.
            ignore_slash (bool, optional): ture \\ into / to avoid errors. Defaults to False.

        Returns:
            str: result string
        """
        ## deal with subscripts or superscripts
        latex_found_flag: bool = False
        res = ori[:]
        if "\\s" in res and "\\N" in res:
            res = res.replace("\\s", "_{")
            res = res.replace("\\N", "}")
            latex_found_flag = True
        if "\\S" in res and "\\N" in res:
            res = res.replace("\\S", "^{")
            res = res.replace("\\N", "}")
            latex_found_flag = True
        if "^" in res:
            latex_found_flag = True
        if with_dollar and res and latex_found_flag:
            res = f"${res}$"
        if ignore_slash:
            res = res.replace("\\", "/")
        return res

    def remove_latex(self, filetype: str = "XVG") -> None:
        """remove the super-/sub-scripts in data_heads, xlabel, and ylabel of xvg data files"""
        if self.parm.engine in ["matplotlib", "term", "plotly"]:
            if filetype == "XVG":
                self.file.data_heads = [
                    self.deal_latex(h) for h in self.file.data_heads
                ]
            elif filetype == "XPM":
                self.file.legend = self.deal_latex(self.file.legend)
            self.file.xlabel = self.deal_latex(self.file.xlabel)
            self.file.ylabel = self.deal_latex(self.file.ylabel)
        elif self.parm.engine == "gnuplot":
            if filetype == "XVG":
                self.file.data_heads = [
                    self.deal_latex(h, with_dollar=False) for h in self.file.data_heads
                ]
            elif filetype == "XPM":
                self.file.legend = self.deal_latex(self.file.legend, with_dollar=False)
            self.file.xlabel = self.deal_latex(self.file.xlabel, with_dollar=False)
            self.file.ylabel = self.deal_latex(self.file.ylabel, with_dollar=False)

    def remove_latex_msgs(self, msgs: List[str]) -> List[str]:
        """for a list, deal with super-/sub-scripts of each item

        Args:
            msgs (List[str]): the strings to process

        Returns:
            List[str]: the results
        """
        if self.parm.engine in ["matplotlib", "term", "plotly"]:
            msgs = [self.deal_latex(m, True, True) for m in msgs]
        elif self.parm.engine == "gnuplot":
            msgs = [self.deal_latex(m, False, True) for m in msgs]
        return msgs

    def check_output_exist(self, output: str) -> str:
        """check if the output file exists in current working directory. If true, add time stamp to its name

        Args:
            output (str): the output file name

        Returns:
            str: the fine output file name
        """
        original = output
        if Trace.paired_output_exists(output):
            time_info = time.strftime("%Y%m%d%H%M%S", time.localtime())
            new_output = Trace.unique_timestamped_output(output, time_info)
            self.warn(
                f"{output} is already in current directory, save to {new_output} for instead."
            )
            output = new_output
        Trace.register_output(output)
        Trace.note_requested_output(original, output)
        return output
