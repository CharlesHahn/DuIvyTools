"""Which command line options each command actually reads.

``Parameters`` builds one parser for the whole program, so every command accepts
every option syntactically while most of the commands never read it. That turns a
typo into a silently different figure. This table is the contract the dispatcher
checks against: an option outside a command's set is a usage error.

``COMMAND_FLAGS`` was derived from the source, not from the help text: every
``self.parm.<name>``, ``self.get_parm("<name>")`` and every attribute read on a
``parm`` argument passed to a helper (``make_line_kwargs``, ``dispatch_line``,
``image_split``) contributes its parameter name. ``Tests/test_cli_contract.py``
re-derives the same set from the source and compares, so adding a read to a
command without updating this file fails the suite instead of rejecting a
legitimate invocation.

``engine`` appears in every set because the inherited ``Command`` helpers read
it; it is a global plotting option and accepting it everywhere matches today's
behaviour.

The command index lives here too: ``COMMANDS`` is the canonical command order,
``COMMAND_FAMILIES`` assigns each command to its printed section and to the web
layer's sidebar group, and ``COMMAND_SUMMARIES`` feeds
``format_command_index()``. ``DIT.cmds`` and ``DIT.cmds_infos`` are derived from
these tables; ``Tests/test_command_index.py`` locks the rendered text and checks
the web layer against them.
"""

COMMANDS: tuple[str, ...] = (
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
)

COMMAND_FAMILIES: dict[str, str] = {
    "xvg_show": "xvg",
    "xvg_compare": "xvg",
    "xvg_ave": "xvg",
    "xvg_energy_compute": "xvg",
    "xvg_combine": "xvg",
    "xvg_show_distribution": "xvg",
    "xvg_show_scatter": "xvg",
    "xvg_show_stack": "xvg",
    "xvg_box_compare": "xvg",
    "xvg_ave_bar": "xvg",
    "xvg_rama": "xvg",
    "xpm_show": "xpm",
    "xpm2csv": "xpm",
    "xpm2dat": "xpm",
    "xpm_diff": "xpm",
    "xpm_merge": "xpm",
    "dat_show": "amber",
    "dat_matrix": "amber",
    "agr_show": "amber",
    "mdp_gen": "other",
    "show_style": "other",
    "find_center": "other",
    "dccm_ascii": "other",
    "dssp": "other",
    "ndx_add": "other",
    "ndx_split": "other",
    "ndx_show": "other",
}

COMMAND_SUMMARIES: dict[str, str] = {
    "xvg_show": "easily show xvg file",
    "xvg_compare": "visualize xvg data",
    "xvg_ave": "calculate the averages of xvg data",
    "xvg_energy_compute": "calculate eneries between protein and ligand",
    "xvg_combine": "combine data of xvg files",
    "xvg_show_distribution": "show distribution of xvg data",
    "xvg_show_scatter": "show xvg data by scatter plot",
    "xvg_show_stack": "show xvg data by stack area plot",
    "xvg_box_compare": "compare xvg data by violin and scatter plots",
    "xvg_ave_bar": "calculate and show the averages of parallelism ",
    "xvg_rama": "draw ramachandran plot from xvg data",
    "xpm_show": "visualize xpm data",
    "xpm2csv": "convert xpm data into csv file in form (x, y, z)",
    "xpm2dat": "convert xpm data into dat file in form (N*N)",
    "xpm_diff": "calculate the difference of xpms",
    "xpm_merge": "merge two xpm by half and half",
    "dat_show": "show cpptraj .dat columns as lines",
    "dat_matrix": "show a cpptraj .dat matrix as a heatmap",
    "agr_show": "show Grace .agr datasets as lines",
    "mdp_gen": "generate mdp file templates",
    "show_style": "show figure control style files",
    "find_center": "find geometric center of one group of atoms",
    "dccm_ascii": "convert dccm from ascii data file to xpm",
    "dssp": "generate xpm and xvg from ascii file of gmx2023",
    "ndx_add": "new a index group to ndx file",
    "ndx_split": "split one index group into several groups",
    "ndx_show": "show the groupnames of index file",
}

_FAMILY_HEADERS: dict[str, str] = {
    "xvg": "XVG:",
    "xpm": "XPM:",
    "amber": "AMBER:",
    "other": "Others:",
}

#: ``web`` is dispatched before ``Parameters`` so it is not a ``COMMANDS`` entry,
#: yet the printed index lists it under its own trailing section.
WEB_COMMAND_SUMMARY = "start the local web interface (dit web --help)"

_COMMAND_NAME_WIDTH = 21


def format_command_index() -> str:
    """Return the command list printed by ``dit`` and unknown-command errors."""
    lines = [""]
    for family, header in _FAMILY_HEADERS.items():
        lines.append(header)
        for command in COMMANDS:
            if COMMAND_FAMILIES[command] == family:
                lines.append(
                    f"    {command:<{_COMMAND_NAME_WIDTH}} : {COMMAND_SUMMARIES[command]}"
                )
    lines.append("Web:")
    lines.append(f"    {'web':<{_COMMAND_NAME_WIDTH}} : {WEB_COMMAND_SUMMARY}")
    return "\n".join(lines) + "\n"


