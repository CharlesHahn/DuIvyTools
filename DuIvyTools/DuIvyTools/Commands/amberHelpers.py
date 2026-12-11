"""
amberHelpers module is part of DuIvyTools providing shared helpers for the Amber commands.

Only the cpptraj dat/agr commands use these helpers; the GROMACS commands keep
their own implementations.

Written by DuIvy and provided to you by GPLv3 license.
"""

import os
import sys
from typing import Any, Callable, List, Optional

import numpy as np
from scipy.interpolate import RectBivariateSpline

base = os.path.dirname(os.path.realpath(os.path.join(__file__, "..")))
if base not in sys.path:
    sys.path.insert(0, base)

from Visualizer.Visualizer_gnuplot import LineGnuplot
from Visualizer.Visualizer_matplotlib import LineMatplotlib
from Visualizer.Visualizer_plotext import LinePlotext
from Visualizer.Visualizer_plotly import LinePlotly
from Visualizer.Visualizer_terminal import LineTerminal


def flatten_legends(legends: Any) -> List[str]:
    """flatten the legends parsed by Parameters into a plain list of strings

    Args:
        legends (Any): the legends parameter of Parameters

    Returns:
        List[str]: the flattened legends
    """
    if legends is None:
        return []
    if isinstance(legends, str):
        return [legends]
    flattened = []
    for item in legends:
        if isinstance(item, list):
            flattened += [str(one) for one in item]
        else:
            flattened.append(str(item))
    return flattened


def slice_scale(
    values: List[float],
    shrink: float,
    plus: float,
    begin: Optional[int],
    end: Optional[int],
    dt: Optional[int],
) -> List[float]:
    """cut values by begin:end:dt and then apply the shrink/plus scaling

    Args:
        values (List[float]): the data to process
        shrink (float): the shrink fold number
        plus (float): the addition number
        begin (Optional[int]): the begin index (include)
        end (Optional[int]): the end index (not include)
        dt (Optional[int]): the index step

    Returns:
        List[float]: the cut and scaled data
    """
    return [value * shrink + plus for value in values[begin:end:dt]]


def make_line_kwargs(
    parm,
    data_list: List[List[float]],
    xdata_list: List[List[float]],
    legends: List[str],
    highs: Optional[List[List[float]]] = None,
    lows: Optional[List[List[float]]] = None,
    origins: Optional[List[List[float]]] = None,
    xlabel: str = "",
    ylabel: str = "",
    title: str = "",
) -> dict:
    """build the keyword arguments shared by the Line* visualizers

    Args:
        parm: the Parameters (or a mock) of the command
        data_list (List[List[float]]): the Y data of each series
        xdata_list (List[List[float]]): the X data of each series
        legends (List[str]): the legend of each series
        highs (Optional[List[List[float]]]): the high values of intervals
        lows (Optional[List[List[float]]]): the low values of intervals
        origins (Optional[List[List[float]]]): the original data of moving averages
        xlabel (str): the X label of figure
        ylabel (str): the Y label of figure
        title (str): the title of figure

    Returns:
        dict: the keyword arguments for the Line* visualizers
    """
    return {
        "data_list": data_list,
        "xdata_list": xdata_list,
        "legends": legends,
        "xmin": parm.xmin,
        "xmax": parm.xmax,
        "ymin": parm.ymin,
        "ymax": parm.ymax,
        "xlabel": xlabel,
        "ylabel": ylabel,
        "title": title,
        "x_precision": parm.x_precision,
        "y_precision": parm.y_precision,
        "x_numticks": parm.x_numticks,
        "y_numticks": parm.y_numticks,
        "highs": highs if highs is not None else [],
        "lows": lows if lows is not None else [],
        "origins": origins if origins is not None else [],
        "alpha": parm.alpha if parm.alpha is not None else 0.4,
        "legend_location": (
            parm.legend_location if parm.legend_location is not None else "inside"
        ),
        "legend_ncol": parm.legend_ncol if parm.legend_ncol is not None else 1,
    }


def dispatch_line(parm, kwargs: dict) -> None:
    """draw and save a line figure with the engine specified by parm.engine

    Args:
        parm: the Parameters (or a mock) of the command
        kwargs (dict): the keyword arguments for the Line* visualizers

    Raises:
        ValueError: if the engine is not supported
    """
    if parm.engine == "matplotlib":
        line = LineMatplotlib(**kwargs)
    elif parm.engine == "term":
        line = LineTerminal(**kwargs)
    elif parm.engine == "plotly":
        line = LinePlotly(**kwargs)
    elif parm.engine == "plotext":
        line = LinePlotext(**kwargs)
    elif parm.engine == "gnuplot":
        line = LineGnuplot(**kwargs)
    else:
        raise ValueError("wrong selection of plot engine")
    line.final(parm.output, parm.noshow)


