"""
Visualizer_matplotlib module is part of DuIvyTools providing basic visualization tools based on matplotlib.

Written by DuIvy and provided to you by GPLv3 license.
"""

import os
import sys
import time

import matplotlib.pyplot as plt
import numpy as np
from matplotlib import colors as mplcolors
from matplotlib import patches
from matplotlib.ticker import FormatStrFormatter, LinearLocator

base = os.path.dirname(os.path.realpath(os.path.join(__file__, "..")))
if base not in sys.path:
    sys.path.insert(0, base)

from utils import log
import Trace


def _resolve_savefig_path(outfig: str) -> str:
    """Mirror matplotlib's implicit default-format suffix for extensionless paths."""
    if outfig and os.path.splitext(outfig)[1] == "":
        fmt = str(plt.rcParams.get("savefig.format", "png") or "png").lstrip(".")
        if fmt:
            return f"{outfig}.{fmt}"
    return outfig


def prepare_savefig_output(
    owner: log, outfig: str, clock=time
) -> tuple[str, str]:
    """Resolve matplotlib's implicit suffix and rename on a paired collision.

    Returns ``(resolved_path, display_path)``; ``display_path`` keeps the
    user's spelling when no rename happened.
    """
    resolved_outfig = _resolve_savefig_path(outfig)
    display_outfig = outfig
    if Trace.paired_output_exists(resolved_outfig):
        time_info = clock.strftime("%Y%m%d%H%M%S", clock.localtime())
        new_outfig = Trace.unique_timestamped_output(resolved_outfig, time_info)
        owner.warn(
            f"{resolved_outfig} is already in current directory, save to {new_outfig} for instead."
        )
        resolved_outfig = new_outfig
        display_outfig = new_outfig
    return resolved_outfig, display_outfig


class ParentMatplotlib(log):
    """parent class for matplotlib visualizer classes"""

    def __init__(self):
        self.load_style()
        self.figure = plt.figure()

    def load_style(self):
        """load matplotlib style file"""
        style_files = [file for file in os.listdir() if file[-9:] == ".mplstyle"]
        if len(style_files) == 1:
            plt.style.use(style_files[0])
            Trace.register_input(style_files[0])
            self.info(f"using matplotlib style sheet from {style_files[0]}")
        elif len(style_files) > 1:
            plt.style.use(style_files[0])
            Trace.register_input(style_files[0])
            self.info(
                f"more than one mplstyle files detected, using the {style_files[0]}"
            )
        else:
            data_file_path = os.path.realpath(
                os.path.join(os.getcwd(), os.path.dirname(__file__), "../")
            )
            mplstyle = os.path.join(
                data_file_path, os.path.join("data", "mplstyle", "DIT.mplstyle")
            )
            plt.style.use(mplstyle)
            self.info(
                "using default matplotlib style sheet, to inspect its content, use 'dit show_style'"
            )

    def final(self, outfig: str, noshow: bool) -> None:
        """do final process of drawing figure with matplotlib

        Args:
            outfig (str): the user specified output figure name
            noshow (bool): True for no display the figure
        """
        plt.tight_layout()
        if outfig is not None and outfig != "":
            resolved_outfig, display_outfig = prepare_savefig_output(self, outfig)
            Trace.register_output(resolved_outfig, primary=True)
            self.figure.savefig(resolved_outfig)
            self.info(f"save figure to {display_outfig} successfully")
        if noshow == False:
            plt.show()

    def set_xyprecision_xyt_label(self, **kwargs) -> None:
        """set x_precision, y_precision, xlabel, ylabel, title"""
        ax = plt.gca()
        if kwargs["x_precision"] is not None:
            x_p = kwargs["x_precision"]
            ax.xaxis.set_major_formatter(FormatStrFormatter(f"%.{x_p}f"))
        if kwargs["y_precision"] is not None:
            y_p = kwargs["y_precision"]
            ax.yaxis.set_major_formatter(FormatStrFormatter(f"%.{y_p}f"))
        if kwargs["x_numticks"] is not None:
            ax.xaxis.set_major_locator(LinearLocator(numticks=kwargs["x_numticks"]))
        if kwargs["y_numticks"] is not None:
            ax.yaxis.set_major_locator(LinearLocator(numticks=kwargs["y_numticks"]))
        plt.xlabel(kwargs["xlabel"])
        plt.ylabel(kwargs["ylabel"])
        plt.title(kwargs["title"])

    def set_xytick_precision_xyt_label(self, **kwargs) -> None:
        """set IMAGE x_precision, y_precision, xlabel, ylabel, title"""
        if kwargs["x_precision"] is None:
            kwargs["x_precision"] = 0
        if kwargs["y_precision"] is None:
            kwargs["y_precision"] = 0
        ## set ticks: since matrix, the xtics should all be int, not float
        if kwargs["x_numticks"] is not None:
            plt.gca().xaxis.set_major_locator(
                LinearLocator(numticks=kwargs["x_numticks"])
            )
        if kwargs["y_numticks"] is not None:
            plt.gca().yaxis.set_major_locator(
                LinearLocator(numticks=kwargs["y_numticks"])
            )
        xrange = len(kwargs["xdata_list"])
        yrange = len(kwargs["ydata_list"])
        xtics, _ = plt.xticks()
        xtics = [int(x) for x in xtics if int(x) < xrange and int(x) >= 0]
        plt.xticks(
            xtics,
            [f'{kwargs["xdata_list"][x]:.{kwargs["x_precision"]}f}' for x in xtics],
        )
        ytics, _ = plt.yticks()
        ytics = [int(y) for y in ytics if int(y) < yrange and int(y) >= 0]
        plt.yticks(
            ytics,
            [f'{kwargs["ydata_list"][y]:.{kwargs["y_precision"]}f}' for y in ytics],
        )

        plt.xlabel(kwargs["xlabel"])
        plt.ylabel(kwargs["ylabel"])
        plt.title(kwargs["title"])


