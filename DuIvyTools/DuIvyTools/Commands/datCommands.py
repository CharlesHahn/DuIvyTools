"""
datCommands module is part of DuIvyTools providing cpptraj dat related commands.

Written by DuIvy and provided to you by GPLv3 license.
"""

import os
import sys
from typing import List

import numpy as np

base = os.path.dirname(os.path.realpath(os.path.join(__file__, "..")))
if base not in sys.path:
    sys.path.insert(0, base)

from Commands.amberHelpers import (
    dispatch_line,
    flatten_legends,
    image_split,
    interpolate_matrix,
    make_line_kwargs,
    slice_scale,
)
from Commands.Commands import Command, dispatch_visualizer
from FileParser.datParser import DAT
from utils import Parameters
from Visualizer.Visualizer_gnuplot import ImshowGnuplot
from Visualizer.Visualizer_matplotlib import (
    ContourMatplotlib,
    ImshowMatplotlib,
    PcolormeshMatplotlib,
    ThreeDimensionMatplotlib,
)
from Visualizer.Visualizer_plotly import (
    ContourPlotly,
    PcolormeshPlotly,
    ThreeDimensionPlotly,
)
from Visualizer.Visualizer_terminal import (
    ContourTerminal,
    ImshowTerminal,
    PcolormeshTerminal,
    ThreeDimensionTerminal,
)