def image_split(
    parm,
    xaxis: List[float],
    yaxis: List[float],
    value_matrix: List[List[float]],
    info: Optional[Callable[[str], None]] = None,
) -> List:
    """cut the matrix image by xmin, xmax, ymin, and ymax

    Args:
        parm: the Parameters (or a mock) of the command
        xaxis (List[float]): xaxis data
        yaxis (List[float]): yaxis data
        value_matrix (List[List[float]]): image value matrix
        info (Optional[Callable[[str], None]]): the callback for progress messages

    Returns:
        List: xaxis, yaxis and value_matrix after cutting

    Raises:
        ValueError: if the matrix size is unequal or the cut image is empty
    """
    if parm.xmin is not None and not isinstance(parm.xmin, int):
        parm.xmin = int(parm.xmin)
    if parm.xmax is not None and not isinstance(parm.xmax, int):
        parm.xmax = int(parm.xmax)
    if parm.ymin is not None and not isinstance(parm.ymin, int):
        parm.ymin = int(parm.ymin)
    if parm.ymax is not None and not isinstance(parm.ymax, int):
        parm.ymax = int(parm.ymax)

    if len(xaxis) != len(value_matrix[0]) or len(yaxis) != len(value_matrix):
        raise ValueError(
            f"unequal size detected in image splitting: xaxis ({len(xaxis)}), yaxis ({len(yaxis)}), value_matrix ({len(value_matrix[0])}*{len(value_matrix)})"
        )

    if parm.xmin is None:
        parm.xmin = 0
    if parm.xmax is None:
        parm.xmax = len(xaxis)
    if parm.ymin is None:
        parm.ymin = 0
    if parm.ymax is None:
        parm.ymax = len(yaxis)

    xmin, xmax = parm.xmin, parm.xmax
    ymin, ymax = parm.ymin, parm.ymax
    xaxis = xaxis[xmin:xmax]
    for y, _ in enumerate(yaxis):
        value_matrix[y] = value_matrix[y][xmin:xmax]
    value_matrix.reverse()  # from bottom to top
    yaxis.reverse()
    value_matrix = value_matrix[ymin:ymax]
    yaxis = yaxis[ymin:ymax]
    value_matrix.reverse()  # from top to bottom
    yaxis.reverse()

    if len(xaxis) < 1 or len(yaxis) < 1:
        raise ValueError(
            f"the image ({len(xaxis)}*{len(yaxis)}) less than 1 dimensions, unable to draw"
        )
    if info is not None:
        info(
            f"cutting image by x_index in range [{xmin}, {xmax}), y_index in range [{ymin}, {ymax})"
        )
        info(
            f"cutting image by xaxis in range [{xaxis[0]}, {xaxis[-1]}], yaxis in range [{yaxis[-1]}, {yaxis[0]}]"
        )

    return xaxis, yaxis, value_matrix


def interpolate_matrix(
    xaxis: List[float],
    yaxis: List[float],
    matrix: List[List[float]],
    method: str,
    ip_fold: int,
) -> List:
    """perform the interpolation of matrix data with RectBivariateSpline

    Args:
        xaxis (List[float]): the X data
        yaxis (List[float]): the Y data
        matrix (List[List[float]]): the matrix values
        method (str): method for interpolation, linear, cubic or quintic
        ip_fold (int): the multiple of interpolation

    Returns:
        List: x_new, y_new and matrix_new after interpolation

    Raises:
        ValueError: if the interpolation method is not supported
    """
    kind_map = {"linear": 1, "cubic": 3, "quintic": 5}
    if method not in kind_map:
        raise ValueError(
            f"interpolation method '{method}' is not supported. "
            f"Supported methods: {', '.join(kind_map.keys())}"
        )
    k = kind_map[method]

    ## RectBivariateSpline requires strictly increasing x and y
    ## yaxis may be descending (high to low) or ascending depending on caller
    if np.all(np.diff(yaxis) < 0):
        yaxis = yaxis[::-1]
        matrix = matrix[::-1]

    ## xaxis/yaxis may contain duplicate values (e.g. when length > pixels),
    ## deduplicate while keeping corresponding matrix rows/columns
    x_arr = np.array(xaxis)
    x_unique, x_idx = np.unique(x_arr, return_index=True)
    x_idx_sorted = np.sort(x_idx)
    xaxis_clean = x_arr[x_idx_sorted]
    matrix_np = np.array(matrix)
    matrix_cols = matrix_np[:, x_idx_sorted]

    y_arr = np.array(yaxis)
    y_unique, y_idx = np.unique(y_arr, return_index=True)
    y_idx_sorted = np.sort(y_idx)
    yaxis_clean = y_arr[y_idx_sorted]
    matrix_clean = matrix_cols[y_idx_sorted, :]

    ## RectBivariateSpline expects z transposed relative to interp2d
    ip_func = RectBivariateSpline(xaxis_clean, yaxis_clean, matrix_clean.T, kx=k, ky=k)

    x_new = np.linspace(np.min(xaxis), np.max(xaxis), ip_fold * len(xaxis))
    y_new = np.linspace(np.min(yaxis), np.max(yaxis), ip_fold * len(yaxis))

    ## transpose result back to match original orientation
    matrix_new = ip_func(x_new, y_new).T
    return x_new, y_new, matrix_new