class LineMatplotlib(ParentMatplotlib):
    """A matplotlib line plot class for line plots

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        xdata_list :List[List[float]]
        legends :List[str]
        xmin :float
        xmax :flaot
        ymin :float
        ymax :float
        xlabel :str
        ylabel :str
        title :str
        x_precision :int
        y_precision :int
        x_numticks :int # or None
        y_numticks :int # or None
        highs :List[List[float]]
        lows :List[List[float]]
        origins :List[List[float]]
        alpha :float
        legend_location:str #{inside, outside}
        legend_ncol:int
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        ax = plt.gca()
        for i, data in enumerate(kwargs["data_list"]):
            color = ax._get_lines.get_next_color()
            if "origins" in kwargs and len(kwargs["origins"]) != 0:
                plt.plot(
                    kwargs["xdata_list"][i],
                    kwargs["origins"][i],
                    color=color,
                    alpha=kwargs["alpha"],
                )
            if len(kwargs["highs"]) != 0 and len(kwargs["lows"]) != 0:
                plt.fill_between(
                    kwargs["xdata_list"][i],
                    kwargs["highs"][i],
                    kwargs["lows"][i],
                    color=color,
                    alpha=kwargs["alpha"],
                )
            plt.plot(
                kwargs["xdata_list"][i], data, label=kwargs["legends"][i], color=color
            )

        if kwargs["xmin"] is not None or kwargs["xmax"] is not None:
            plt.xlim(kwargs["xmin"], kwargs["xmax"])
        if kwargs["ymin"] is not None or kwargs["ymax"] is not None:
            plt.ylim(kwargs["ymin"], kwargs["ymax"])

        if kwargs["legend_location"] == "outside":
            plt.legend(
                bbox_to_anchor=(1.02, 1.00),
                loc="upper left",
                ncol=kwargs["legend_ncol"],
            )
        else:
            plt.legend(ncol=kwargs["legend_ncol"])

        self.set_xyprecision_xyt_label(**kwargs)


class ScatterMatplotlib(ParentMatplotlib):
    """A matplotlib scatter plot class for scatter plots

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        xdata_list :List[List[float]]
        color_list :List[List[float]]
        legends :List[str]
        xmin :float
        xmax :flaot
        ymin :float
        ymax :float
        zmin :float
        zmax :float
        xlabel :str
        ylabel :str
        zlabel :str
        title :str
        x_precision :int
        y_precision :int
        z_precision :int
        x_numticks :int # or None
        y_numticks :int # or None
        z_numticks :int # or None
        alpha :float
        cmap :str
        colorbar_location:str
        legend_location:str #{inside, outside}
        legend_ncol:int
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        shrink = 1.0
        if kwargs["legend_location"] == "outside" and kwargs["colorbar_location"] in [
            None,
            "right",
        ]:
            shrink = 0.5  # avoid overlapping of colorbar and legends
        marker_str = "ov^<>8sp*h.HDdPX"
        for i, data in enumerate(kwargs["data_list"]):
            colors = kwargs["color_list"][i]
            if colors is not None:
                plt.scatter(
                    kwargs["xdata_list"][i],
                    data,
                    c=kwargs["color_list"][i],
                    label=kwargs["legends"][i],
                    marker=marker_str[i],
                    cmap=kwargs["cmap"],
                    vmin=kwargs["zmin"],
                    vmax=kwargs["zmax"],
                    alpha=kwargs["alpha"],
                )
                if kwargs["z_precision"] is not None:
                    cbar = plt.colorbar(
                        label=kwargs["zlabel"],
                        format=FormatStrFormatter(f"""%.{kwargs["z_precision"]}f"""),
                        location=kwargs["colorbar_location"],
                        shrink=shrink,
                    )
                else:
                    cbar = plt.colorbar(
                        label=kwargs["zlabel"],
                        location=kwargs["colorbar_location"],
                        shrink=shrink,
                    )
                if kwargs["z_numticks"] is not None:
                    cbar.locator = LinearLocator(numticks=kwargs["z_numticks"])
                    cbar.update_ticks()
            else:
                plt.scatter(
                    kwargs["xdata_list"][i],
                    data,
                    label=kwargs["legends"][i],
                    marker=marker_str[i],
                    alpha=kwargs["alpha"],
                )

        if kwargs["xmin"] is not None or kwargs["xmax"] is not None:
            plt.xlim(kwargs["xmin"], kwargs["xmax"])
        if kwargs["ymin"] is not None or kwargs["ymax"] is not None:
            plt.ylim(kwargs["ymin"], kwargs["ymax"])

        if kwargs["legend_location"] == "outside":
            plt.legend(
                bbox_to_anchor=(1.02, 1.00),
                loc="upper left",
                ncol=kwargs["legend_ncol"],
            )
        else:
            plt.legend(ncol=kwargs["legend_ncol"])

        self.set_xyprecision_xyt_label(**kwargs)