class dat_show(Command):
    """
    Visualize the data columns of cpptraj .dat files by lines.

    The dat files of cpptraj may be 1D series (like RMSD), multi-column tables (like
    distances or per-residue statistics), or hbond average tables with string columns.
    The first column of a dat file is the X column. It is usually a frame index rather
    than a time value, so `-xs` and `-xp` could be used to convert it into a time axis,
    or the time could be written directly by cpptraj. When the first column of the dat
    file is not numeric (for example the acceptor, donor and donorH columns of a hbond
    average table), the row index (starting from 1) is used as the X values instead.

    Files written by cpptraj `write noxcol` (whose first column is not a recognized
    X column) and pairwise `#F1 F2` data files are refused by the parser with an
    explicit error. Files written by `write invert` cannot be detected automatically,
    so they should not be visualized as regular series. Matrices are refused by this
    command, use `dat_matrix` for them.

    Moving averages with original data or bands could be presented by `-smv`, and data
    could be dumped into a long-format csv file by `--csv`, whose columns are
    `legend,x,y`. For `-smv CI`, `-smv SD`, or `-smv SE`, the csv columns are
    `legend,x,mvave,high,low`, and for `-smv origin` the csv columns are
    `legend,x,mvave,origin`.

    :Parameters:
        -f, --input
                specify the input dat file or files
        -c, --columns (optional)
                specify the column indexs to visualize, one group for each input file.
                Column index starts from 0; column 0 (the X column) could not be
                selected. If not specified, all numeric Y columns are selected
        -l, --legends (optional)
                specify the legends of figure, the number of legends should be equal
                to the number of selected data columns
        -o, --output (optional)
                specify the file name for saving figure
        -ns, --noshow (optional)
                NOT to show figure
        -x, --xlabel (optional)
                specify the xlabel of figure
        -y, --ylabel (optional)
                specify the ylabel of figure
        -t, --title (optional)
                specify the title of figure
        -eg, --engine (optional)
                specify the plot engine: matplotlib (default), term (inline terminal image), plotly, gnuplot, plotext
        -b, --begin (optional)
                specify the begin index of data to present
        -e, --end (optional)
                specify the end index of data to present
        -dt, --dt (optional)
                specify the index step of data to present
        -smv, --showMV (optional)
                show the moving averages with original data or bands; default is no;
                if -smv is given without a value or '-smv origin' is given, the
                original data will be shown as background; 'CI' for showing the
                moving averages with confidence interval; 'SD' for showing the
                moving averages with +/-1 standard deviation band (ddof=1); 'SE' for
                showing the moving averages with +/-1 standard error band (standard
                deviation divided by the square root of windowsize); SD and SE draw
                bands only without the original data as background
        -ws, --windowsize (optional)
                set the windowsize of calculating moving averages, default to 50
        -cf, --confidence (optional)
                set the confidence of calculating confidence intervals, default to 0.95;
                only effective for 'CI', not for 'SD' or 'SE'
        -xs, --xshrink (optional)
                specify the shrink fold number of X values
        -ys, --yshrink (optional)
                specify the shrink fold number of Y values
        -xp, --xplus (optional)
                specify the addtion number of X values
        -yp, --yplus (optional)
                specify the addtion number of Y values
        -xmin, --xmin (optional)
                specify the xmin value of figure canvas
        -xmax, --xmax (optional)
                specify the xmax value of figure canvas
        -ymin, --ymin (optional)
                specify the ymin value of figure canvas
        -ymax, --ymax (optional)
                specify the ymax value of figure canvas
        --alpha (optional)
                set the opacity of moving-average bands or original data background, default to 0.4
        --legend_location (optional)
                specify the location of legends, inside or outside
        --legend_ncol (optional)
                specify the number of columns of legends
        --x_precision (optional)
                specify the precision of X ticklabels
        --y_precision (optional)
                specify the precision of Y ticklabels
        --x_numticks (optional)
                specify the number of X ticklabels
        --y_numticks (optional)
                specify the number of Y ticklabels
        --csv (optional)
                specify the csv file name for dumping dat data in long format

    :Usage:
        dit dat_show -f rmsd.dat
        dit dat_show -f rmsd.dat -xs 0.001 -x Time(ns)
        dit dat_show -f dist.dat -c 1,2 -ns -o dist.png
        dit dat_show -f hbavg.dat -c 3
        dit dat_show -f rmsd.dat dist.dat -c 1 1 -l RMSD Dist
        dit dat_show -f rmsd.dat -c 1 -smv CI -ws 50 -cf 0.90
        dit dat_show -f rmsd.dat -c 1 -smv origin -b 10 -e 201 -dt 2
        dit dat_show -f rmsd.dat --csv rmsd.csv
    """

    def __init__(self, parm: Parameters) -> None:
        self.parm = parm

    def check_parm(self) -> None:
        """check user-input parameters: input and columns"""
        if not self.parm.input:
            self.error("you must specify the dat files to show")
        for datfile in self.parm.input:
            if not isinstance(datfile, str):
                self.error("files should be seperated by space not ,")
        if self.parm.columns and len(self.parm.columns) != len(self.parm.input):
            self.error(
                f"columns must contain {len(self.parm.input)} list, "
                "one group per input file, e.g. -c 1,2 for one file"
            )

    def select_columns(self, dats: List[DAT]) -> List[List[int]]:
        """select the data columns to show for each dat file

        Args:
            dats (List[DAT]): the parsed dat files

        Returns:
            List[List[int]]: the selected original column indexs of each dat file
        """
        if self.parm.columns:
            for dat, columns in zip(dats, self.parm.columns):
                dat.check_column_index(columns)
            return self.parm.columns

        selected = []
        for dat in dats:
            columns = [index for index in dat.numeric_columns if index != 0]
            if len(columns) == 0:
                self.error(f"no numeric Y column detected in {dat.datfile}")
            selected.append(columns)
        return selected

    def get_xdata(self, dat: DAT) -> List[float]:
        """get the X data of a dat file, using the row index if column 0 is not numeric

        Args:
            dat (DAT): the parsed dat file

        Returns:
            List[float]: the X data
        """
        if 0 in dat.numeric_columns:
            return list(dat.data_columns[dat.numeric_columns.index(0)])
        return [float(index) for index in range(1, dat.row_num + 1)]

    def get_ydata(self, dat: DAT, column: int) -> List[float]:
        """get the Y data of an original column index

        Args:
            dat (DAT): the parsed dat file
            column (int): the original column index

        Returns:
            List[float]: the Y data
        """
        return dat.data_columns[dat.numeric_columns.index(column)]

    def __call__(self):
        self.check_parm()

        begin, end, dt = self.parm.begin, self.parm.end, self.parm.dt
        dats = [DAT(datfile) for datfile in self.parm.input]
        for dat in dats:
            if dat.table_kind in ["matrix", "long_matrix"]:
                self.error(f"{dat.datfile} is a matrix; use dat_matrix")
        selected = self.select_columns(dats)
        self.file = dats[0]

        legends, xdata, data_list, highs_list, lows_list, origins_list = (
            [],
            [],
            [],
            [],
            [],
            [],
        )
        for dat, column_indexs in zip(dats, selected):
            xdata_raw = self.get_xdata(dat)
            for column_index in column_indexs:
                ydata = self.get_ydata(dat, column_index)
                if self.parm.showMV in ("CI", "SD", "SE"):
                    ## NOTE yshrink and yplus are used to the results of moving
                    ## averages and confidence intervals
                    aves, highs, lows = dat.calc_mvave(
                        self.parm.windowsize,
                        self.parm.confidence,
                        column_index,
                        band=self.parm.showMV,
                    )
                    highs_list.append(
                        slice_scale(
                            highs,
                            self.parm.yshrink,
                            self.parm.yplus,
                            begin,
                            end,
                            dt,
                        )
                    )
                    lows_list.append(
                        slice_scale(
                            lows,
                            self.parm.yshrink,
                            self.parm.yplus,
                            begin,
                            end,
                            dt,
                        )
                    )
                elif self.parm.showMV == "origin":
                    ## NOTE yshrink and yplus are used to the results of moving
                    ## averages and confidence intervals
                    aves, _, _ = dat.calc_mvave(
                        self.parm.windowsize,
                        self.parm.confidence,
                        column_index,
                        calc_CI=False,
                    )
                    origins_list.append(
                        slice_scale(
                            ydata,
                            self.parm.yshrink,
                            self.parm.yplus,
                            begin,
                            end,
                            dt,
                        )
                    )
                else:
                    aves = ydata
                data_list.append(
                    slice_scale(
                        aves,
                        self.parm.yshrink,
                        self.parm.yplus,
                        begin,
                        end,
                        dt,
                    )
                )
                xdata.append(
                    slice_scale(
                        xdata_raw,
                        self.parm.xshrink,
                        self.parm.xplus,
                        begin,
                        end,
                        dt,
                    )
                )
                legend = dat.data_heads[column_index]
                if len(dats) == 1:
                    legends.append(legend)
                else:
                    legends.append(f"{legend} - {dat.datfile}")

        if self.parm.legends is not None:
            user_legends = flatten_legends(self.parm.legends)
            if len(user_legends) != len(legends):
                self.error(
                    "number of legends you input can not pair to columns you select"
                )
            legends = user_legends
        legends = self.remove_latex_msgs(legends)

        if 0 in dats[0].numeric_columns:
            xlabel = self.get_parm("xlabel") or ""
        else:
            xlabel = self.parm.xlabel or "Index"
        ylabel = self.get_parm("ylabel") or ""
        title = self.get_parm("title") or ""

        kwargs = make_line_kwargs(
            self.parm,
            data_list,
            xdata,
            legends,
            highs_list,
            lows_list,
            origins_list,
            xlabel,
            ylabel,
            title,
        )
        try:
            dispatch_line(self.parm, kwargs)
        except ValueError as err:
            self.error(str(err))

        if self.parm.csv:
            self.parm.csv = self.check_output_exist(self.parm.csv)
            self.dump2csv(kwargs)

    def dump2csv(self, kwargs) -> None:
        """dump the shown data into a long-format csv file

        Each line of the csv file is one point of one data series. The columns of the
        csv file are `legend,x,y`; for `-smv CI`, `-smv SD`, or `-smv SE` they are
        `legend,x,mvave,high,low`, and for `-smv origin` they are
        `legend,x,mvave,origin`.

        Args:
            kwargs (dict): the keyword arguments used for drawing the figure
        """
        if self.parm.showMV in ("CI", "SD", "SE"):
            with open(self.parm.csv, "w") as fo:
                fo.write("legend,x,mvave,high,low\n")
                for c, legend in enumerate(kwargs["legends"]):
                    for r in range(len(kwargs["data_list"][c])):
                        fo.write(
                            f"{legend},{kwargs['xdata_list'][c][r]:.8f},"
                            f"{kwargs['data_list'][c][r]:.8f},"
                            f"{kwargs['highs'][c][r]:.8f},"
                            f"{kwargs['lows'][c][r]:.8f}\n"
                        )
        elif self.parm.showMV == "origin":
            with open(self.parm.csv, "w") as fo:
                fo.write("legend,x,mvave,origin\n")
                for c, legend in enumerate(kwargs["legends"]):
                    for r in range(len(kwargs["data_list"][c])):
                        fo.write(
                            f"{legend},{kwargs['xdata_list'][c][r]:.8f},"
                            f"{kwargs['data_list'][c][r]:.8f},"
                            f"{kwargs['origins'][c][r]:.8f}\n"
                        )
        else:
            with open(self.parm.csv, "w") as fo:
                fo.write("legend,x,y\n")
                for c, legend in enumerate(kwargs["legends"]):
                    for r in range(len(kwargs["data_list"][c])):
                        fo.write(
                            f"{legend},{kwargs['xdata_list'][c][r]:.8f},"
                            f"{kwargs['data_list'][c][r]:.8f}\n"
                        )
        self.info(f"data has been dumped to {self.parm.csv} successfully")


