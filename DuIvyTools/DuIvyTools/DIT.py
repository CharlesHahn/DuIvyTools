"""
DIT module is part of DuIvyTools. This module provides log parent class.

Written by DuIvy and provided to you by GPLv3 license.
"""

import importlib.util
import os
import sys
import inspect

base = os.path.dirname(os.path.realpath(__file__))
if base not in sys.path:
    sys.path.insert(0, base)

from Commands.otherCommands import *
from Commands.xpmCommands import *
from Commands.datCommands import *
from Commands.agrCommands import *
from Commands.xvgCommands import *
from cli_schema import COMMANDS, format_command_index, rejected_flags
from utils import Parameters, log
from version import __version__
import Trace as dit_trace

#: ``multipart`` is the import name of the ``python-multipart`` distribution:
#: Starlette parses the ``POST /api/upload`` body with it, and a missing package
#: would turn every drag and drop into a 500.
WEB_DEPENDENCIES = ("fastapi", "uvicorn", "jinja2", "multipart")
WEB_INSTALL_HINT = "please install: pip install DuIvyTools"


def _run_web(args):
    """Serve the local web interface (`dit web`) without building Parameters.

    The web dependencies ship with the main package now, so they are checked
    before the transport layer is imported: a broken install must read as an
    install hint, never as an ImportError traceback.
    """
    missing = [
        name for name in WEB_DEPENDENCIES if importlib.util.find_spec(name) is None
    ]
    if missing:
        print(f"Error -> {WEB_INSTALL_HINT}", file=sys.stderr)
        sys.exit(1)
    from web.app import serve

    serve(args)


def _run_skills(args):
    """Install the bundled agent skill (`dit skills`) without building Parameters."""
    from skills import main as skills_main

    return skills_main(args)


class DIT(log):
    """DIT class, show information and invoke commands"""

    def __init__(self) -> None:
        self.classes = dict(inspect.getmembers(sys.modules[__name__], inspect.isclass))
        self.cmds = list(COMMANDS)
        self.cmds_infos = format_command_index()
        self.welcome_info = (
            """
 *******           **                  **********               **        
/**////**         /**          **   **/////**///               /**        
/**    /** **   **/** **    **//** **     /**  ******   ****** /**  ******
/**    /**/**  /**/**/**   /** //***      /** **////** **////**/** **//// 
/**    /**/**  /**/**//** /**   /**       /**/**   /**/**   /**/**//***** 
/**    ** /**  /**/** //****    **        /**/**   /**/**   /**/** /////**
/*v__VERSION__  //******/**  //**    **         /**//****** //****** *** ******
///////    ////// //    //    //          //  //////   ////// /// ////// 

DuIvyTools is a simple analysis and visualization tool for MD result files written by 杜艾维 (https://github.com/CharlesHahn/DuIvyTools). 

DuIvyTools provides about 30 commands for visualization and processing of MD result files, including GROMACS .xvg/.xpm and cpptraj .dat/.agr. 

All commands are shown below: """
            + self.cmds_infos
            + """
Agent:
    skills : install the bundled agent skill into ./.agents/skills

You can type `dit <command> -h` for detailed help messages about each command, like: `dit xvg_show -h`. 

All possible parameters could be inspected by `dit -h` or `dit --help`.

Cite DuIvyTools by DOI at https://doi.org/10.5281/zenodo.6339993

Have a good day !
"""
        ).replace("__VERSION__", __version__)

    def run(self) -> None:
        """show help infos and invoke commands"""
        ## version: answered before Parameters, which has no --version option
        if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V"):
            if len(sys.argv) > 2:
                self.usage_error(
                    f"{sys.argv[1]} does not accept extra arguments: "
                    + " ".join(sys.argv[2:])
                )
            print(f"dit {__version__}")
            sys.exit()
        ## web interface: deliberately not part of self.cmds, which lists the
        ## about 30 command classes that Parameters can dispatch
        if len(sys.argv) > 1 and sys.argv[1] == "web":
            _run_web(sys.argv[2:])
            sys.exit()
        ## agent skill installation: also a special entry, not a Parameters command
        if len(sys.argv) > 1 and sys.argv[1] == "skills":
            sys.exit(_run_skills(sys.argv[2:]))
        ## help infos
        if len(sys.argv) == 1:
            print(self.welcome_info)
            sys.exit()
        if len(sys.argv) >= 3 and sys.argv[2] in ["-h", "--help", "help"]:
            if sys.argv[1] in self.cmds:
                print(f"====== command: {sys.argv[1]} ======")
                print(self.classes[sys.argv[1]].__doc__)
                sys.exit()
            if not sys.argv[1].startswith("-"):
                self.usage_error(
                    f"Wrong specification of command `{sys.argv[1]}`, type `dit` to see all possible commands"
                )

        ## try to run DIT
        cmd_name = sys.argv[1] if len(sys.argv) > 1 else ""
        with dit_trace.start(cmd_name, sys.argv[1:]) as trace:
            try:
                pre_dispatched = False

                def pre_dispatch(parm: Parameters) -> None:
                    nonlocal pre_dispatched
                    pre_dispatched = True
                    trace.command = parm.cmd
                    if parm.cmd not in self.cmds:
                        self.usage_error(
                            f"{parm.cmd} is not available. DIT supports commands as below: \n"
                            + self.cmds_infos
                        )
                    self.reject_unsupported_flags(parm)

                parm = Parameters(pre_dispatch=pre_dispatch)
                trace.command = parm.cmd
                if not pre_dispatched:
                    if parm.cmd not in self.cmds:
                        self.usage_error(
                            f"{parm.cmd} is not available. DIT supports commands as below: \n"
                            + self.cmds_infos
                        )
                    self.reject_unsupported_flags(parm)
                dit_trace.set_inputs(parm.input)
                dit_trace.set_requested(parm.output, getattr(parm, "csv", None))
                cmd = self.classes.get(parm.cmd, None)
                cmd = cmd(parm)
                cmd()
            except SystemExit as exc:
                code = exc.code
                if code is None:
                    code = 0
                elif not isinstance(code, int):
                    code = 1
                trace.exit_code = code
                if code != 0:
                    trace.record_exception(exc)
                raise
            except BaseException as exc:
                trace.exit_code = 1
                trace.record_exception(exc)
                raise
            else:
                trace.exit_code = 0
            finally:
                trace.finalize()

    def reject_unsupported_flags(self, parm: Parameters) -> None:
        """Refuse options the chosen command never reads.

        ``Parameters`` accepts every option for every command, so before this
        check a typo such as ``xvg_show -c 1`` produced a figure of all columns
        and a success status. A wrong invocation is a usage error: report the
        offending names and leave with status 2, the status ``argparse`` itself
        uses.
        """
        rejected = rejected_flags(parm.cmd, parm.provided_flags)
        if not rejected:
            return
        labels = sorted(parm.flag_labels.get(name, name) for name in rejected)
        message = (
            f"{parm.cmd} does not accept {', '.join(labels)}.\n"
            f"Run `dit {parm.cmd} -h` to see the parameters it does accept."
        )
        if "columns" in rejected and parm.cmd == "xvg_show":
            message += "\nTo choose columns, use `dit xvg_compare -f FILE -c ...`."
        print(f"Error -> {message}", file=sys.stderr)
        sys.exit(2)


def main():
    dit = DIT()
    dit.run()
    dit.info("May you good day !")


if __name__ == "__main__":
    main()