class StackMatplotlib(ParentMatplotlib):
    """A matplotlib stack line plot class for stack line plots

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        xdata_list :List[List[float]]
        legends :List[str]
        xmin :float
        xmax :flaot
        ymin :float
        ymax :float
        xlabel :str
        ylabel :str
        title :str
        x_precision :int
        y_precision :int
        # optional
        x_numticks :int # or None
        y_numticks :int # or None
        highs :List[List[float]]
        lows :List[List[float]]
        alpha :float
        legend_location:str #{inside, outside}
        legend_ncol:int
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        for i, _ in enumerate(kwargs["data_list"]):
            plt.fill_between(
                kwargs["xdata_list"][i],
                kwargs["highs"][i],
                kwargs["lows"][i],
                alpha=kwargs["alpha"],
                label=kwargs["legends"][i],
            )

        if kwargs["xmin"] is not None or kwargs["xmax"] is not None:
            plt.xlim(kwargs["xmin"], kwargs["xmax"])
        if kwargs["ymin"] is not None or kwargs["ymax"] is not None:
            plt.ylim(kwargs["ymin"], kwargs["ymax"])

        if kwargs["legend_location"] == "outside":
            plt.legend(
                bbox_to_anchor=(1.02, 1.00),
                loc="upper left",
                ncol=kwargs["legend_ncol"],
            )
        else:
            plt.legend(ncol=kwargs["legend_ncol"])

        self.set_xyprecision_xyt_label(**kwargs)


class BarMatplotlib(ParentMatplotlib):
    """A matplotlib bar plot class for bar plots

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        stds_list :List[List[float]]
        xtitles :List[str]
        legends :List[str]
        xmin :float
        xmax :flaot
        ymin :float
        ymax :float
        xlabel :str
        ylabel :str
        title :str
        x_precision :int
        y_precision :int
        x_numticks :None
        y_numticks :int # or None
        legend_location :str
        legend_ncol:int
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        width = 84 // len(kwargs["data_list"]) * 0.01
        x_loc = [x - 0.42 + width / 2.0 for x in range(len(kwargs["data_list"][0]))]
        for i, data in enumerate(kwargs["data_list"]):
            plt.bar(
                [x + width * i for x in x_loc],
                data,
                width,
                yerr=kwargs["stds_list"][i],
                capsize=4,
                label=kwargs["legends"][i],
            )
        plt.xticks(
            [x for x in range(len(kwargs["data_list"][0]))], labels=kwargs["xtitles"]
        )
        plt.axhline(0, color="k", linewidth=1)

        if kwargs["xmin"] is not None or kwargs["xmax"] is not None:
            plt.xlim(kwargs["xmin"], kwargs["xmax"])
        if kwargs["ymin"] is not None or kwargs["ymax"] is not None:
            plt.ylim(kwargs["ymin"], kwargs["ymax"])

        if kwargs["legend_location"] == "outside":
            plt.legend(
                bbox_to_anchor=(1.02, 1.00),
                loc="upper left",
                ncol=kwargs["legend_ncol"],
            )
        else:
            plt.legend(ncol=kwargs["legend_ncol"])

        if kwargs["x_numticks"] is not None:
            self.warn("x_numticks is not supported for bar plot")
            kwargs["x_numticks"] = None
        self.set_xyprecision_xyt_label(**kwargs)