class dat_matrix(Command):
    """
    Visualize a cpptraj .dat matrix (dense or long format) as a heatmap.

    Dense matrices are recognized by the numeric header following the row label
    column, and long format matrices are recognized by their three columns
    (i, j, value) or by a header like `#Res Res value`. The values are mapped to
    colors by the colormap of each engine.

    DIT supports matplotlib (imshow which is default, pcolormesh, 3d, contour),
    plotly (pcolormesh which is default, 3d, contour), and gnuplot (imshow which
    is default, 3d, contour). imshow is the default mode of matplotlib and is
    selected by NOT giving `-m`; the CLI does not accept `-m imshow` explicitly.
    The plotext engine is not supported by this command. The heatmap could be cut
    by `-xmin`, `-xmax`, `-ymin`, and `-ymax` (the pixel indexs of the matrix),
    and interpolation could be performed by `-ip`.

    A long-format csv file with columns `x,y,z` could be generated by `--csv`.

    :Parameters:
        -f, --input
                specify the input dat matrix file
        -o, --output (optional)
                specify the file name for saving figure
        -ns, --noshow (optional)
                whether not to show figures. When applied to gnuplot, DIT will
                generate a gnuplot input script
        -x, --xlabel (optional)
                specify the xlabel of figure
        -y, --ylabel (optional)
                specify the ylabel of figure
        -z, --zlabel (optional)
                specify the zlabel of figure
        -t, --title (optional)
                specify the title of figure
        -xs, --xshrink (optional)
                specify the shrink fold number of X values
        -ys, --yshrink (optional)
                specify the shrink fold number of Y values
        -zs, --zshrink (optional)
                specify the shrink fold number of Z values
        -xp, --xplus (optional)
                specify the addtion number of X values
        -yp, --yplus (optional)
                specify the addtion number of Y values
        -zp, --zplus (optional)
                specify the addtion number of Z values
        -xmin, --xmin (optional)
                specify the xmin index of matrix to show
        -xmax, --xmax (optional)
                specify the xmax index of matrix to show
        -ymin, --ymin (optional)
                specify the ymin index of matrix to show
        -ymax, --ymax (optional)
                specify the ymax index of matrix to show
        -zmin, --zmin (optional)
                specify the min value of colorbar to show
        -zmax, --zmax (optional)
                specify the max value of colorbar to show
        -m, --mode (optional)
                specify the mode of visualization: pcolormesh, 3d, contour;
                imshow is used by default if the mode is not specified
        -eg, --engine (optional)
                specify the plot engine: matplotlib (default), term (inline terminal image), plotly, gnuplot
        -cmap, --colormap (optional)
                specify the colormap for visualization
        -ip, --interpolation (optional)
                specify the interpolation method: linear, cubic, quintic for the
                modes except imshow of matplotlib
        -ipf, --interpolation_fold (optional)
                specify the multiple of interpolation
        --alpha (optional)
                specify the alpha of figure
        --x_precision (optional)
                specify the precision of X ticklabels
        --y_precision (optional)
                specify the precision of Y ticklabels
        --z_precision (optional)
                specify the precision of Z ticklabels
        --legend_location (optional)
                specify the location of legend, inside or outside
        --legend_ncol (optional)
                specify the number of columns of legends
        --colorbar_location (optional)
                specify the location of colorbar, available for matplotlib:
                left, top, bottom, right
        --x_numticks (optional)
                specify the number of X ticklabels
        --y_numticks (optional)
                specify the number of Y ticklabels
        --z_numticks (optional)
                specify the number of Z ticklabels
        --csv (optional)
                specify the csv file name for dumping the matrix in form (x, y, z)

    :Usage:
        dit dat_matrix -f matrix.dat
        dit dat_matrix -f matrix.dat -ns -o matrix.png
        dit dat_matrix -f uumatrix.dat -cmap jet
        dit dat_matrix -f rmsd.dat -m pcolormesh -cmap solar
        dit dat_matrix -f rmsd.dat -m 3d -x Frame -y Frame -z RMSD
        dit dat_matrix -f fel.dat -m contour -ip linear -ipf 5
        dit dat_matrix -f rmsd.dat -eg plotly -m 3d -cmap spectral
        dit dat_matrix -f rmsd.dat --csv matrix.csv
    """

    def __init__(self, parm: Parameters) -> None:
        self.parm = parm

    def __call__(self):
        if not self.parm.input:
            self.error("you must specify a dat matrix file to show")
        if len(self.parm.input) != 1:
            self.error("dat_matrix only supports one input file")
        datfile = self.parm.input[0]
        if not isinstance(datfile, str):
            self.error("files should be seperated by space not ,")

        dat = DAT(datfile)
        if dat.table_kind not in ["matrix", "long_matrix"]:
            self.error(f"{datfile} is not a matrix; use dat_show")
        self.file = dat

        xaxis = [x * self.parm.xshrink + self.parm.xplus for x in dat.xaxis]
        yaxis = [y * self.parm.yshrink + self.parm.yplus for y in dat.yaxis]
        value_matrix = [
            [value * self.parm.zshrink + self.parm.zplus for value in row]
            for row in dat.value_matrix
        ]

        ## top -> bottom ===>>> bottom to top, as the existing heatmap commands do
        yaxis.reverse()
        value_matrix.reverse()

        try:
            xaxis, yaxis, value_matrix = image_split(
                self.parm, xaxis, yaxis, value_matrix, self.info
            )
        except ValueError as err:
            self.error(str(err))

        interpolation = self.parm.interpolation
        ip_fold = self.parm.interpolation_fold
        mode = self.parm.mode
        ## the interpolation of matplotlib imshow is performed by imshow itself,
        ## while other modes and engines use scipy to do the interpolation
        imshow_matplotlib = self.parm.engine in ["matplotlib", "term"] and mode not in [
            "pcolormesh",
            "3d",
            "contour",
        ]
        do_interpolation = (
            interpolation is not None
            and not imshow_matplotlib
            and self.parm.engine in ["matplotlib", "term", "plotly", "gnuplot"]
        )
        if do_interpolation:
            try:
                xaxis, yaxis, value_matrix = interpolate_matrix(
                    xaxis, yaxis, value_matrix, interpolation, ip_fold
                )
            except ValueError as err:
                self.error(str(err))
        elif not imshow_matplotlib and self.parm.engine in [
            "matplotlib",
            "term",
            "plotly",
            "gnuplot",
        ]:
            xaxis = np.array(xaxis)
            yaxis = np.array(yaxis)
            value_matrix = np.array(value_matrix)

        xlabel = self.get_parm("xlabel") or (
            dat.data_heads[0] if dat.data_heads else ""
        )
        ylabel = self.get_parm("ylabel") or (
            dat.data_heads[0] if dat.data_heads else ""
        )
        zlabel = self.get_parm("zlabel") or (
            dat.data_heads[2]
            if dat.table_kind == "long_matrix" and len(dat.data_heads) > 2
            else ""
        )
        title = self.get_parm("title") or ""

        kwargs = {
            "data_list": value_matrix,
            "xdata_list": xaxis,
            "ydata_list": yaxis,
            "legends": [],
            "color_list": [],
            "fig_type": "Continuous",
            "zmin": self.parm.zmin,
            "zmax": self.parm.zmax,
            "xlabel": xlabel,
            "ylabel": ylabel,
            "zlabel": zlabel,
            "title": title,
            "x_precision": self.parm.x_precision,
            "y_precision": self.parm.y_precision,
            "z_precision": self.parm.z_precision,
            "x_numticks": self.parm.x_numticks,
            "y_numticks": self.parm.y_numticks,
            "z_numticks": self.parm.z_numticks,
            "alpha": self.parm.alpha,
            "legend_location": self.sel_parm(self.parm.legend_location, "outside"),
            "legend_ncol": self.parm.legend_ncol,
            "colorbar_location": self.parm.colorbar_location,
            "cmap": self.parm.colormap,
        }

        if self.parm.engine in ["matplotlib", "term"]:
            visualizers = {
                "matplotlib": {
                    "pcolormesh": PcolormeshMatplotlib,
                    "3d": ThreeDimensionMatplotlib,
                    "contour": ContourMatplotlib,
                    "imshow": ImshowMatplotlib,
                },
                "term": {
                    "pcolormesh": PcolormeshTerminal,
                    "3d": ThreeDimensionTerminal,
                    "contour": ContourTerminal,
                    "imshow": ImshowTerminal,
                },
            }
            if mode in ["pcolormesh", "3d", "contour"]:
                mode_key = mode
            else:
                kwargs["interpolation"] = interpolation
                mode_key = "imshow"
            visualizer = visualizers[self.parm.engine][mode_key]
            dispatch_visualizer(
                self.parm, {self.parm.engine: visualizer}, kwargs, self.error
            )
        elif self.parm.engine == "plotly":
            visualizer = {
                "3d": ThreeDimensionPlotly,
                "contour": ContourPlotly,
            }.get(mode, PcolormeshPlotly)
            dispatch_visualizer(self.parm, {"plotly": visualizer}, kwargs, self.error)
        elif self.parm.engine == "gnuplot":
            if mode not in ["3d", "contour"]:
                mode = "imshow"
            fig = ImshowGnuplot(mode, **kwargs)
            fig.final(self.parm.output, self.parm.noshow)
        elif self.parm.engine == "plotext":
            self.error("plotext engine is not supported for dat_matrix")
        else:
            self.error("wrong selection of plot engine")

        if self.parm.csv:
            self.parm.csv = self.check_output_exist(self.parm.csv)
            self.dump2csv(xaxis, yaxis, value_matrix)

    def dump2csv(self, xaxis, yaxis, value_matrix) -> None:
        """dump the matrix into a long-format csv file with columns `x,y,z`

        Args:
            xaxis (List[float]): the X data of the matrix
            yaxis (List[float]): the Y data of the matrix
            value_matrix (List[List[float]]): the Z values of the matrix
        """
        with open(self.parm.csv, "w") as fo:
            fo.write("x,y,z\n")
            for yi, yvalue in enumerate(yaxis):
                for xi, xvalue in enumerate(xaxis):
                    fo.write(
                        f"{xvalue:.8f},{yvalue:.8f},{value_matrix[yi][xi]:.8f}\n"
                    )
        self.info(f"data has been dumped to {self.parm.csv} successfully")