COMMAND_FLAGS: dict[str, frozenset[str]] = {
    "xvg_show": frozenset({"alpha", "begin", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "noshow", "output", "title", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink"}),
    "xvg_compare": frozenset({"alpha", "begin", "columns", "confidence", "csv", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "noshow", "output", "showMV", "title", "windowsize", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink"}),
    "xvg_ave": frozenset({"begin", "dt", "end", "engine", "input", "output"}),
    "xvg_energy_compute": frozenset({"engine", "input", "output"}),
    "xvg_combine": frozenset({"begin", "columns", "dt", "end", "engine", "input", "legends", "output", "title", "xlabel", "ylabel", "yplus", "yshrink"}),
    "xvg_show_distribution": frozenset({"additional_list", "alpha", "begin", "columns", "confidence", "csv", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "mode", "noshow", "output", "showMV", "title", "windowsize", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink"}),
    "xvg_show_scatter": frozenset({"alpha", "begin", "colorbar_location", "colormap", "columns", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "noshow", "output", "title", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink", "z_numticks", "z_precision", "zlabel", "zmax", "zmin", "zplus", "zshrink"}),
    "xvg_show_stack": frozenset({"alpha", "begin", "columns", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "noshow", "output", "title", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink"}),
    "xvg_box_compare": frozenset({"alpha", "begin", "colorbar_location", "colormap", "columns", "confidence", "csv", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "mode", "noshow", "output", "showMV", "title", "windowsize", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink", "z_numticks", "z_precision", "zlabel", "zmax", "zmin", "zplus", "zshrink"}),
    "xvg_ave_bar": frozenset({"additional_list", "begin", "columns", "csv", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "noshow", "output", "title", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "y_numticks", "y_precision", "ylabel", "ymax", "ymin"}),
    "xvg_rama": frozenset({"engine", "input", "noshow", "output", "title", "x_precision", "xlabel", "y_precision", "ylabel"}),
    "xpm_show": frozenset({"alpha", "colorbar_location", "colormap", "engine", "input", "interpolation", "interpolation_fold", "legend_location", "legend_ncol", "legends", "mode", "noshow", "output", "title", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink", "z_numticks", "z_precision", "zlabel", "zmax", "zmin", "zplus", "zshrink"}),
    "xpm2csv": frozenset({"engine", "input", "output", "xlabel", "xplus", "xshrink", "ylabel", "yplus", "yshrink", "zlabel", "zplus", "zshrink"}),
    "xpm2dat": frozenset({"engine", "input", "output", "xlabel", "xplus", "xshrink", "ylabel", "yplus", "yshrink", "zlabel", "zplus", "zshrink"}),
    "xpm_diff": frozenset({"engine", "input", "output", "title", "xlabel", "xplus", "xshrink", "ylabel", "yplus", "yshrink", "zlabel", "zplus", "zshrink"}),
    "xpm_merge": frozenset({"engine", "input", "output", "title", "xlabel", "xplus", "xshrink", "ylabel", "yplus", "yshrink", "zlabel", "zplus", "zshrink"}),
    "dat_show": frozenset({"alpha", "begin", "columns", "confidence", "csv", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "noshow", "output", "showMV", "title", "windowsize", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink"}),
    "dat_matrix": frozenset({"alpha", "colorbar_location", "colormap", "csv", "engine", "input", "interpolation", "interpolation_fold", "legend_location", "legend_ncol", "mode", "noshow", "output", "title", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink", "z_numticks", "z_precision", "zlabel", "zmax", "zmin", "zplus", "zshrink"}),
    "agr_show": frozenset({"alpha", "begin", "columns", "confidence", "csv", "dt", "end", "engine", "input", "legend_location", "legend_ncol", "legends", "noshow", "output", "showMV", "title", "windowsize", "x_numticks", "x_precision", "xlabel", "xmax", "xmin", "xplus", "xshrink", "y_numticks", "y_precision", "ylabel", "ymax", "ymin", "yplus", "yshrink"}),
    "mdp_gen": frozenset({"engine", "output"}),
    "show_style": frozenset({"engine", "output"}),
    "find_center": frozenset({"engine", "input", "mode"}),
    "dccm_ascii": frozenset({"engine", "input", "output", "z_precision"}),
    "dssp": frozenset({"begin", "columns", "dt", "end", "engine", "input", "output", "title", "xlabel", "ylabel"}),
    "ndx_add": frozenset({"additional_list", "columns", "engine", "input", "output"}),
    "ndx_split": frozenset({"additional_list", "engine", "input", "output"}),
    "ndx_show": frozenset({"engine", "input"}),
}


def rejected_flags(command: str, provided: set[str]) -> set[str]:
    """Return the option names ``command`` does not read.

    An unknown command yields an empty set: the dispatcher reports that name on
    its own, and a second error would hide the useful one.
    """
    allowed = COMMAND_FLAGS.get(command)
    if allowed is None:
        return set()
    return set(provided) - allowed