class BoxMatplotlib(ParentMatplotlib):
    """A matplotlib box plot class for box plots

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        color_list :List[List[float]]
        legends :List[str]
        xmin :float
        xmax :flaot
        ymin :float
        ymax :float
        zmin :float
        zmax :float
        xlabel :str
        ylabel :str
        zlabel :str
        title :str
        x_precision :int
        y_precision :int
        z_precision :int
        x_numticks :None
        y_numticks :int # or None
        z_numticks :int # or None
        alpha :float
        cmap :str
        colorbar_location:str
        mode :str
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        ## scatter
        loc = 1.0
        if kwargs["mode"] != "withoutScatter":
            loc = 0.75
            for i, data in enumerate(kwargs["data_list"]):
                plt.scatter(
                    np.random.normal(i + 1.25, 0.04, len(data)),
                    data,
                    alpha=kwargs["alpha"],
                    c=kwargs["color_list"][i],
                    cmap=kwargs["cmap"],
                    vmin=kwargs["zmin"],
                    vmax=kwargs["zmax"],
                )
            if kwargs["z_precision"] is not None:
                cbar = plt.colorbar(
                    label=kwargs["zlabel"],
                    format=FormatStrFormatter(f"""%.{kwargs["z_precision"]}f"""),
                    location=kwargs["colorbar_location"],
                )
            else:
                cbar = plt.colorbar(
                    label=kwargs["zlabel"],
                    location=kwargs["colorbar_location"],
                )
            if kwargs["z_numticks"] is not None:
                cbar.locator = LinearLocator(numticks=kwargs["z_numticks"])
                cbar.update_ticks()

        ## TODO to beautify the box and violin plot
        box_positions = [i + loc for i in range(len(kwargs["data_list"]))]
        plt.violinplot(
            kwargs["data_list"],
            showmeans=False,
            showmedians=False,
            showextrema=False,
            positions=box_positions,
        )
        plt.boxplot(
            kwargs["data_list"],
            sym=".",
            meanline=True,
            showmeans=True,
            # patch_artist=True,
            notch=True,
            widths=0.1,
            positions=box_positions,
        )
        plt.xticks([i + 1 for i in range(len(kwargs["data_list"]))], kwargs["legends"])

        if kwargs["xmin"] is not None or kwargs["xmax"] is not None:
            plt.xlim(kwargs["xmin"], kwargs["xmax"])
        if kwargs["ymin"] is not None or kwargs["ymax"] is not None:
            plt.ylim(kwargs["ymin"], kwargs["ymax"])

        if kwargs["x_numticks"] is not None:
            self.warn("x_numticks is not supported for box plot")
            kwargs["x_numticks"] = None
        self.set_xyprecision_xyt_label(**kwargs)


class RamachandranMatplotlib(ParentMatplotlib):
    """A matplotlib ramachandran plot class for ramachandran plots

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        normals :Dict[Dict[List[float|str]]]
        outliers :Dict[Dict[List[float|str]]]
        rama_pref_values :List[List[float]]
        rama_preferences :Dict[Dict[str:str|List]]
        xlabel :str
        ylabel :str
        title :str
        outfig :str
        noshow :bool
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        ## draw ramachandran plot
        normals = kwargs["normals"]
        outliers = kwargs["outliers"]
        rama_pref_values = kwargs["rama_pref_values"]
        rama_preferences = kwargs["rama_preferences"]
        requested_outfig = kwargs["outfig"]
        noshow = kwargs["noshow"]
        keys = [
            key
            for key in ["General", "GLY", "Pre-PRO", "PRO"]
            if len(normals[key]["phi"]) + len(outliers[key]["phi"]) > 0
        ]
        self.effective_outfig = None
        effective_outfig = requested_outfig
        legacy_naming = True
        if requested_outfig is not None:
            def legacy_output(base, key):
                directory, name = os.path.split(base)
                prefix = name.split(".")[0]
                stem = os.path.join(directory, prefix) if directory else prefix
                return f"{stem}_{key}.png"

            def legacy_outputs(base):
                return [legacy_output(base, key) for key in keys]

            def derived_outputs(base):
                stem = os.path.splitext(base)[0]
                return [f"{stem}_{key}.png" for key in keys]

            legacy_planned = legacy_outputs(requested_outfig)
            requested_conflict = Trace.paired_output_exists(requested_outfig)
            derived_conflict = next(
                (
                    path
                    for path in legacy_planned
                    if Trace.paired_output_exists(path)
                ),
                None,
            )
            if requested_conflict or derived_conflict is not None:
                legacy_naming = False
                time_info = time.strftime("%Y%m%d%H%M%S", time.localtime())
                root, ext = os.path.splitext(requested_outfig)
                count = 1
                while True:
                    suffix = (
                        f"_{time_info}" if count == 1 else f"_{time_info}_{count}"
                    )
                    candidate = (
                        f"{root}{suffix}{ext}" if ext else f"{requested_outfig}{suffix}"
                    )
                    planned = derived_outputs(candidate)
                    if not (
                        Trace.paired_output_exists(candidate)
                        or any(Trace.paired_output_exists(path) for path in planned)
                    ):
                        break
                    count += 1
                if requested_conflict:
                    self.warn(
                        f"{requested_outfig} is already in current directory, "
                        f"save to {candidate} for instead."
                    )
                else:
                    self.warn(
                        f"{derived_conflict} is already in current directory, "
                        f"save derived plots with base {candidate} for instead."
                    )
                effective_outfig = candidate
            self.effective_outfig = effective_outfig
        for key in ["General", "GLY", "Pre-PRO", "PRO"]:
            if len(normals[key]["phi"]) + len(outliers[key]["phi"]) == 0:
                continue
            plt.clf()
            plt.imshow(
                rama_pref_values[key],
                cmap=mplcolors.ListedColormap(rama_preferences[key]["cmap"]),
                norm=mplcolors.BoundaryNorm(
                    rama_preferences[key]["bounds"],
                    mplcolors.ListedColormap(rama_preferences[key]["cmap"]).N,
                ),
                extent=(-180, 180, 180, -180),
            )
            plt.scatter(normals[key]["phi"], normals[key]["psi"], s=8)
            plt.scatter(outliers[key]["phi"], outliers[key]["psi"], s=8)
            plt.xlim([-180, 180])
            plt.ylim([-180, 180])
            plt.xticks([-180, -120, -60, 0, 60, 120, 180])
            plt.yticks([-180, -120, -60, 0, 60, 120, 180])
            plt.tick_params(left=False, bottom=False, top=False, right=False)
            if kwargs["title"] is None:
                title = key
            else:
                title = kwargs["title"]

            ax = plt.gca()
            if kwargs["x_precision"] is not None:
                x_p = kwargs["x_precision"]
                ax.xaxis.set_major_formatter(FormatStrFormatter(f"%.{x_p}f"))
            if kwargs["y_precision"] is not None:
                y_p = kwargs["y_precision"]
                ax.yaxis.set_major_formatter(FormatStrFormatter(f"%.{y_p}f"))
            plt.xlabel(kwargs["xlabel"])
            plt.ylabel(kwargs["ylabel"])
            plt.title(title)

            plt.tight_layout()
            if effective_outfig is not None:
                if legacy_naming:
                    outfig = legacy_output(effective_outfig, key)
                else:
                    outfig = (
                        os.path.splitext(effective_outfig)[0] + "_" + key + ".png"
                    )
                Trace.register_output(outfig)
                self.figure.savefig(outfig)
                self.info(f"save figure to {outfig} successfully")
            if noshow == False:
                self.show()

    def show(self) -> None:
        """show the current ramachandran sub-figure"""
        plt.show()


