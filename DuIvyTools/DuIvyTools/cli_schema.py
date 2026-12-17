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
"""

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
