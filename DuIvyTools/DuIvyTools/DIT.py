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
from cli_schema import rejected_flags
from utils import Parameters, log
from version import __version__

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
        print(WEB_INSTALL_HINT)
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
        self.cmds = [
            "xvg_show",
            "xvg_compare",
            "xvg_ave",
            "xvg_energy_compute",
            "xvg_combine",
            "xvg_show_distribution",
            "xvg_show_scatter",
            "xvg_show_stack",
            "xvg_box_compare",
            "xvg_ave_bar",
            "xvg_rama",
            "xpm_show",
            "xpm2csv",
            "xpm2dat",
            "xpm_diff",
            "xpm_merge",
            "dat_show",
            "dat_matrix",
            "agr_show",
            "mdp_gen",
            "show_style",
            "find_center",
            "dccm_ascii",
            "dssp",
            "ndx_add",
            "ndx_split",
            "ndx_show",
        ]
        self.cmds_infos = """
XVG:
    xvg_show              : easily show xvg file
    xvg_compare           : visualize xvg data
    xvg_ave               : calculate the averages of xvg data
    xvg_energy_compute    : calculate eneries between protein and ligand
    xvg_combine           : combine data of xvg files
    xvg_show_distribution : show distribution of xvg data
    xvg_show_scatter      : show xvg data by scatter plot
    xvg_show_stack        : show xvg data by stack area plot
    xvg_box_compare       : compare xvg data by violin and scatter plots
    xvg_ave_bar           : calculate and show the averages of parallelism 
    xvg_rama              : draw ramachandran plot from xvg data
XPM:
    xpm_show              : visualize xpm data
    xpm2csv               : convert xpm data into csv file in form (x, y, z)
    xpm2dat               : convert xpm data into dat file in form (N*N)
    xpm_diff              : calculate the difference of xpms
    xpm_merge             : merge two xpm by half and half
AMBER:
    dat_show              : show cpptraj .dat columns as lines
    dat_matrix            : show a cpptraj .dat matrix as a heatmap
    agr_show              : show Grace .agr datasets as lines
Others:
    mdp_gen               : generate mdp file templates
    show_style            : show figure control style files
    find_center           : find geometric center of one group of atoms
    dccm_ascii            : convert dccm from ascii data file to xpm
    dssp                  : generate xpm and xvg from ascii file of gmx2023
    ndx_add               : new a index group to ndx file
    ndx_split             : split one index group into several groups
    ndx_show              : show the groupnames of index file
Web:
    web                   : start the local web interface (dit web --help)
"""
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
        if len(sys.argv) == 3 and sys.argv[2] in ["-h", "--help", "help"]:
            if sys.argv[1] in self.cmds:
                print(f"====== command: {sys.argv[1]} ======")
                print(self.classes[sys.argv[1]].__doc__)
            else:
                self.error(
                    f"Wrong specification of command `{sys.argv[1]}`, type `dit` to see all possible commands"
                )
            sys.exit()

        ## try to run DIT
        parm = Parameters()
        if parm.cmd not in self.cmds:
            self.error(
                f"{parm.cmd} is not available. DIT supports commands as below: \n"
                + self.cmds_infos
            )
        self.reject_unsupported_flags(parm)
        cmd = self.classes.get(parm.cmd, None)
        cmd = cmd(parm)
        cmd()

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
        if "columns" in rejected:
            message += "\nTo choose columns, use `dit xvg_compare -f FILE -c ...`."
        print(f"Error -> {message}", file=sys.stderr)
        sys.exit(2)


def main():
    dit = DIT()
    dit.run()
    dit.info("May you good day !")


if __name__ == "__main__":
    main()