class ImshowMatplotlib(ParentMatplotlib):
    """A matplotlib imshow plot class for heatmap

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        xdata_list :List[float]
        ydata_list :List[float]
        legends :List[str]
        color_list :List[str]
        xlabel :str
        ylabel :str
        zlabel :str
        title :str
        zmin :float
        zmax :float
        x_precision :int
        y_precision :int
        z_precision :int
        x_numticks :int # or None
        y_numticks :int # or None
        z_numticks :int # or None
        alpha :float
        legend_location :str
        legend_ncol:int
        colorbar_location :str
        interpolation :str
        cmap :str
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        if kwargs["fig_type"] != "Continuous":
            color_map = mplcolors.ListedColormap(kwargs["color_list"])
            im = plt.imshow(
                kwargs["data_list"],
                alpha=kwargs["alpha"],
                cmap=color_map,
                origin="lower",
                aspect="auto",
                interpolation="none",  # default interpolation is nearst, set it do none
            )
            legend_patches = []
            for ind, note in enumerate(kwargs["legends"]):
                leg_patch = patches.Patch(color=kwargs["color_list"][ind], label=note)
                legend_patches.append(leg_patch)
            if kwargs["legend_location"] == "outside":
                plt.legend(
                    handles=legend_patches,
                    bbox_to_anchor=(1.02, 1.00),
                    loc="upper left",
                    borderaxespad=0,
                    ncol=kwargs["legend_ncol"],
                )
            else:
                plt.legend(handles=legend_patches, ncol=kwargs["legend_ncol"])
        else:
            im = plt.imshow(
                kwargs["data_list"],
                interpolation=kwargs["interpolation"],
                alpha=kwargs["alpha"],
                cmap=kwargs["cmap"],
                origin="lower",
                vmin=kwargs["zmin"],
                vmax=kwargs["zmax"],
            )
            if kwargs["z_precision"] is not None:
                cbar = plt.colorbar(
                    im,
                    label=kwargs["zlabel"],
                    format=FormatStrFormatter(f"""%.{kwargs["z_precision"]}f"""),
                    location=kwargs["colorbar_location"],
                )
            else:
                cbar = plt.colorbar(
                    im, label=kwargs["zlabel"], location=kwargs["colorbar_location"]
                )
            if kwargs["z_numticks"] is not None:
                cbar.locator = LinearLocator(numticks=kwargs["z_numticks"])
                cbar.update_ticks()

        self.set_xytick_precision_xyt_label(**kwargs)


class PcolormeshMatplotlib(ParentMatplotlib):
    """A matplotlib pcolormesh plot class for heatmap

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        xdata_list :List[float]
        ydata_list :List[float]
        legends :List[str]
        color_list :List[str]
        xlabel :str
        ylabel :str
        zlabel :str
        title :str
        zmin :float
        zmax :float
        x_precision :int
        y_precision :int
        z_precision :int
        x_numticks :int # or None
        y_numticks :int # or None
        z_numticks :int # or None
        alpha :float
        legend_location :str
        legend_ncol:int
        colorbar_location :str
        cmap :str
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        if len(kwargs["data_list"]) <= 1 or len(kwargs["data_list"][0]) <= 1:
            self.error("!!! pcolormesh unable to proper deal with 1 dimension data !!!")
        # to avoid repeat series in X and Y data
        xdata_index = [i for i in range(len(kwargs["xdata_list"]))]
        ydata_index = [i for i in range(len(kwargs["ydata_list"]))]
        xdata_index, ydata_index = np.meshgrid(xdata_index, ydata_index)
        if kwargs["fig_type"] != "Continuous":
            self.info(
                f"""using user-defined colors, the original colors in xpm are: {kwargs["color_list"]}"""
            )
            colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
            if len(colors) < len(kwargs["legends"]):
                self.error(
                    f"""you need to specify at least {len(kwargs["legends"])} colors to show discrete xpm figure"""
                )
            colors = colors[: len(kwargs["legends"])]
            color_map = mplcolors.ListedColormap(colors)
            im = plt.pcolormesh(
                xdata_index,
                ydata_index,
                kwargs["data_list"],
                alpha=kwargs["alpha"],
                cmap=color_map,
                shading="auto",
            )
            legend_patches = []
            for ind, note in enumerate(kwargs["legends"]):
                leg_patch = patches.Patch(color=colors[ind], label=note)
                legend_patches.append(leg_patch)
            if kwargs["legend_location"] == "outside":
                plt.legend(
                    handles=legend_patches,
                    bbox_to_anchor=(1.02, 1.00),
                    loc="upper left",
                    borderaxespad=0,
                    ncol=kwargs["legend_ncol"],
                )
            else:
                plt.legend(handles=legend_patches, ncol=kwargs["legend_ncol"])
        else:
            im = plt.pcolormesh(
                xdata_index,
                ydata_index,
                kwargs["data_list"],
                alpha=kwargs["alpha"],
                cmap=kwargs["cmap"],
                shading="auto",
                vmin=kwargs["zmin"],
                vmax=kwargs["zmax"],
            )
            if kwargs["z_precision"] is not None:
                cbar = plt.colorbar(
                    im,
                    label=kwargs["zlabel"],
                    format=FormatStrFormatter(f"""%.{kwargs["z_precision"]}f"""),
                    location=kwargs["colorbar_location"],
                )
            else:
                cbar = plt.colorbar(
                    im, label=kwargs["zlabel"], location=kwargs["colorbar_location"]
                )
            if kwargs["z_numticks"] is not None:
                cbar.locator = LinearLocator(numticks=kwargs["z_numticks"])
                cbar.update_ticks()

        self.set_xytick_precision_xyt_label(**kwargs)


