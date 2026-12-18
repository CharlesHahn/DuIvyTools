"""The single command index in ``cli_schema`` and every view derived from it.

``COMMANDS`` is the canonical CLI order; ``DIT.cmds``, ``DIT.cmds_infos`` and
``format_command_index()`` must agree with it. The web layer's command table
must contain the same commands and assign each the same family, but its sidebar
order is an independent UX grouping order that intentionally differs from the
CLI order; ``EXPECTED_WEB_COMMAND_ORDER`` locks that order so drift is visible.
``EXPECTED_COMMAND_INDEX`` is the text the CLI printed before the index moved
into ``cli_schema``; keeping it verbatim makes any drift in spacing, order, or
wording visible.
"""

import os
import sys

BASE_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if BASE_PATH not in sys.path:
    sys.path.insert(0, BASE_PATH)

from DIT import DIT
from cli_schema import (
    COMMAND_FAMILIES,
    COMMAND_FLAGS,
    COMMAND_SUMMARIES,
    COMMANDS,
    format_command_index,
)
from web import core

EXPECTED_COMMAND_INDEX = (
    "\n"
    "XVG:\n"
    "    xvg_show              : easily show xvg file\n"
    "    xvg_compare           : visualize xvg data\n"
    "    xvg_ave               : calculate the averages of xvg data\n"
    "    xvg_energy_compute    : calculate eneries between protein and ligand\n"
    "    xvg_combine           : combine data of xvg files\n"
    "    xvg_show_distribution : show distribution of xvg data\n"
    "    xvg_show_scatter      : show xvg data by scatter plot\n"
    "    xvg_show_stack        : show xvg data by stack area plot\n"
    "    xvg_box_compare       : compare xvg data by violin and scatter plots\n"
    "    xvg_ave_bar           : calculate and show the averages of parallelism \n"
    "    xvg_rama              : draw ramachandran plot from xvg data\n"
    "XPM:\n"
    "    xpm_show              : visualize xpm data\n"
    "    xpm2csv               : convert xpm data into csv file in form (x, y, z)\n"
    "    xpm2dat               : convert xpm data into dat file in form (N*N)\n"
    "    xpm_diff              : calculate the difference of xpms\n"
    "    xpm_merge             : merge two xpm by half and half\n"
    "AMBER:\n"
    "    dat_show              : show cpptraj .dat columns as lines\n"
    "    dat_matrix            : show a cpptraj .dat matrix as a heatmap\n"
    "    agr_show              : show Grace .agr datasets as lines\n"
    "Others:\n"
    "    mdp_gen               : generate mdp file templates\n"
    "    show_style            : show figure control style files\n"
    "    find_center           : find geometric center of one group of atoms\n"
    "    dccm_ascii            : convert dccm from ascii data file to xpm\n"
    "    dssp                  : generate xpm and xvg from ascii file of gmx2023\n"
    "    ndx_add               : new a index group to ndx file\n"
    "    ndx_split             : split one index group into several groups\n"
    "    ndx_show              : show the groupnames of index file\n"
    "Web:\n"
    "    web                   : start the local web interface (dit web --help)\n"
)

#: Web sidebar UX order: same command set as ``COMMANDS`` but grouped for the
#: web UI instead of following the CLI order. Locked so it only changes on purpose.
EXPECTED_WEB_COMMAND_ORDER = (
    "xvg_show",
    "xvg_compare",
    "xvg_show_distribution",
    "xvg_show_scatter",
    "xvg_show_stack",
    "xvg_box_compare",
    "xvg_ave_bar",
    "xvg_rama",
    "xpm_show",
    "dat_show",
    "dat_matrix",
    "agr_show",
    "xpm2csv",
    "xpm2dat",
    "xpm_diff",
    "xpm_merge",
    "xvg_ave",
    "xvg_combine",
    "xvg_energy_compute",
    "ndx_show",
    "find_center",
    "dssp",
    "dccm_ascii",
    "ndx_add",
    "ndx_split",
    "mdp_gen",
    "show_style",
)


def test_command_order_matches_flag_table():
    assert len(COMMANDS) == len(set(COMMANDS))
    assert tuple(COMMAND_FLAGS) == COMMANDS


def test_families_and_summaries_follow_command_order():
    assert tuple(COMMAND_FAMILIES) == COMMANDS
    assert tuple(COMMAND_SUMMARIES) == COMMANDS


def test_dit_commands_come_from_the_schema():
    assert DIT().cmds == list(COMMANDS)


def test_web_command_set_matches_the_schema():
    """The web table covers exactly the schema commands (order is asserted below)."""
    assert set(core.COMMANDS) == set(COMMANDS)


def test_web_command_order_matches_the_locked_ux_order():
    """Web sidebar order is its own UX order, not the CLI order, and is locked."""
    assert list(core.COMMANDS) == list(EXPECTED_WEB_COMMAND_ORDER)
    assert set(EXPECTED_WEB_COMMAND_ORDER) == set(COMMANDS)


def test_web_command_groups_match_the_schema():
    groups = {name: spec.group for name, spec in core.COMMANDS.items()}
    assert groups == COMMAND_FAMILIES


def test_format_command_index_matches_the_printed_text():
    assert format_command_index() == EXPECTED_COMMAND_INDEX


def test_dit_cmds_infos_is_the_formatted_index():
    dit = DIT()
    assert dit.cmds_infos == EXPECTED_COMMAND_INDEX
    assert EXPECTED_COMMAND_INDEX in dit.welcome_info