class ThreeDimensionMatplotlib(ParentMatplotlib):
    """A matplotlib 3d plot class for heatmap

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        xdata_list :List[float]
        ydata_list :List[float]
        xlabel :str
        ylabel :str
        zlabel :str
        title :str
        x_precision :int
        y_precision :int
        z_precision :int
        x_numticks :int # or None
        y_numticks :int # or None
        z_numticks :int # or None
        alpha :float
        colorbar_location :str
        cmap :str
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        if len(kwargs["data_list"]) <= 1 or len(kwargs["data_list"][0]) <= 1:
            self.error("!!! 3D plot unable to proper deal with 1 dimension data !!!")
        if kwargs["cmap"] is None:
            if plt.rcParams.get("image.cmap", None) is None:
                self.warn(
                    "you have not set the colormap through commands or image.cmap of mplstyle file, the color of 3D plot may not be pretty"
                )
            kwargs["cmap"] = plt.rcParams["image.cmap"]

        ## TODO to beautify the 3D plot
        # to avoid repeat series in X and Y data
        xdata_index = [i for i in range(len(kwargs["xdata_list"]))]
        ydata_index = [i for i in range(len(kwargs["ydata_list"]))]
        xdata_index, ydata_index = np.meshgrid(xdata_index, ydata_index)
        ax = self.figure.add_subplot(projection="3d")
        im = ax.plot_surface(
            xdata_index,
            ydata_index,
            kwargs["data_list"],
            alpha=kwargs["alpha"],
            cmap=kwargs["cmap"],
            linewidth=0,
            antialiased=False,
        )
        # set the 2d surface location
        offset = (
            np.floor(np.min(kwargs["data_list"]))
            - np.floor(np.max(kwargs["data_list"]) - np.min(kwargs["data_list"])) / 30
        )
        ax.contourf(
            xdata_index,
            ydata_index,
            kwargs["data_list"],
            cmap=kwargs["cmap"],
            zdir="z",
            offset=offset,
            vmin=kwargs["zmin"],
            vmax=kwargs["zmax"],
        )
        if kwargs["z_precision"] is not None:
            cbar = plt.colorbar(
                im,
                label=kwargs["zlabel"],
                format=FormatStrFormatter(f"""%.{kwargs["z_precision"]}f"""),
                location=kwargs["colorbar_location"],
                pad=0.2,
            )
            ax.zaxis.set_major_formatter(
                FormatStrFormatter(f"""%.{kwargs["z_precision"]}f""")
            )
        else:
            cbar = plt.colorbar(
                im,
                label=kwargs["zlabel"],
                location=kwargs["colorbar_location"],
                pad=0.2,
            )

        if kwargs["z_numticks"] is not None:
            cbar.locator = LinearLocator(numticks=kwargs["z_numticks"])
            cbar.update_ticks()
            ax.zaxis.set_major_locator(LinearLocator(numticks=kwargs["z_numticks"]))

        ax.set_zlabel(kwargs["zlabel"])
        self.set_xytick_precision_xyt_label(**kwargs)


class ContourMatplotlib(ParentMatplotlib):
    """A matplotlib contour plot class for heatmap

    Args:
        ParentMatplotlib (object): matplotlib parent class

    Parameters:
        data_list :List[List[float]]
        xdata_list :List[float]
        ydata_list :List[float]
        xlabel :str
        ylabel :str
        zlabel :str
        title :str
        x_precision :int
        y_precision :int
        z_precision :int
        x_numticks :int # or None
        y_numticks :int # or None
        z_numticks :int # or None
        colorbar_location :str
        cmap :str
    """

    def __init__(self, **kwargs) -> None:
        super().__init__()

        if len(kwargs["data_list"]) <= 1 or len(kwargs["data_list"][0]) <= 1:
            self.error("!!! contour unable to proper deal with 1 dimension data !!!")
        # to avoid repeat series in X and Y data
        xdata_index = [i for i in range(len(kwargs["xdata_list"]))]
        ydata_index = [i for i in range(len(kwargs["ydata_list"]))]
        xdata_index, ydata_index = np.meshgrid(xdata_index, ydata_index)
        plt.contourf(
            xdata_index,
            ydata_index,
            kwargs["data_list"],
            cmap=kwargs["cmap"],
            vmin=kwargs["zmin"],
            vmax=kwargs["zmax"],
        )
        if kwargs["z_precision"] is not None:
            cbar = plt.colorbar(
                label=kwargs["zlabel"],
                format=FormatStrFormatter(f"""%.{kwargs["z_precision"]}f"""),
                location=kwargs["colorbar_location"],
            )
        else:
            cbar = plt.colorbar(
                label=kwargs["zlabel"], location=kwargs["colorbar_location"]
            )

        if kwargs["z_numticks"] is not None:
            cbar.locator = LinearLocator(numticks=kwargs["z_numticks"])
            cbar.update_ticks()

        self.set_xytick_precision_xyt_label(**kwargs)
