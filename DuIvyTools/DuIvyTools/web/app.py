"""
app module is part of DuIvyTools. This module is the transport layer of the local
web interface: the FastAPI application factory, the routes, the response headers
and the three error channels.

The interface is a workbench with the DIT commands on the left and the
parameters of the selected command plus the one button that runs it on the right.
Plotting commands draw a figure; plain commands (``figure=False``) print text or
write a file, so their result area is a log pane plus the download list. The right column has two tabs: the command options of the selected
command, and the Plot style sheet of the session. The style sheet is edited
through ``POST /api/style`` (state only) and is written into a matplotlib run
directory as ``{preset}.mplstyle`` when a run starts, where DIT's own
``load_style()`` picks it up; a plotly run ignores the sheet and writes one
interactive ``.html`` file instead. The file area is path driven: every input row is one absolute path
the user browsed through the native dialog (picker mode), through the browser
dialog backed by ``fsbrowse.py`` (server mode), dropped onto the page (a copy is
stored under ``<runs>/uploads``) or typed by hand. Several commands take more
than one file, so the rows are a list the user adds to and removes from, much
like ``-c``. A command is chosen by navigating to ``/?command=<name>``; the
browser edits the form locally and ``static/app.js`` posts one
``POST /api/render`` when the user clicks that button. Nothing is drawn on page
load: the user picks the command, the paths and the options first.

It is deliberately thin glue. Everything the interface knows lives in ``core.py``
(pure functions: schema, argv, validation and artifact scanning), the header
reader that pre-fills the form lives in ``inspect.py``, the directory listing
lives in ``fsbrowse.py`` and the native dialog in ``picker.py``, and every side
effect lives in ``jobs.py`` (the subprocess runner). No request parses a whole
input: ``POST /api/inspect`` reads file headers only, and the command line stays
the only thing that reads a file completely.

Two invariants are enforced here rather than in the templates:

* INV-5 -- a GET handler never starts a process and never writes a file. The only
  write paths are ``POST /api/render`` (one run directory inside the runs root),
  ``POST /api/upload`` (one copy under ``<runs>/uploads``) and
  ``POST /api/job/{id}/cancel`` (no file at all).
* The right column is the only place a parameter is rendered, and ``-f`` / ``-o``
  are never among them: the input rows own ``-f`` and the web layer owns the
  figure path (``build_argv`` always redirects ``-o`` into the per-job run
  directory), so a field for either would silently lie.

Run directory lifecycle: everything ``dit web`` writes lives in
``<cwd>/DIT_web_run`` (or the explicit ``--runs`` root). The directory is created
and marked at start up, the leftovers of an interrupted session are cleared
there, and the whole tree -- uploaded copies included -- is removed again when
the application shuts down.

Template contract (variable names ``workbench.html`` relies on):

* ``spec``, ``input_kind`` (the primary family), ``input_kinds`` (every family
  the file area and the dialogs accept), ``input_hint`` (the rendered suffix
  hint), ``input_required`` (``False`` lets the file area stay empty),
  ``browse_mode``, ``browse_start``, ``values`` (the
  argparse defaults of the command), ``placeholders``, ``columns_shared``;
* ``visible_params`` / ``advanced_params`` (``ParamSpec`` objects, data tier
  first), plus ``engines``, ``engine_formats``, ``default_engine`` and
  ``mode_options`` (the engine switch contract of a figure command);
* ``commands`` (the left column entries), ``page_notice`` (a banner the plain
  command may need, empty otherwise), ``error``;
* ``param_docs`` (the merged bilingual entry of every rendered parameter, keyed
  by name) and ``command_guides`` (every command guide, injected as JSON);
* ``error.html``: ``code``, ``message``.

``GET /`` is the stable entry point; the packaged templates are required assets,
and a missing one is reported as a broken install rather than papered over by a
second, in-module UI.

Written by DuIvy and provided to you by GPLv3 license.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import mimetypes
import os
import secrets
import shutil
import socket
import threading
import uuid
import webbrowser
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.templating import Jinja2Templates

from . import core, docs, formats, fsbrowse, inspect, mplstyle, picker
from .jobs import Job, JobManager, RUN_MARKER_NAME, Spawn
from .picker import pick_file, picker_available

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

APP_TITLE = "DuIvyTools Web"

WEB_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"

#: Templates the pages cannot be built without; a missing one is a broken
#: install (``package_data``), so start-up says so instead of degrading.
REQUIRED_TEMPLATES = ("base.html", "workbench.html", "_style.html", "error.html")
MISSING_TEMPLATE = "missing template: {}"

#: Everything the web layer writes lives in this directory, resolved against the
#: directory ``dit web`` was started in when the application is built.
RUNS_DIR_NAME = "DIT_web_run"

#: Probe written (and removed again) to prove the runs root is really writable
#: before anything else happens, instead of failing when the user clicks Draw.
#: The ownership marker itself (``RUN_MARKER_NAME``) lives in ``jobs.py``, whose
#: retention delete reads it too.
RUN_PROBE_NAME = ".dit_web_probe"

_LOGGER = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8888
PORT_SCAN_LIMIT = 10
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
WILDCARD_HOSTS = frozenset({"0.0.0.0", "::", ""})
TOKEN_COOKIE = "dit_token"
TOKEN_BYTES = 16
BROWSER_DELAY = 0.5

#: Command the workbench opens on when ``?command=`` is absent.
DEFAULT_COMMAND = "xvg_show"

#: Notice rendered above the workbench when a plain command offers no choice at
#: all, e.g. ``mdp_gen`` in an install whose ``data/mdps`` tree is missing.
NO_MDP_TEMPLATES = (
    "No .mdp template was found in data/mdps: mdp_gen cannot generate a file."
)

#: ``find_center`` asks DIT for a group name only when an index file is given;
#: the page points at ``ndx_show`` so the user can look the names up first.
FIND_CENTER_GROUP_NOTICE = (
    "With an .ndx file, fill Group with a group name or number. Run ndx_show"
    " first if you do not know the names."
)

#: Style preset a session opens on: the DIT sheet. ``custom`` therefore starts
#: out equal to DIT, and the shipped names are the ones the panel offers.
DEFAULT_STYLE_PRESET = "DIT"
STYLE_PRESET_NAMES: tuple[str, ...] = mplstyle.PRESET_NAMES + (
    mplstyle.CUSTOM_PRESET,
)

#: Fields the parameter panel never renders. ``-f`` belongs to the path rows of
#: the file area. ``-o`` is hidden for a figure command (``build_argv`` owns the
#: figure path) and for a ``requires_output`` plain command (``build_argv`` owns
#: ``output_name``); the plain commands that do render it (``xvg_ave``,
#: ``mdp_gen``, ``show_style``) declare their own field.
HIDDEN_PARAMS = frozenset({"input"})

#: Rendering order of the visible tiers: what the figure *is* comes first, the
#: annotations it only carries come second.
TIER_ORDER = {"data": 0, "label": 1}

#: Placeholder hints for the free-text fields whose meaning is easy to miss.
_COLORMAP_CACHE: dict[str, bytes] = {}

PLACEHOLDERS: dict[str, str] = {
    "colormap": "leave empty for the default colormap",
    "legends": "one legend per selected column",
    "additional_list": "e.g. 200",
    "interpolation": "e.g. cubic",
}

#: Commands whose CLI substitutes a fixed caption for a blank ``-t``. The
#: placeholder repeats that caption, so an empty title field says what the
#: figure will really be called instead of looking like an unnamed figure.
TITLE_PLACEHOLDERS: dict[str, str] = {
    "xvg_compare": "XVG Comparison",
    "xvg_box_compare": "XVG box comparison",
    "xvg_ave_bar": "XVG ave bar comparison",
}

#: Command -> parameter -> the ``-m`` / mode values that parameter applies to.
#: The page hands this to the client so a mode driven field can be disabled
#: instead of silently ignored by the CLI. It is transport metadata, not a
#: second copy of the schema: ``core.ParamSpec.param_modes`` covers the plain
#: ``-m`` cases, while this table adds the two commands whose controlling value
#: is not ``-m`` (``xvg_compare`` reads ``-smv``, ``xvg_show_distribution`` has
#: an empty mode for the histogram) and keeps the frozen contract in one place.
MODE_DEPENDENCIES: dict[str, dict[str, tuple[str, ...]]] = {
    "xvg_compare": {
        "windowsize": ("origin", "CI", "SD", "SE"),
        "confidence": ("CI",),
        "alpha": ("CI", "SD", "SE"),
    },
    "xvg_show_distribution": {"additional_list": ("",)},
    "xpm_show": {"interpolation_fold": ("pcolormesh", "3d", "contour")},
}

#: Modes each plotting engine offers, sent to the client as ``mode_options``.
#: The empty string is the engine's own default: matplotlib draws ``imshow``,
#: plotly falls back on ``pcolormesh``. Only ``xpm_show`` needs the mapping.
ENGINE_MODE_OPTIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "xpm_show": {
        core.DEFAULT_ENGINE: ("", "pcolormesh", "3d", "contour"),
        "plotly": ("", "pcolormesh", "3d", "contour"),
    }
}

#: Hint rendered under ``-c``. It is a UI note, not a replacement for the help
#: text: the panel offers the columns of the inspected files, and this line only
#: explains the spelling of a hand typed row.
COLUMNS_HINT = "One row per file, comma separated, e.g. 1,2 or 3"

#: Browse modes. ``picker`` shows the native dialog through ``picker.py``;
#: ``server`` lists directories over ``GET /api/list`` and lets the page render
#: its own dialog. ``serve()`` decides once, from the bind address and the host.
BROWSE_MODES = frozenset({"picker", "server"})
DEFAULT_BROWSE_MODE = "server"
DEFAULT_BROWSE_KIND = "xvg"

#: Uploaded copies live below the runs root, so the existing shutdown delete of
#: that tree removes them without a second lifecycle to maintain. The accepted
#: suffixes are derived from ``core.INPUT_SUFFIXES``, i.e. exactly the families
#: a web command can read.
UPLOAD_DIR_NAME = "uploads"
UPLOAD_SUFFIXES: tuple[str, ...] = tuple(
    suffix
    for kind, suffixes in core.INPUT_SUFFIXES.items()
    if kind != "none"
    for suffix in suffixes
)
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
UPLOAD_DIR_TOKEN_LENGTH = 8

RUN_DIR_TOKEN_LENGTH = 8

GZIP_MINIMUM_SIZE = 1024
API_PREFIX = "/api/"
DOWNLOAD_PREFIX = "/download/"
STATIC_PREFIX = "/static/"

STATIC_CACHE_CONTROL = "no-cache"
PAGE_CACHE_CONTROL = "no-store"
ARTIFACT_CACHE_CONTROL = "private, max-age=31536000, immutable"

#: The colour strips are a pure function of the name, so they never change.
COLORMAP_PREFIX = "/api/colormap/"
COLORMAP_STEPS = 256
COLORMAP_HEIGHT = 8
UNKNOWN_COLORMAP = "unknown colormap: {}"

#: Sandboxing headers every response carries (set without overriding handlers).
SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

STATUS_INTERNAL_ERROR = 500
STATUS_UNAUTHORIZED = 401
STATUS_TOO_LARGE = 413
STATUS_UNPROCESSABLE = 422
ELAPSED_DECIMALS = 1

#: How many recent jobs ``GET /api/jobs`` reports, newest first.
JOBS_HISTORY_LIMIT = 20

INTERNAL_ERROR = "internal error"
JOB_NOT_FOUND = "job not found"
TOKEN_REQUIRED = "token required"
RUNS_NOT_WRITABLE = "current directory is not writable: {}"
RUNS_NOT_A_DIRECTORY = "run directory is not a directory: {}"
RUNS_NOT_OURS = (
    "refusing to touch {}: the directory exists and was not created by dit web"
    " (marker {} is missing)"
)
DOWNLOAD_FALLBACK_NAME = "download"
UNKNOWN_COMMAND = "unknown command: {}"
UNKNOWN_STYLE_PRESET = "unknown style preset: {}"
MISSING_FILE = "file not found: {}"
BAD_BODY = "request body is not valid JSON"
BAD_FORM = "form must be an object"
BAD_FILES = "files must be a list of file paths"
NO_FILES = "select at least one file"
ONE_FILE_ONLY = "this command takes one file; {} were given"
NO_CHART = "this job has no image artifact"
PLOTLY_NO_IMSHOW = (
    "xpm_show: the plotly engine does not support imshow;"
    " use pcolormesh, 3d or contour"
)
COLUMN_MISMATCH = "fill one column row per file ({} files)"
COLUMNS_ONE_LINE = "this field holds one expression; {} rows were given"
DSSP_COLUMNS_INVALID = (
    "cannot read the residue expression {!r}; use 1-933, 1-10-2, a comma"
    " separated list, or one number"
)
DSSP_COLUMNS_COUNT = "expected {} residue labels, got {} from {!r}"
FIND_CENTER_GROUP_UNKNOWN = "unknown index group {!r}; available groups: {}"

#: How many known group names the find_center error prints before eliding.
NDX_GROUP_SAMPLE = 10

NO_UPLOAD = "no file was uploaded"
BAD_UPLOAD_NAME = "invalid upload file name"
UPLOAD_TOO_LARGE = "file exceeds 200 MB: {}"
UPLOAD_TOO_LARGE_REQUEST = "upload request exceeds {} MB".format(
    MAX_UPLOAD_BYTES // (1024 * 1024)
)
UPLOAD_FAILED = "cannot save the uploaded file: {}"
UPLOAD_TYPE = "file type must be: {}"


# --------------------------------------------------------------------------- #
# Application context
# --------------------------------------------------------------------------- #


@dataclass
class _Context:
    """The per-application pieces every route needs.

    ``style_preset`` and ``style_values`` are the session state of the Plot
    style tab: one sheet per application, shared by every page it serves, and
    protected by ``style_lock`` because ``POST /api/style`` writes it while a
    render reads the same values to write the run directory sheet.

    ``last_browse_dir`` is the last directory the user browsed in the server
    dialog or picked a file from in the native one; both open there next time.
    ``browse_lock`` guards that read-modify-write because request threads may
    browse at the same time. It is separate from ``style_lock`` on purpose: the
    two pieces of state have no reason to make each other wait.
    """

    store: dict[str, Any]
    manager: JobManager
    runs_root: Path
    templates: Jinja2Templates
    browse_mode: str
    browse_start: str
    browse_root: str
    style_preset: str
    style_values: dict[str, str]
    style_lock: threading.Lock
    last_browse_dir: str = ""
    browse_lock: threading.Lock = field(default_factory=threading.Lock)


def create_app(
    runs_dir: str | None = None,
    *,
    browse_mode: str = DEFAULT_BROWSE_MODE,
    browse_start: str = "",
    browse_root: str = "",
    token: str = "",
    spawn: Spawn | None = None,
) -> FastAPI:
    """Build the DIT web application.

    Args:
        runs_dir: root of the per-job scratch directories. ``None`` means
            ``<current working directory>/DIT_web_run``, resolved once here so a
            later change of the process working directory cannot move it. The
            directory is created (or adopted) and marked immediately, and the
            leftovers of an interrupted session are cleared.
        browse_mode: ``"picker"`` (native dialog) or ``"server"`` (browser
            listing). It only reaches the template, which branches on it; the
            server itself accepts both API routes.
        browse_start: directory ``GET /api/list`` opens on when ``?path=`` is
            empty and the last browsed directory is not usable (the first
            browse, a removed directory, or one outside ``browse_root``). Empty
            means the current working directory, resolved once here so a later
            chdir cannot move the browse start under the user.
        browse_root: when set, the browse dialog cannot leave this directory and
            a path outside it is refused. Empty means the whole filesystem,
            which is what a loopback binding defaults to.
        token: access token; empty disables the guard (loopback use only).
        spawn: subprocess factory. Injected by tests so that no real command is
            started; production leaves it to ``JobManager``.

    Returns:
        FastAPI: the configured application. ``app.state.store`` is the server
        side state dict, ``app.state.runs_root`` the scratch root.

    Raises:
        ValueError: ``browse_mode`` is not one of ``BROWSE_MODES``.
        RuntimeError: the runs root is a file, holds data this process did not
            create, or cannot be written.
    """
    if browse_mode not in BROWSE_MODES:
        raise ValueError(f"unsupported browse mode: {browse_mode}")
    runs_root = _runs_root(runs_dir)
    _prepare_runs_root(runs_root)
    context = _Context(
        store=_new_store(),
        manager=JobManager(runs_root, spawn=spawn),
        runs_root=runs_root,
        templates=_templates(),
        browse_mode=browse_mode,
        browse_start=_browse_start(browse_start or browse_root),
        browse_root=os.path.realpath(browse_root) if browse_root else "",
        style_preset=DEFAULT_STYLE_PRESET,
        style_values=mplstyle.load_preset(DEFAULT_STYLE_PRESET),
        style_lock=threading.Lock(),
    )
    context.store["jobs"] = context.manager
    application = FastAPI(
        title=APP_TITLE,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan(context.manager, runs_root),
    )
    application.state.ctx = context
    application.state.store = context.store
    application.state.runs_root = runs_root
    application.add_middleware(GZipMiddleware, minimum_size=GZIP_MINIMUM_SIZE)
    if token:
        _install_token_guard(application, token)
    _install_response_headers(application)
    _register_routes(application)
    _register_error_handlers(application)
    _mount_static(application)
    return application


def _new_store() -> dict[str, Any]:
    """Create the server side state: the job table and the state lock."""
    return {"jobs": None, "lock": threading.RLock()}


def _browse_root(root_arg: str) -> str:
    """The directory browsing is confined to, or "" for no boundary.

    Only an explicit ``--root`` confines the dialog. Binding to a wildcard
    address is how a WSL session reaches the browser of its Windows host, so it
    must not silently turn into "you may only see this folder"; the start up
    banner says when the whole filesystem is reachable instead.
    """
    return os.path.realpath(os.path.expanduser(root_arg)) if root_arg else ""


def _browse_start(browse_start: str) -> str:
    """The directory the browse dialog opens on: explicit path or the cwd."""
    return os.path.realpath(os.path.expanduser(browse_start or os.getcwd()))


def _browse_origin(context: _Context) -> str:
    """The directory the next browse opens on: the last one, else the start.

    A remembered directory is reused only while it still exists and stays inside
    ``browse_root``, so a ``--root`` session can never be moved outside by a
    stale entry (or by a directory that was removed since it was visited).
    """
    with context.browse_lock:
        remembered = context.last_browse_dir
    if remembered and _inside_browse_root(context, remembered):
        if os.path.isdir(remembered):
            return remembered
    return context.browse_start


def _remember_browse_dir(context: _Context, path: str) -> None:
    """Remember the directory to open next time; ignore unusable paths.

    ``path`` names the directory itself or one file inside it (a picked file
    remembers its parent). A path that does not exist, or that falls outside
    ``browse_root``, leaves the previous memory untouched so ``--root`` keeps
    its meaning.
    """
    directory = _browse_directory(path)
    if not directory or not _inside_browse_root(context, directory):
        return
    with context.browse_lock:
        context.last_browse_dir = directory


def _browse_directory(path: str) -> str:
    """The absolute directory one submitted path names; "" when it is unknown."""
    raw = os.path.expanduser(str(path or "").strip())
    if not raw:
        return ""
    absolute = os.path.realpath(raw)
    if os.path.isdir(absolute):
        return absolute
    if os.path.isfile(absolute):
        return os.path.dirname(absolute)
    return ""


def _inside_browse_root(context: _Context, directory: str) -> bool:
    """Whether a directory is still reachable under the configured browse root."""
    root = context.browse_root
    if not root:
        return True
    if directory == root:
        return True
    boundary = root if root.endswith(os.sep) else root + os.sep
    return directory.startswith(boundary)


def _runs_root(runs_dir: str | None) -> Path:
    """The scratch root: ``--runs`` when given, else ``<cwd>/DIT_web_run``."""
    if runs_dir:
        return Path(os.path.realpath(str(runs_dir)))
    return Path(os.path.realpath(str(Path.cwd() / RUNS_DIR_NAME)))


def _prepare_runs_root(runs_root: Path) -> None:
    """Adopt an own leftover, prove the directory is writable, write the marker.

    A non-empty directory without the marker is refused instead of wiped, so a
    mistyped ``--runs`` can never clear somebody else's data. An empty directory
    is adopted: there is nothing in it to lose.
    """
    marker = runs_root / RUN_MARKER_NAME
    if runs_root.exists():
        if not runs_root.is_dir():
            raise RuntimeError(RUNS_NOT_A_DIRECTORY.format(runs_root))
        if not marker.is_file() and any(runs_root.iterdir()):
            raise RuntimeError(RUNS_NOT_OURS.format(runs_root, RUN_MARKER_NAME))
        _clear_directory(runs_root)
    try:
        runs_root.mkdir(parents=True, exist_ok=True)
        probe = runs_root / RUN_PROBE_NAME
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        marker.write_text(f"{os.getpid()}\n", encoding="utf-8")
    except OSError as error:
        raise RuntimeError(
            f"{RUNS_NOT_WRITABLE.format(runs_root)} ({error})"
        ) from None


def _clear_directory(path: Path) -> None:
    """Remove everything inside ``path``; the directory itself stays."""
    for entry in path.iterdir():
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        except OSError as error:
            _LOGGER.warning("could not clear %s: %s", entry, error)


def _remove_runs_root(runs_root: Path) -> None:
    """Delete the whole runs tree, but never a tree this session did not create."""
    if not (runs_root / RUN_MARKER_NAME).is_file():
        _LOGGER.warning("refusing to remove %s: marker is missing", runs_root)
        return
    try:
        shutil.rmtree(runs_root)
    except OSError as error:
        _LOGGER.warning("could not remove the run directory %s: %s", runs_root, error)


def _templates() -> Jinja2Templates:
    """Load the packaged templates, refusing to start without them."""
    missing = [
        name for name in REQUIRED_TEMPLATES if not (TEMPLATE_DIR / name).is_file()
    ]
    if missing:
        raise RuntimeError(MISSING_TEMPLATE.format(", ".join(missing)))
    return Jinja2Templates(directory=str(TEMPLATE_DIR))


def _mount_static(application: FastAPI) -> None:
    """Serve the vendored assets; skipped while the asset directory is absent."""
    if STATIC_DIR.is_dir():
        application.mount(
            "/static", StaticFiles(directory=str(STATIC_DIR)), name="static"
        )


def _lifespan(manager: JobManager, runs_root: Path) -> Callable[[FastAPI], Any]:
    """Build the lifespan that stops every job, then removes the runs root."""

    @asynccontextmanager
    async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
        yield
        manager.shutdown()
        _remove_runs_root(runs_root)

    return lifespan


def _context(request: Request) -> _Context:
    """Read the application context off the shared application state."""
    return request.app.state.ctx


# --------------------------------------------------------------------------- #
# Middleware
# --------------------------------------------------------------------------- #


def _install_response_headers(application: FastAPI) -> None:
    """Add the sandboxing headers and the per-prefix caching policy."""

    @application.middleware("http")
    async def headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        response.headers.setdefault(
            "Cache-Control", _cache_control(request.url.path)
        )
        return response


def _cache_control(path: str) -> str:
    """Caching policy: assets revalidate, pages never cache, artifacts immortal."""
    if path.startswith(STATIC_PREFIX):
        return STATIC_CACHE_CONTROL
    if path.startswith(DOWNLOAD_PREFIX):
        return ARTIFACT_CACHE_CONTROL
    return PAGE_CACHE_CONTROL


def _install_token_guard(application: FastAPI, token: str) -> None:
    """Require the access token on every request (non loopback bindings only)."""

    @application.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        supplied = request.query_params.get("token") or request.cookies.get(
            TOKEN_COOKIE
        )
        if not _token_matches(token, supplied):
            return _error_response(request, STATUS_UNAUTHORIZED, TOKEN_REQUIRED)
        response = await call_next(request)
        if request.query_params.get("token"):
            response.set_cookie(
                TOKEN_COOKIE, token, httponly=True, samesite="strict", path="/"
            )
        return response


def _token_matches(expected: str, supplied: str | None) -> bool:
    """Compare the token in constant time (missing credentials never match)."""
    if not supplied:
        return False
    return secrets.compare_digest(expected.encode(), supplied.encode())


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #


def _register_routes(application: FastAPI) -> None:
    """Attach every route of the interface, in page / api order."""
    application.add_api_route("/", _index, methods=["GET"])
    application.add_api_route("/api/render", _api_render, methods=["POST"])
    application.add_api_route("/api/style", _api_style, methods=["POST"])
    application.add_api_route("/api/inspect", _api_inspect, methods=["POST"])
    application.add_api_route("/api/list", _api_list, methods=["GET"])
    application.add_api_route("/api/pick", _api_pick, methods=["POST"])
    application.add_api_route("/api/upload", _api_upload, methods=["POST"])
    application.add_api_route(
        COLORMAP_PREFIX + "{name}.png", _api_colormap, methods=["GET"]
    )
    application.add_api_route("/api/jobs", _api_jobs, methods=["GET"])
    application.add_api_route("/api/job/{job_id}", _api_job, methods=["GET"])
    application.add_api_route(
        "/api/job/{job_id}/log", _api_job_log, methods=["GET"]
    )
    application.add_api_route(
        "/api/job/{job_id}/cancel", _api_cancel, methods=["POST"]
    )
    application.add_api_route("/chart/{job_id}", _chart, methods=["GET"])
    application.add_api_route(
        "/download/{job_id}/{name:path}", _download, methods=["GET"]
    )


def _index(request: Request) -> Response:
    """The workbench page: command from the left column, empty path rows.

    Everything is resolved from the query string, so a refresh, a bookmark or a
    middle click on a command all land on the same view. The input rows stay
    empty: the page never reads a file, and the user chooses the paths after
    seeing which parameters the command takes. Rendering is left to the button.
    """
    context = _context(request)
    spec = _resolve_command(request.query_params.get("command"))
    payload = _page_context(context, request)
    payload.update(_workbench_model(spec))
    payload.update(_style_model(context))
    payload.update(
        {
            "spec": spec,
            "input_kind": core.input_kind_of(spec),
            "input_kinds": list(core.input_kinds_of(spec)),
            "input_hint": " / ".join(
                "." + kind for kind in core.input_kinds_of(spec)
                if kind != "none"
            ),
            "input_required": spec.input_required,
            "input_note": spec.input_note,
            "page_notice": _page_notice(spec),
            "commands": _command_rows(spec.name),
            "columns_hint": COLUMNS_HINT,
            "param_docs": _param_docs(spec),
            "command_guides": docs.command_guides(),
        }
    )
    return context.templates.TemplateResponse(request, "workbench.html", payload)


def _resolve_command(raw: str | None) -> core.CommandSpec:
    """Resolve ``?command=``, refusing a name the web layer does not run."""
    name = (raw or "").strip() or DEFAULT_COMMAND
    spec = core.COMMANDS.get(name)
    if spec is None:
        raise HTTPException(status_code=404, detail=UNKNOWN_COMMAND.format(name))
    return spec


def _accepts_multiple(spec: core.CommandSpec) -> bool:
    """Tell whether the file area may hand this command several rows.

    A multi-file figure command takes a list of files; a multi-family command
    (``find_center`` reads a gro file plus an optional ndx file) needs one row
    per family, so it also grows the list even though it draws no figure.
    """
    return spec.multi_file or len(spec.input_kinds) > 1


def _command_rows(current: str) -> list[dict[str, Any]]:
    """The left column entries, in the global figure-first order.

    ``core.COMMAND_ORDER`` puts every plotting command before every plain one,
    each half keeping the declared catalogue order; the sidebar therefore opens
    on the drawing commands and ends with the plain pilots. ``group`` still
    classifies the entry for ``data-group`` styling, but it is no longer the
    render order, so a plain command cannot split a run of plotting commands.

    The href only carries the command: the input paths live in the form of the
    page, and switching command keeps whatever the user already typed, because
    that is client side state. ``summary`` and ``example`` feed the hover tip of
    one entry; both are English help strings of the CLI.
    """
    rows: list[dict[str, Any]] = []
    for name in core.COMMAND_ORDER:
        spec = core.COMMANDS[name]
        rows.append(
            {
                "name": name,
                "label": spec.label,
                "summary": spec.summary,
                "example": spec.example,
                "group": spec.group,
                "active": name == current,
            }
        )
    return rows


def _page_notice(spec: core.CommandSpec) -> str:
    """The page level warning of one command, empty when it has none.

    ``find_center`` always says how the group is chosen, because the form field
    is meaningless until an index file is added. ``mdp_gen`` can only offer the
    templates that were found at start up: when the packaged ``data/mdps`` tree
    is missing, the choice is empty and the page must say why instead of showing
    a selector whose only option is ``Default``.
    """
    if spec.name == "find_center":
        return FIND_CENTER_GROUP_NOTICE
    if spec.name != "mdp_gen":
        return ""
    for param in spec.params:
        if param.name == "output":
            return "" if param.choices else NO_MDP_TEMPLATES
    return NO_MDP_TEMPLATES


# --------------------------------------------------------------------------- #
# JSON API
# --------------------------------------------------------------------------- #


async def _api_render(request: Request) -> Response:
    """Run one render request: resolve the paths, validate, start the job.

    The server keeps the whole authority here: every submitted path goes through
    ``core.resolve_inputs`` (absolute, existing, right suffix -- there is no
    workspace to confine it to any more), ``core.validate`` is the same rule set
    the panel repeats client side, and the run directory is minted here, never
    supplied by the browser. Only a click on the Draw button reaches this route,
    and ``replace=True`` retires a still running job, so repeated clicks cannot
    stack up runs.

    ``engine`` is optional and defaults to ``matplotlib``; a pair the command
    does not declare (an unknown engine, or ``plotly`` on a plain command) is a
    field error on ``engine`` before any path is resolved. A figure command also
    owns the format: plotly has to be asked for ``html``, and ``xpm_show`` has
    no ``imshow`` mode on plotly.
    """
    context = _context(request)
    payload = await _json_body(request)
    spec, files, values = _render_request(payload)
    engine, engine_error = _render_engine(spec, payload)
    if spec.figure and engine_error is None:
        format_name, format_error = _render_format(spec, payload, engine)
    else:
        # A plain command has no image to save, so an unrelated format member
        # must not reject an otherwise valid run.
        format_name, format_error = core.DEFAULT_FIGURE_FORMAT, None
    form, errors = _render_form(spec, files, values)
    if format_error is not None:
        errors.insert(0, format_error)
    if engine_error is not None:
        errors.insert(0, engine_error)
    mode_error = _engine_mode_error(spec, form, engine)
    if mode_error is not None:
        errors.append(mode_error)
    if not errors:
        errors = core.validate(spec, form)
    if errors:
        return JSONResponse(
            {"errors": _field_errors_payload(errors)}, status_code=400
        )
    return _start_render(context, spec, form, format_name, engine)


async def _api_style(request: Request) -> Response:
    """Store the style sheet of the session; this route never starts a render.

    The body is ``{"preset": ..., "values": {...}}``. A shipped preset is loaded
    whole, panel foreign keys included, and the submitted ``values`` are ignored.
    ``custom`` keeps only the keys the panel declares, runs them through
    ``mplstyle.validate`` (the same rules the browser repeats) and merges them
    into the sheet the session already carries, so a key the panel never shows
    survives. A rejected value leaves the state untouched. The sheet only
    reaches a file when a run is started, so nothing here writes.
    """
    context = _context(request)
    payload = await _json_body(request)
    preset = _style_preset(payload.get("preset"))
    if preset != mplstyle.CUSTOM_PRESET:
        values = mplstyle.load_preset(preset)
        with context.style_lock:
            context.style_preset = preset
            context.style_values = values
        return JSONResponse({"ok": True})
    submitted = _style_values(payload.get("values"))
    errors = mplstyle.validate(submitted)
    if errors:
        return JSONResponse(
            {
                "errors": [
                    {"field": error.key, "message": error.message}
                    for error in errors
                ]
            },
            status_code=400,
        )
    with context.style_lock:
        merged = dict(context.style_values)
        merged.update(submitted)
        context.style_preset = preset
        context.style_values = merged
    return JSONResponse({"ok": True})


def _style_preset(raw: object) -> str:
    """Validate the ``preset`` member; an unknown name is a client error."""
    preset = str(raw or "").strip()
    if preset not in STYLE_PRESET_NAMES:
        raise HTTPException(
            status_code=400, detail=UNKNOWN_STYLE_PRESET.format(preset)
        )
    return preset


def _style_values(raw: object) -> dict[str, str]:
    """Keep the declared style keys only, in panel order, as plain text."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail=BAD_FORM)
    return {
        param.key: _style_value(raw[param.key])
        for param in mplstyle.STYLE_PARAMS
        if param.key in raw
    }


def _style_value(raw: object) -> str:
    """One submitted style value as the text the sheet is written from."""
    if raw is None:
        return ""
    if isinstance(raw, bool):
        return "True" if raw else "False"
    if isinstance(raw, (int, float)):
        return str(raw)
    return raw if isinstance(raw, str) else ""


def _render_request(
    payload: Mapping[str, object],
) -> tuple[core.CommandSpec, list[object], Mapping[str, object]]:
    """Pull the command and the two payload members out of one JSON body."""
    command = str(payload.get("command") or "").strip()
    spec = core.COMMANDS.get(command)
    if spec is None:
        raise HTTPException(status_code=400, detail=UNKNOWN_COMMAND.format(command))
    files = payload.get("files") or []
    values = payload.get("values") or {}
    if not isinstance(files, list):
        raise HTTPException(status_code=400, detail=BAD_FILES)
    if not isinstance(values, dict):
        raise HTTPException(status_code=400, detail=BAD_FORM)
    return spec, files, values


def _render_engine(
    spec: core.CommandSpec,
    payload: Mapping[str, object],
) -> tuple[str, core.FieldError | None]:
    """The requested plotting engine, or the field error that rejects it.

    The member is optional: an absent or blank ``engine`` means the default
    ``matplotlib``, so every existing client keeps working. The value must be
    one of ``spec.engines``; plotly on a plain command is refused here instead
    of reaching the argv.
    """
    raw = payload.get("engine")
    engine = core.DEFAULT_ENGINE if raw is None else str(raw).strip()
    if not engine:
        engine = core.DEFAULT_ENGINE
    if engine in spec.engines:
        return engine, None
    return core.DEFAULT_ENGINE, core.FieldError(
        "engine",
        f"{spec.name}: engine must be one of: " + " / ".join(spec.engines),
    )


def _render_format(
    spec: core.CommandSpec,
    payload: Mapping[str, object],
    engine: str,
) -> tuple[str, core.FieldError | None]:
    """The requested figure format, or the field error that rejects it.

    The member is optional: an absent or blank ``format`` means the default of
    the selected engine (``png`` for matplotlib, ``html`` for plotly), so every
    existing client keeps working. For matplotlib the value must be one this
    build of matplotlib can write (``formats.supported_formats``) *and* one the
    command can actually write: ``xvg_rama`` only saves PNG, so asking it for SVG
    is a client error on the ``format`` field instead of a run that silently
    writes a different file. Plotly only writes HTML, so any other format is
    refused the same way.
    """
    try:
        return (
            core.command_format(
                spec,
                payload.get("format"),
                engine,
                available=_probed_formats(),
            ),
            None,
        )
    except ValueError as error:
        return core.DEFAULT_FIGURE_FORMAT, core.FieldError("format", str(error))


def _probed_formats() -> tuple[str, ...]:
    """The figure formats this matplotlib build can write.

    The probe is the authority, so the select never offers a suffix that would
    die inside savefig. A broken install falls back on the candidate list rather
    than offering nothing at all.
    """
    return formats.supported_formats() or core.FIGURE_FORMATS


def _engine_formats(spec: core.CommandSpec, engine: str) -> tuple[str, ...]:
    """What one engine can write for one command, narrowed by the probe."""
    offered = core.formats_for(spec, engine)
    if engine != core.DEFAULT_ENGINE:
        return offered
    writable = set(_probed_formats())
    narrowed = tuple(name for name in offered if name in writable)
    return narrowed or offered


def _engine_mode_error(
    spec: core.CommandSpec,
    form: Mapping[str, object],
    engine: str,
) -> core.FieldError | None:
    """Refuse a mode the selected engine does not implement.

    ``xpm_show`` is the only command whose modes differ by engine: matplotlib
    draws the matrix with ``imshow``, plotly has no such mode and falls back on
    ``pcolormesh``. A request that names ``imshow`` on plotly would otherwise
    silently draw a pcolormesh, so it is a field error on ``mode``.
    """
    if spec.name != "xpm_show" or engine != "plotly":
        return None
    if str(form.get("mode") or "").strip() != "imshow":
        return None
    return core.FieldError("mode", PLOTLY_NO_IMSHOW)


def _start_render(
    context: _Context,
    spec: core.CommandSpec,
    form: Mapping[str, object],
    format_name: str = core.DEFAULT_FIGURE_FORMAT,
    engine: str = core.DEFAULT_ENGINE,
) -> Response:
    """Mint the run directory, drop the style sheet in, build argv, launch.

    Only a matplotlib figure command receives the session style sheet: a plain
    command does not plot, and the plotly engine ignores ``.mplstyle`` entirely,
    so a stray sheet in its run directory would only become an artifact the
    interface never asked for.
    """
    try:
        run_dir = _new_run_dir(context.runs_root)
        if spec.figure and engine == core.DEFAULT_ENGINE:
            _write_style_file(context, run_dir)
        argv = core.build_argv(spec, form, run_dir, format_name, engine)
        job = context.manager.start(
            spec.name,
            argv,
            run_dir,
            replace=True,
            stdin_text=core.stdin_text(spec, form),
        )
    except (OSError, ValueError) as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse({"job_id": job.id, "argv": argv})


def _render_form(
    spec: core.CommandSpec,
    files: Sequence[object],
    values: Mapping[str, object],
) -> tuple[dict[str, object], list[core.FieldError]]:
    """Build the ``core`` form of one render request, resolving paths as it goes.

    The submitted values are kept by ``ParamSpec.name`` and only for parameters
    the command actually declares; the file list is derived from the ``files``
    member instead. Every row is resolved once here, so the validation errors and
    the argv both see the same absolute path. A command that takes one file
    refuses a longer row list instead of silently dropping rows; a grouped
    command (``xvg_ave_bar``) keeps one comma joined token per row, exactly the
    argument DIT splits into the files of one group.

    ``-c`` is an ordinary text field, so it arrives inside ``values`` as the rows
    the user typed. ``columns_scope`` decides what they mean: ``"per_file"``
    keeps one token per file and refuses a count mismatch, ``"shared"`` collapses
    the rows into the single value DIT reads, and ``"none"`` drops the member so
    that no ``-c`` reaches the argv.
    """
    inputs: list[str] = []
    errors: list[core.FieldError] = []
    if _needs_files(spec):
        inputs, errors = _resolved_inputs(spec, files)
        if not _accepts_multiple(spec) and not spec.input_count and len(inputs) > 1:
            # Dropping the extra rows would lie about what runs, so the request is
            # refused and the browser can tell the user which file to remove. A
            # fixed-count command is the exception: ``core.validate`` owns its
            # exact arity (two xpm files, three energy xvg files).
            errors.append(core.FieldError("input", ONE_FILE_ONLY.format(len(inputs))))
    form = _submitted_values(spec, values)
    if _needs_files(spec):
        form["input"] = inputs
    form.pop("columns", None)
    columns, column_error = _submitted_columns(spec, values, len(inputs))
    if columns:
        text_param = _columns_text_param(spec)
        if text_param is not None:
            # ``dssp`` now edits its residue range as one line: forward one
            # token instead of the row list the other commands take. Extra rows
            # would be silently ignored by DIT, so they are refused.
            if len(columns) > 1 and column_error is None:
                column_error = core.FieldError(
                    "columns", COLUMNS_ONE_LINE.format(len(columns))
                )
            form["columns"] = columns[0]
        else:
            form["columns"] = columns
    if column_error is not None:
        errors.append(column_error)
    else:
        errors.extend(_command_render_errors(spec, form))
    return form, errors


def _command_render_errors(
    spec: core.CommandSpec, form: Mapping[str, object]
) -> list[core.FieldError]:
    """The render rules that have to read the input file itself.

    ``core.validate`` is pure and never opens a path, so the two rules that
    compare a submitted value with the content of the resolved file live here.
    A file that cannot be read is left to the CLI: the form must not claim a
    count it could not compute.
    """
    if spec.name == "dssp":
        error = _dssp_columns_error(form)
    elif spec.name == "find_center":
        error = _find_center_group_error(form)
    else:
        return []
    return [error] if error is not None else []


def _dssp_columns_error(form: Mapping[str, object]) -> core.FieldError | None:
    """Refuse a residue expression whose label count differs from the matrix.

    ``dssp`` writes one y label per character of its matrix, so ``-c`` has to
    expand to exactly the number of characters of the first data line. An empty
    field keeps DIT's own ``1..N`` default and is not checked.
    """
    expression = str(form.get("columns") or "").strip()
    path = _first_input_with_suffix(form, ".dat")
    if not expression or not path:
        return None
    try:
        residues = _first_line_length(path)
        labels = _dit_column_count(expression)
    except OSError:
        return None
    except ValueError:
        return core.FieldError(
            "columns", DSSP_COLUMNS_INVALID.format(expression)
        )
    if labels == residues:
        return None
    return core.FieldError(
        "columns", DSSP_COLUMNS_COUNT.format(residues, labels, expression)
    )


def _first_line_length(path: str) -> int:
    """The residue count of a dssp matrix: the length of its first data line.

    Only one line is read, so an oversized matrix costs nothing to check. DIT
    strips every line before counting its characters, so surrounding whitespace
    is not a residue.
    """
    with open(path, "r", encoding="utf-8", errors="replace") as stream:
        return len(stream.readline().strip())


def _dit_column_count(expression: str) -> int:
    """Count the labels DIT's column parser expands one expression to.

    DIT reads ``1-10`` as ``range(1, 10)``, ``1-10-2`` as ``range(1, 10, 2)``,
    a comma separated list and one number. The ranges are end exclusive, so
    ``1-933`` names the 932 residues of a 932 character matrix. A spelling DIT
    would fail on raises ``ValueError`` instead of guessing a count.
    """
    count = 0
    for token in expression.strip(",").split(","):
        dashes = token.strip("-").count("-")
        if dashes == 0:
            int(token)
            count += 1
        elif dashes == 1:
            start, end = (int(part) for part in token.split("-"))
            count += len(range(start, end))
        elif dashes == 2:
            start, end, step = (int(part) for part in token.split("-"))
            count += len(range(start, end, step))
        else:
            raise ValueError(token)
    return count


def _find_center_group_error(
    form: Mapping[str, object],
) -> core.FieldError | None:
    """Refuse a group that names no group of the supplied index file.

    DIT reads the value from stdin and tries it as a group number before a
    group name, so both spellings are accepted here. A gro-only run has no
    groups to check and never reaches this rule.
    """
    group = str(form.get("group") or "").strip()
    path = _first_input_with_suffix(form, ".ndx")
    if not group or not path:
        return None
    try:
        names = _ndx_group_names(path)
    except OSError:
        return None
    if _is_ndx_group(group, names):
        return None
    shown = ", ".join(names[:NDX_GROUP_SAMPLE]) or "(none)"
    if len(names) > NDX_GROUP_SAMPLE:
        shown += ", ..."
    return core.FieldError(
        "group", FIND_CENTER_GROUP_UNKNOWN.format(group, shown)
    )


def _ndx_group_names(path: str) -> list[str]:
    """The ``[ name ]`` groups of one index file, in file order.

    The whole file is scanned because a group may start anywhere; only the
    header lines are kept, so the atom index lines cost one read and no
    storage.
    """
    names: list[str] = []
    with open(path, "r", encoding="utf-8", errors="replace") as stream:
        for line in stream:
            text = line.strip()
            if text.startswith("[") and text.endswith("]"):
                names.append(text[1:-1].strip())
    return names


def _is_ndx_group(group: str, names: Sequence[str]) -> bool:
    """Tell whether DIT's stdin lookup would find this group.

    A decimal string is a group id (``0 <= id < len(names)``); anything else is
    matched against the names exactly, as DIT does.
    """
    if group.isdecimal():
        return int(group) < len(names)
    return group in names


def _first_input_with_suffix(
    form: Mapping[str, object], suffix: str
) -> str:
    """The first resolved input ending with ``suffix``, or the empty string."""
    value = form.get("input")
    items = value if isinstance(value, (list, tuple)) else ()
    for item in items:
        path = str(item)
        if path.lower().endswith(suffix):
            return path
    return ""


def _columns_text_param(spec: core.CommandSpec) -> core.ParamSpec | None:
    """Return the ``-c`` field when it is a single-line text expression."""
    for param in spec.params:
        if param.name == "columns" and param.kind == "text":
            return param
    return None


def _needs_files(spec: core.CommandSpec) -> bool:
    """Tell whether a command reads an input file at all."""
    return spec.input_kind != "none"


def _resolved_inputs(
    spec: core.CommandSpec, files: Sequence[object]
) -> tuple[list[str], list[core.FieldError]]:
    """Resolve every submitted row, or report the one error that stopped it.

    A grouped command (``xvg_ave_bar``) keeps one token per row: the files of a
    group are resolved one by one and joined back with the commas DIT splits on.
    Every other command keeps the one path per row rule of ``core.resolve_inputs``.
    A command whose input is optional (``ndx_add``) accepts an empty row list; a
    required one still reports the missing files here, before any process starts.
    """
    resolve = (
        core.resolve_grouped_inputs
        if core.takes_file_groups(spec)
        else core.resolve_inputs
    )
    try:
        inputs = resolve(files, _input_accepts(spec))
    except ValueError as error:
        return [], [core.FieldError("input", str(error))]
    if not inputs and spec.input_required:
        return [], [core.FieldError("input", NO_FILES)]
    return inputs, []


def _input_accepts(spec: core.CommandSpec) -> tuple[str, ...]:
    """The suffixes of the ``-f`` parameter; empty when the command has none."""
    for param in spec.params:
        if param.name == "input":
            return param.accepts
    return ()


def _submitted_values(
    spec: core.CommandSpec, values: Mapping[str, object]
) -> dict[str, object]:
    """Keep only the values the command declares, keyed by ``ParamSpec.name``.

    A single-line text field is one string. An older client (or a JSON caller
    that reuses the ``multi_text`` shape) may still send a list for a field that
    is now ``kind="text"``; the items are joined with one space so the field
    keeps its meaning instead of reaching the CLI as ``"['a', 'b']"``.
    """
    params = {param.name: param for param in spec.params}
    kept: dict[str, object] = {}
    for name, value in values.items():
        param = params.get(name)
        if param is None:
            continue
        if param.kind == "text" and isinstance(value, (list, tuple)):
            kept[name] = " ".join(str(item) for item in value)
        else:
            kept[name] = value
    return kept


def _submitted_columns(
    spec: core.CommandSpec,
    values: Mapping[str, object],
    file_count: int,
) -> tuple[list[str], core.FieldError | None]:
    """The ``-c`` rows after the scope rules, plus a count mismatch error."""
    if not core.allows_columns(spec):
        return [], None
    rows = _column_rows(values.get("columns"))
    if core.shares_columns(spec):
        # One list for the whole selection: extra rows would only be warned on.
        return rows[:1], None
    if core.free_columns(spec):
        # ndx_add / dssp read `-c` expressions of their own, so the rows are
        # forwarded verbatim and the count is unrelated to the number of files.
        return rows, None
    if not rows or not file_count:
        return rows, None
    if len(rows) != file_count:
        return rows, core.FieldError("columns", COLUMN_MISMATCH.format(file_count))
    return rows, None


def _column_rows(value: object) -> list[str]:
    """The non-empty ``-c`` rows the browser submitted, in order.

    One row is one ``-c`` argument, taken verbatim: the web layer no longer
    parses the input file, so ``1,2``, ``2-7`` and every other spelling DIT
    accepts must pass through untouched.
    """
    if isinstance(value, str):
        items: list[object] = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return []
    return [str(item).strip() for item in items if str(item).strip()]


async def _api_inspect(request: Request) -> Response:
    """Inspect the selected files and derive the defaults the form should show.

    Paths are resolved exactly like a render request. A row that cannot be
    resolved is reported in ``errors`` with a 200, so the browser can still show
    the files that were readable; a command outside ``core.COMMANDS`` is a 400.
    Reading the file headers is synchronous, so it runs in the threadpool and
    never blocks the event loop while a slow or network path is read.
    """
    payload = await _json_body(request)
    spec = _inspect_command(payload)
    rows = _inspect_rows(payload)
    body = await run_in_threadpool(_inspect_payload, spec, rows)
    return JSONResponse(body)


def _inspect_payload(
    spec: core.CommandSpec, rows: Sequence[object]
) -> dict[str, Any]:
    """Resolve and inspect the rows off the event loop thread.

    The whole ``CommandSpec`` travels along so ``inspect`` can read the label and
    legend policy from the same table the form uses (``legend_scope``,
    ``label_mode`` and the ``auto_*`` switches). ``groups`` is the resolved
    per-row file list of ``xvg_ave_bar``; its default legend is one label per
    group, so the header reader needs the group count and the files of each
    group, not only the first file. Both are keyword arguments so the inspect
    module keeps a small required parameter list.
    """
    paths, errors = _inspect_targets(spec, rows)
    groups = _inspect_groups(spec, rows) if core.takes_file_groups(spec) else None
    return inspect.inspection_payload(
        spec.name,
        paths,
        _param_defaults(spec),
        errors,
        spec=spec,
        groups=groups,
    )


def _inspect_groups(
    spec: core.CommandSpec, rows: Sequence[object]
) -> list[list[str]]:
    """Resolve every grouped row into the absolute files of that row.

    A row that cannot be resolved is skipped: ``_inspect_targets`` already put
    its message into ``errors``, and the client can still use the readable
    groups. The result is ``list[list[str]]``, one list per group, preserving
    submission order.
    """
    accepts = _input_accepts(spec)
    groups: list[list[str]] = []
    for row in rows:
        try:
            token = core.resolve_grouped_inputs([row], accepts)[0]
        except ValueError:
            continue
        groups.append(token.split(core.FILE_GROUP_SEPARATOR))
    return groups


def _inspect_command(payload: Mapping[str, object]) -> core.CommandSpec:
    """Resolve the ``command`` member of one inspect body (400 when unknown)."""
    name = str(payload.get("command") or "").strip()
    spec = core.COMMANDS.get(name)
    if spec is None:
        raise HTTPException(status_code=400, detail=UNKNOWN_COMMAND.format(name))
    return spec


def _inspect_rows(payload: Mapping[str, object]) -> list[object]:
    """The ``files`` member of one inspect body (400 unless it is a list)."""
    rows = payload.get("files") or []
    if not isinstance(rows, list):
        raise HTTPException(status_code=400, detail=BAD_FILES)
    return rows


def _inspect_targets(
    spec: core.CommandSpec, rows: Sequence[object]
) -> tuple[list[str], list[dict[str, str]]]:
    """Resolve the submitted rows, keeping the readable ones when some fail.

    ``xvg_ave_bar`` reads one group per row, so its rows are resolved through
    ``core.resolve_grouped_inputs`` first. Its ``-c`` list is shared by every
    file of every group, which means the inspector has to read all of them, not
    only the first file of the first group. The remaining rows are still
    resolved so that a bad path reaches ``errors`` instead of being hidden
    behind the first good group.
    """
    accepts = _input_accepts(spec)
    if core.takes_file_groups(spec):
        return _inspect_group_targets(rows, accepts)
    try:
        return list(core.resolve_inputs(rows, accepts)), []
    except ValueError:
        return _resolve_rows(rows, accepts)


def _inspect_group_targets(
    rows: Sequence[object], accepts: tuple[str, ...]
) -> tuple[list[str], list[dict[str, str]]]:
    """Resolve grouped rows into every file of every group, in order."""
    targets: list[str] = []
    errors: list[dict[str, str]] = []
    for row in rows:
        try:
            token = core.resolve_grouped_inputs([row], accepts)[0]
        except ValueError as error:
            errors.append(
                {"path": "" if row is None else str(row), "message": str(error)}
            )
            continue
        targets.extend(token.split(core.FILE_GROUP_SEPARATOR))
    return targets, errors


def _resolve_rows(
    rows: Sequence[object], accepts: tuple[str, ...]
) -> tuple[list[str], list[dict[str, str]]]:
    """Resolve one row at a time so one bad path cannot hide the other rows."""
    paths: list[str] = []
    errors: list[dict[str, str]] = []
    for row in rows:
        try:
            paths.append(core.resolve_inputs([row], accepts)[0])
        except ValueError as error:
            label = "" if row is None else str(row)
            errors.append({"path": label, "message": str(error)})
    return paths, errors


def _param_defaults(spec: core.CommandSpec) -> dict[str, str]:
    """The declared default of every parameter, ``''`` when it has none."""
    return {
        param.name: "" if param.default is None else str(param.default)
        for param in spec.params
    }


def _api_colormap(name: str) -> Response:
    """Serve one matplotlib colormap as a flat strip, for the form preview.

    The strip is generated on demand and cached in memory: a colour map is a
    pure function of its name, so the bytes never change. ``matplotlib`` is
    imported lazily -- the web process never plots anything itself, and a run
    that never opens the colormap selector should not pay for the import.
    """
    if not _colormap_name_ok(name):
        raise HTTPException(status_code=404, detail=UNKNOWN_COLORMAP.format(name))
    try:
        content = _colormap_png(name)
    except KeyError:
        raise HTTPException(
            status_code=404, detail=UNKNOWN_COLORMAP.format(name)
        ) from None
    return Response(
        content=content,
        media_type="image/png",
        headers={"Cache-Control": ARTIFACT_CACHE_CONTROL},
    )


def _colormap_name_ok(name: str) -> bool:
    """Refuse anything that is not a plain matplotlib colormap name."""
    return bool(name) and name.replace("_", "").isalnum()


def _colormap_png(name: str) -> bytes:
    """Render one colormap as a horizontal strip (cached per name)."""
    cached = _COLORMAP_CACHE.get(name)
    if cached is not None:
        return cached
    content = _render_colormap(name)
    _COLORMAP_CACHE[name] = content
    return content


def _render_colormap(name: str) -> bytes:
    """Draw the strip with matplotlib itself, so it matches the figure."""
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import image as mpl_image
    import numpy as np

    colormap = matplotlib.colormaps[name]
    gradient = np.linspace(0.0, 1.0, COLORMAP_STEPS)
    strip = np.tile(gradient, (COLORMAP_HEIGHT, 1))
    buffer = io.BytesIO()
    mpl_image.imsave(buffer, strip, cmap=colormap, format="png")
    return buffer.getvalue()


def _api_list(
    request: Request, path: str = "", kind: str = DEFAULT_BROWSE_KIND
) -> dict[str, Any]:
    """List one directory on the server side, for the browser dialog.

    The handler is synchronous on purpose: FastAPI runs it in the threadpool, so
    the directory walk of a slow filesystem never blocks the event loop.
    ``path`` empty means the directory the dialog opened on last time, falling
    back to the browse start of the application, which ``serve()`` set from
    ``--root`` (or from the current directory). Nothing is confined: the tool is
    local and single user, and the listing only reads directory entries.
    ``kind`` may name several families joined by commas (``gro,ndx``): the union
    of their suffix lists is what a multi-family command offers.
    """
    context = _context(request)
    kinds = _browse_kinds(kind)
    target = path or _browse_origin(context)
    try:
        listing = fsbrowse.list_directory(
            target,
            start=context.browse_start,
            root=context.browse_root,
            kind=kinds[0],
        )
        if len(kinds) > 1:
            files = list(listing["files"])
            truncated = bool(listing["truncated"])
            for extra in kinds[1:]:
                other = fsbrowse.list_directory(
                    target,
                    start=context.browse_start,
                    root=context.browse_root,
                    kind=extra,
                )
                files.extend(other["files"])
                truncated = truncated or bool(other["truncated"])
            files.sort(key=lambda item: item["name"])
            cap = fsbrowse.LIST_LIMIT
            if len(files) > cap:
                files = files[:cap]
                truncated = True
            listing = {**listing, "files": files, "truncated": truncated}
        _remember_browse_dir(context, listing["path"])
        return listing
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


async def _api_pick(request: Request) -> Response:
    """Open the native dialog and return the picked path ("" when cancelled).

    The dialog blocks for as long as the user keeps it open, so it runs in the
    threadpool. It starts in the directory the user browsed last (the browse
    start the first time), and a successful pick remembers the parent of the
    chosen file. A headless host fails inside the child process and becomes a
    400 instead of a request that never returns. A multi-family command
    registers one combined file type filter (``*.gro *.ndx``) before the dialog
    opens, so both of its suffixes are offered in one dialog.
    """
    context = _context(request)
    body_kind = _body_kind(await request.body())
    kinds = _browse_kinds(body_kind or request.query_params.get("kind", ""))
    try:
        path = await run_in_threadpool(
            pick_file, _picker_kind(kinds), initialdir=_browse_origin(context)
        )
    except (RuntimeError, ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    picked = _picked_path(path)
    if picked:
        _remember_browse_dir(context, picked)
    return JSONResponse({"path": picked})


def _picked_path(path: str) -> str:
    """Normalise a picked path to the absolute form the frontend expects."""
    return os.path.realpath(path) if path else ""


async def _api_upload(request: Request) -> Response:
    """Store uploaded copies below the runs root and return their absolute paths.

    The body is multipart/form-data, field name ``file``, possibly repeated. A
    declared body larger than ``MAX_UPLOAD_BYTES`` is refused before the multipart
    is parsed, so an oversized request never lands on disk. The whole batch is
    then validated (name, suffix, size) before any byte is written, so a rejected
    file cannot leave a half upload behind. The copies live under
    ``<runs>/uploads`` and disappear with the runs root at shutdown.
    """
    if _request_too_large(request):
        raise HTTPException(
            status_code=STATUS_TOO_LARGE, detail=UPLOAD_TOO_LARGE_REQUEST
        )
    uploads = _uploaded_files(await request.form())
    if not uploads:
        raise HTTPException(status_code=400, detail=NO_UPLOAD)
    try:
        paths = await run_in_threadpool(
            _save_uploads, uploads, _context(request).runs_root
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except OSError as error:
        raise HTTPException(
            status_code=400, detail=UPLOAD_FAILED.format(error)
        ) from None
    return JSONResponse({"paths": paths})


def _request_too_large(request: Request) -> bool:
    """Tell whether the declared body size already exceeds the upload limit.

    Only the header is read here: parsing the multipart body would buffer every
    part first, which is exactly what an oversized request must not cause. A
    missing, malformed or negative header defers to the per-file checks.
    """
    raw = request.headers.get("content-length")
    if raw is None:
        return False
    try:
        declared = int(raw)
    except (TypeError, ValueError):
        return False
    return declared > MAX_UPLOAD_BYTES


def _browse_kinds(raw: str) -> tuple[str, ...]:
    """Validate one comma joined ``kind`` list; an unknown kind is a 400.

    One entry means the ordinary single family dialog. Several entries are the
    union of a multi-family command (``gro,ndx``), in the order the page lists
    them and without duplicates.
    """
    text = (raw or "").strip() or DEFAULT_BROWSE_KIND
    kinds = tuple(
        dict.fromkeys(part.strip() for part in text.split(",") if part.strip())
    )
    if not kinds:
        kinds = (DEFAULT_BROWSE_KIND,)
    for kind in kinds:
        if kind not in fsbrowse.KIND_SUFFIXES:
            raise HTTPException(
                status_code=400, detail=f"unsupported kind: {kind}"
            )
    return kinds


def _picker_kind(kinds: tuple[str, ...]) -> str:
    """The native dialog key of one command, combining several families if needed.

    ``picker.FILE_TYPES`` holds one filetype filter per family; a multi-family
    command needs one dialog whose pattern covers every suffix. The combined key
    is registered next to the shipped ones (``"gro+ndx"`` -> ``*.gro *.ndx``),
    so the dialog module itself stays the single place that owns the Tk call.
    """
    if len(kinds) == 1:
        return kinds[0]
    key = "+".join(kinds)
    if key not in picker.FILE_TYPES:
        label = "/".join(kind.upper() for kind in kinds) + " files"
        pattern = " ".join(
            "*" + core.INPUT_SUFFIXES[kind][0] for kind in kinds
        )
        picker.FILE_TYPES[key] = [(label, pattern), ("All files", "*")]
    return key


def _body_kind(body: bytes) -> str:
    """Read the ``kind`` field of a JSON or form body; "" when it is absent.

    The picker request is tiny and its content type is not guaranteed by every
    client, so the shape of the body decides how to read it: an object is JSON,
    anything else is an urlencoded form.
    """
    text = body.decode("utf-8", "replace").strip()
    if not text:
        return ""
    if text.startswith("{"):
        return _json_kind(text)
    for key, value in parse_qsl(text, keep_blank_values=True):
        if key == "kind":
            return value
    return ""


def _json_kind(text: str) -> str:
    """The ``kind`` member of a JSON object body (400 when the JSON is broken)."""
    try:
        payload = json.loads(text)
    except ValueError:
        raise HTTPException(status_code=400, detail=BAD_BODY) from None
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("kind") or "")


def _uploaded_files(form: Any) -> list[UploadFile]:
    """The ``file`` parts of a multipart form, in submission order."""
    return [item for item in form.getlist("file") if isinstance(item, UploadFile)]


def _save_uploads(uploads: Sequence[UploadFile], runs_root: Path) -> list[str]:
    """Validate one upload batch, then write it into one random directory."""
    names = [_upload_name(upload.filename) for upload in uploads]
    _check_uploads(uploads, names)
    token = uuid.uuid4().hex[:UPLOAD_DIR_TOKEN_LENGTH]
    directory = runs_root / UPLOAD_DIR_NAME / token
    directory.mkdir(parents=True, exist_ok=True)
    return [
        _save_upload(upload, directory, name)
        for upload, name in zip(uploads, names)
    ]


def _upload_name(raw: str | None) -> str:
    """Basename of one upload with NUL and path separators removed."""
    name = os.path.basename(str(raw or "").replace("\\", "/"))
    name = name.replace("\x00", "")
    if name in ("", ".", ".."):
        raise ValueError(BAD_UPLOAD_NAME)
    return name


def _check_uploads(uploads: Sequence[UploadFile], names: Sequence[str]) -> None:
    """Refuse the whole batch on a bad suffix or on an oversized file."""
    for upload, name in zip(uploads, names):
        if os.path.splitext(name)[1].lower() not in UPLOAD_SUFFIXES:
            raise ValueError(UPLOAD_TYPE.format(" ".join(UPLOAD_SUFFIXES)))
        if _upload_size(upload) > MAX_UPLOAD_BYTES:
            raise ValueError(UPLOAD_TOO_LARGE.format(name))


def _upload_size(upload: UploadFile) -> int:
    """Byte size of one buffered upload, rewinding it for the copy afterwards."""
    size = getattr(upload, "size", None)
    if size is not None:
        return int(size)
    stream = upload.file
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    return int(size)


def _save_upload(upload: UploadFile, directory: Path, name: str) -> str:
    """Copy one buffered upload to a free name; return the real absolute path."""
    target = _free_upload_path(directory / name)
    upload.file.seek(0)
    with open(target, "wb") as sink:
        shutil.copyfileobj(upload.file, sink)
    return os.path.realpath(target)


def _free_upload_path(path: Path) -> Path:
    """Add ``_<i>`` before the suffix until the name is free in this batch."""
    candidate = path
    index = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        index += 1
    return candidate


def _api_jobs(request: Request) -> Response:
    """List the kept jobs, newest first, with the artifacts of their run dirs.

    The handler is synchronous on purpose: FastAPI runs it in the threadpool, so
    scanning up to ``JOBS_HISTORY_LIMIT`` run directories never blocks the event
    loop. Every path in the answer is relative to a ``job.run_dir`` and comes from
    ``core.scan_artifacts``; the request carries no path at all, so the route can
    never be turned into an arbitrary read. Evicted jobs are already gone from
    the manager table and therefore never appear here.
    """
    jobs = _context(request).manager.recent()[:JOBS_HISTORY_LIMIT]
    return JSONResponse(
        {"jobs": [_job_payload(job) for job in jobs]},
        headers={"Cache-Control": PAGE_CACHE_CONTROL},
    )


async def _api_job(request: Request, job_id: str, since: int = 0) -> Response:
    """Log delta plus artifacts of one job, for the polling client."""
    job = _context(request).manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=JOB_NOT_FOUND)
    lines, cursor = job.lines_since(since)
    return JSONResponse(
        {
            "status": job.status,
            "returncode": job.returncode,
            "elapsed": _elapsed(job),
            "lines": lines,
            "next": cursor,
            "artifacts": [
                _artifact_payload(artifact)
                for artifact in core.scan_artifacts(job.run_dir)
            ],
            "error": job.error,
        }
    )


def _api_job_log(request: Request, job_id: str) -> Response:
    """Serve the full ``run.log`` of one job as uncached plain text.

    The handler is synchronous on purpose: FastAPI runs it in the threadpool, so
    reading a long log never blocks the event loop. ``core.confine`` rebuilds the
    path inside the job's own run directory, so the route can never read another
    file; a missing log (a job that never launched, or an evicted run directory)
    is a 404.
    """
    job = _context(request).manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=JOB_NOT_FOUND)
    try:
        target = core.confine(job.run_dir, core.RUN_LOG_NAME)
        text = target.read_text(encoding="utf-8", errors="replace")
    except (core.OutOfRoot, OSError):
        raise HTTPException(
            status_code=404, detail=MISSING_FILE.format(core.RUN_LOG_NAME)
        ) from None
    return PlainTextResponse(
        text, headers={"Cache-Control": PAGE_CACHE_CONTROL}
    )


async def _api_cancel(request: Request, job_id: str) -> Response:
    """Ask the runner to stop one job."""
    manager = _context(request).manager
    if manager.get(job_id) is None:
        raise HTTPException(status_code=404, detail=JOB_NOT_FOUND)
    return JSONResponse({"ok": manager.cancel(job_id)})


async def _json_body(request: Request) -> dict[str, Any]:
    """Parse a JSON object body, refusing anything else with a 400."""
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail=BAD_BODY) from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail=BAD_FORM)
    return payload


# --------------------------------------------------------------------------- #
# Chart and download
# --------------------------------------------------------------------------- #

#: A plotly figure is a self-contained page whose inline scripts draw the chart.
#: ``/chart`` serves it in a sandbox that may run those scripts but can load
#: nothing but data URIs, and the artifact is re-scanned on every request anyway,
#: so it is never cached. ``SAMEORIGIN`` overrides the global ``DENY`` so the
#: page can embed the interactive figure in its own frame.
INTERACTIVE_HEADERS: dict[str, str] = {
    "Content-Security-Policy": (
        "sandbox allow-scripts; default-src 'none'; "
        "script-src 'unsafe-inline' 'unsafe-eval'; "
        "style-src 'unsafe-inline'; img-src data: blob:; font-src data:"
    ),
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": PAGE_CACHE_CONTROL,
}


def _chart(request: Request, job_id: str, name: str = "") -> Response:
    """Serve one figure a job produced: an image, or a plotly HTML file.

    An empty ``name`` keeps the original first-image behaviour and falls back to
    the first HTML artifact when the job produced no image (a plotly run). A
    non-empty ``name`` must be the exact ``rel_path`` of one of this job's image
    or HTML artifacts: the scan is the whitelist, so the route never turns a
    request into an arbitrary read inside (or outside) the run directory.

    An image keeps the historical ``no-store`` response. HTML is served as
    ``text/html`` with the sandbox CSP below, because the file carries inline
    plotly scripts that must run, while nothing external may be loaded.

    A render replaces the figure behind the same job id only in the sense that
    the client asks again with a new ``?v=``; browsers must not reuse the old
    bytes, hence the explicit ``no-store`` (the page policy, spelled out here
    because a figure request is the one a browser is most eager to cache).
    """
    job = _context(request).manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=JOB_NOT_FOUND)
    artifacts = core.scan_artifacts(job.run_dir)
    images = [artifact for artifact in artifacts if artifact.kind == "image"]
    interactives = [artifact for artifact in artifacts if artifact.kind == "html"]
    if name:
        matches = [artifact for artifact in images if artifact.rel_path == name]
        interactive = False
        if not matches:
            matches = [
                artifact for artifact in interactives if artifact.rel_path == name
            ]
            interactive = True
        if not matches:
            raise HTTPException(status_code=404, detail=NO_CHART)
        chosen = matches[0]
    elif images:
        chosen, interactive = images[0], False
    elif interactives:
        chosen, interactive = interactives[0], True
    else:
        raise HTTPException(status_code=404, detail=NO_CHART)
    try:
        target = core.confine(job.run_dir, chosen.rel_path)
    except core.OutOfRoot:
        raise HTTPException(status_code=404, detail=NO_CHART) from None
    if not target.is_file():
        raise HTTPException(status_code=404, detail=NO_CHART)
    if interactive:
        return FileResponse(
            target,
            media_type="text/html",
            headers=dict(INTERACTIVE_HEADERS),
        )
    return FileResponse(
        target,
        media_type=_media_type(target.name),
        headers={"Cache-Control": PAGE_CACHE_CONTROL},
    )


def _download(request: Request, job_id: str, name: str) -> Response:
    """Serve one artifact, confined to that job's own run directory."""
    job = _context(request).manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=JOB_NOT_FOUND)
    try:
        target = core.confine(job.run_dir, name)
    except core.OutOfRoot as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    if not target.is_file():
        raise HTTPException(status_code=404, detail=MISSING_FILE.format(name))
    return FileResponse(
        target,
        media_type=_media_type(target.name),
        headers={"Content-Disposition": _attachment(target.name)},
    )


#: Suffixes Python's mimetypes table does not know everywhere, mapped here so a
#: served artifact keeps its real type instead of turning into octets.
_EXTRA_MEDIA_TYPES: dict[str, str] = {
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".pgf": "application/x-tex",
    ".dit": "application/json",
}


def _media_type(filename: str) -> str:
    """Guess the content type of an artifact, defaulting to octets."""
    suffix = os.path.splitext(str(filename))[1].lower()
    known = _EXTRA_MEDIA_TYPES.get(suffix)
    if known:
        return known
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "application/octet-stream"


def _attachment(filename: str) -> str:
    """RFC 6266 header: ASCII fallback plus the UTF-8 encoded real name."""
    fallback = _ascii_fallback(filename) or DOWNLOAD_FALLBACK_NAME
    encoded = quote(filename, safe="")
    return (
        f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{encoded}'
    )


def _ascii_fallback(filename: str) -> str:
    """Degrade a non-ASCII name to printable ASCII for old user agents."""
    return "".join(
        char if 32 <= ord(char) < 127 and char not in '"\\' else "_"
        for char in filename
    )


# --------------------------------------------------------------------------- #
# Errors: /api JSON, /download plain text, pages HTML
# --------------------------------------------------------------------------- #


def _register_error_handlers(application: FastAPI) -> None:
    """Route every failure through the channel its URL prefix belongs to."""

    @application.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException) -> Response:
        return _error_response(request, error.status_code, str(error.detail))

    @application.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, error: RequestValidationError
    ) -> Response:
        return _error_response(
            request, STATUS_UNPROCESSABLE, _validation_message(error)
        )

    @application.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> Response:
        return _error_response(request, STATUS_INTERNAL_ERROR, INTERNAL_ERROR)


def _validation_message(error: RequestValidationError) -> str:
    """Summarise a request validation failure without echoing the payload."""
    fields = ", ".join(str(item.get("loc")) for item in error.errors())
    return f"invalid parameters: {fields}"


def _error_response(request: Request, code: int, message: str) -> Response:
    """Pick the error channel that matches the request path."""
    if request.url.path.startswith(API_PREFIX):
        return JSONResponse({"error": message}, status_code=code)
    if request.url.path.startswith(DOWNLOAD_PREFIX):
        return PlainTextResponse(message, status_code=code)
    return _render_error(request, code, message)


def _render_error(request: Request, code: int, message: str) -> Response:
    """Render error.html; a traceback never reaches the browser."""
    context = _context(request)
    payload = _page_context(context, request)
    payload.update({"code": code, "message": message})
    return context.templates.TemplateResponse(
        request, "error.html", payload, status_code=code
    )


# --------------------------------------------------------------------------- #
# Workbench model
# --------------------------------------------------------------------------- #


def _page_context(context: _Context, request: Request) -> dict[str, Any]:
    """The variables every page receives, whatever its state.

    ``browse_mode`` and ``browse_start`` are fixed for the application lifetime:
    the page uses them to decide between the native dialog button and its own
    directory dialog; the browser dialog opens on the directory the server
    remembers (``browse_start`` before the first browse).
    """
    return {
        "browse_mode": context.browse_mode,
        "browse_start": context.browse_start,
        "error": request.query_params.get("error"),
    }


def _workbench_model(spec: core.CommandSpec) -> dict[str, Any]:
    """Everything the parameter panel needs for one command.

    The file area keeps no server side state: the input rows are a client side
    list of paths, and the page starts them empty because nothing is read until
    the user renders. The parameter fields, by contrast, start on the effective
    defaults of the command, so the first render already shows what the CLI
    would use.

    The last group of members is the frozen client contract: ``input_roles``
    labels the fixed rows of a two/three file command, ``formats`` is the closed
    list of image formats the command may write, ``engines`` /
    ``engine_formats`` / ``default_engine`` tell the engine switch which output
    each engine produces, ``mode_options`` narrows the ``-m`` choices per engine
    (empty for every command but ``xpm_show``), ``param_modes`` turns mode
    driven fields off (a parameter missing from the mapping is always
    available), ``mode_dependencies`` does the same for the commands whose
    controlling value is not ``-m``, and ``grouped_input`` tells the file area
    that one row is a comma joined group of replicates rather than one file.
    All of them are plain JSON data.
    """
    visible, advanced = _param_layout(spec)
    return {
        "values": _default_values(spec),
        "visible_params": visible,
        "advanced_params": advanced,
        "placeholders": _placeholders(spec),
        "columns_shared": core.shares_columns(spec),
        "multi_input": _accepts_multiple(spec),
        "grouped_input": core.takes_file_groups(spec),
        "input_roles": list(spec.input_roles),
        "formats": list(_engine_formats(spec, core.DEFAULT_ENGINE)),
        "engines": list(core.engines_for(spec)),
        "engine_formats": {
            engine: list(_engine_formats(spec, engine))
            for engine in core.engines_for(spec)
        },
        "default_engine": core.DEFAULT_ENGINE,
        "mode_options": {
            engine: list(modes)
            for engine, modes in ENGINE_MODE_OPTIONS.get(spec.name, {}).items()
        },
        "output_template": spec.output_template,
        "param_modes": {
            name: list(modes) for name, modes in spec.param_modes.items()
        },
        "mode_dependencies": {
            command: {
                param: list(modes)
                for param, modes in dependencies.items()
            }
            for command, dependencies in MODE_DEPENDENCIES.items()
        },
    }


def _placeholders(spec: core.CommandSpec) -> dict[str, str]:
    """The generic input placeholders, specialised where one command needs it.

    ``ndx_split`` edits its two arguments on one line, so the hint has to show
    both of them at once. The three comparison commands substitute a fixed
    caption when ``-t`` is blank, and their title hint repeats it.
    """
    placeholders = dict(PLACEHOLDERS)
    if spec.name == "ndx_split":
        placeholders["additional_list"] = "Protein 2"
    title = TITLE_PLACEHOLDERS.get(spec.name)
    if title is not None:
        placeholders["title"] = title
    return placeholders


def _param_docs(spec: core.CommandSpec) -> dict[str, dict[str, Any]]:
    """The merged bilingual documentation of every rendered parameter.

    A hidden parameter has no field in the panel, so it has no hover card to
    fill. A parameter whose entry is missing (or malformed) stays out of the
    mapping and the template keeps the old argparse help for it.
    """
    visible, advanced = _param_layout(spec)
    documents: dict[str, dict[str, Any]] = {}
    for param in (*visible, *advanced):
        document = docs.resolve_param(spec.name, param.name)
        if document is not None:
            if docs.uses_math(param.name, figure=spec.figure):
                document = {**document, "math": docs.MATH_HINT}
            documents[param.name] = document
    return documents


def _default_values(spec: core.CommandSpec) -> dict[str, object]:
    """Pre-fill every field with the effective default of the matching option.

    ``default`` is ``None`` for a parameter whose omitted value DIT or matplotlib
    chooses (``note="Auto"``) and for one the header reader fills
    (``note="From file"``), so those fields stay empty. A flag starts ``False``,
    a multi-value field starts as ``[]`` (only one row is rendered) unless it
    declares a default, in which case that one value becomes the first row. The
    defaults are display only: ``build_argv`` still skips empties.
    """
    values: dict[str, object] = {}
    for param in spec.params:
        if param.kind == "flag":
            values[param.name] = False
        elif param.default is not None:
            values[param.name] = (
                [str(param.default)]
                if param.kind in ("multi_text", "file_multi")
                else str(param.default)
            )
        elif param.kind in ("multi_text", "file_multi"):
            values[param.name] = []
        else:
            values[param.name] = ""
    return values


def _style_model(context: _Context) -> dict[str, Any]:
    """The Plot style tab: the current sheet, its groups and the presets.

    The values are read under the lock, so a page never sees a half saved
    sheet. Every string reaches its widget through Jinja auto escaping; the
    shipped presets travel as JSON so that switching preset can fill the
    whole panel in one client side step and then save it through
    ``POST /api/style``.
    """
    with context.style_lock:
        preset = context.style_preset
        values = dict(context.style_values)
    return {
        "style_preset": preset,
        "style_groups": _style_groups(values),
        "style_presets": _style_presets(),
    }


def _style_groups(values: Mapping[str, str]) -> list[dict[str, Any]]:
    """The panel rows, one group per ``mplstyle.GROUPS`` entry, in order."""
    groups: list[dict[str, Any]] = []
    for title in mplstyle.GROUPS:
        params: list[dict[str, Any]] = []
        for param in mplstyle.STYLE_PARAMS:
            if param.group != title:
                continue
            value = values.get(param.key, "")
            params.append(
                {
                    "key": param.key,
                    "kind": param.kind,
                    "width": param.width,
                    "choices": list(_style_choices(param)),
                    "default": param.default,
                    "value": value,
                    "colors": (
                        mplstyle.parse_colors(value)
                        if param.kind == "colors"
                        else []
                    ),
                }
            )
        groups.append({"title": title, "params": params})
    return groups


def _style_choices(param: mplstyle.StyleParam) -> tuple[str, ...]:
    """The closed list of one entry; ``image.cmap`` uses the ``-cmap`` whitelist."""
    return mplstyle.COLORMAPS if param.kind == "cmap" else param.choices


def _style_presets() -> dict[str, dict[str, str]]:
    """The shipped sheets, as the JSON the preset selector fills from."""
    return {name: mplstyle.load_preset(name) for name in mplstyle.PRESET_NAMES}


def _hidden_params(spec: core.CommandSpec) -> frozenset[str]:
    """The fields the panel never renders for this command.

    ``-f`` always belongs to the file area. ``-o`` is hidden while the web layer
    owns the output path: every figure command and every ``requires_output``
    plain command. A plain command whose output the user may name (``xvg_ave``),
    ``mdp_gen`` (whose ``-o`` is the template choice) and ``show_style`` (whose
    ``-o`` is the style sheet choice) keep their field.
    """
    hidden = set(HIDDEN_PARAMS)
    if spec.figure or spec.requires_output:
        hidden.add("output")
    return frozenset(hidden)


def _hidden_for(spec: core.CommandSpec, param: core.ParamSpec) -> bool:
    """Tell whether one parameter is owned by the web layer."""
    return param.name in _hidden_params(spec)


def _param_layout(
    spec: core.CommandSpec,
) -> tuple[list[core.ParamSpec], list[core.ParamSpec]]:
    """Split the parameters into the visible block and the collapsed one.

    ``-f`` is never rendered (the file area owns it) and ``-o`` is hidden while
    the web layer owns the path. Every other option is an ordinary widget, ``-c``
    included: it is a plain text field now that no input file is parsed.
    """
    visible: list[core.ParamSpec] = []
    advanced: list[core.ParamSpec] = []
    for param in spec.params:
        if _hidden_for(spec, param):
            continue
        if param.tier == "advanced":
            advanced.append(param)
        else:
            visible.append(param)
    visible.sort(key=lambda item: TIER_ORDER.get(item.tier, len(TIER_ORDER)))
    return visible, advanced



# --------------------------------------------------------------------------- #
# Response payloads and scratch directories
# --------------------------------------------------------------------------- #


def _field_errors_payload(
    errors: Sequence[core.FieldError],
) -> list[dict[str, str]]:
    """Field errors as the plain dicts the templates and JSON clients expect."""
    return [{"field": error.field, "message": error.message} for error in errors]


def _new_run_dir(runs_root: Path) -> Path:
    """Create the per-job scratch directory before the job itself exists.

    ``JobManager`` mints the job id internally, so the directory name is drawn
    here from the same kind of token (``uuid4``) and handed to ``start()``.
    ``Job.run_dir`` stays the authoritative location: downloads and artifact
    scans read it off the job instead of rebuilding it from the id.
    """
    run_dir = runs_root / uuid.uuid4().hex[:RUN_DIR_TOKEN_LENGTH]
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def _write_style_file(context: _Context, run_dir: Path) -> None:
    """Write the session style sheet into one run directory, exactly one file.

    DIT's ``load_style()`` scans the working directory and takes
    ``os.listdir()[0]`` when it finds a single ``*.mplstyle``; the run directory
    therefore carries one sheet and nothing else of that suffix. The preset name
    is the file name (``DIT``, ``science``, ``nature`` or ``custom``), and the
    values are snapshotted under the lock so a concurrent ``POST /api/style``
    cannot write a half updated sheet.
    """
    with context.style_lock:
        preset = context.style_preset
        values = dict(context.style_values)
    (run_dir / mplstyle.file_name(preset)).write_text(
        mplstyle.serialize(values), encoding="utf-8"
    )


# --------------------------------------------------------------------------- #
# Job payloads
# --------------------------------------------------------------------------- #


def _elapsed(job: Job) -> float | None:
    """Seconds since start, rounded; ``None`` while the job is still pending."""
    seconds = job.elapsed()
    if seconds is None:
        return None
    return round(seconds, ELAPSED_DECIMALS)


def _artifact_payload(artifact: core.Artifact) -> dict[str, Any]:
    """One artifact as the JSON API spells it."""
    return {
        "name": artifact.name,
        "rel_path": artifact.rel_path,
        "size": artifact.size,
        "kind": artifact.kind,
    }


def _job_payload(job: Job) -> dict[str, Any]:
    """One history entry: the run state, its timing and its artifacts.

    ``started`` is the wall clock time the job was created, i.e. Unix seconds;
    ``elapsed`` is the monotonic duration the runner measured, rounded like the
    detail route reports it. ``images`` and ``interactives`` are the image and
    HTML subsets of ``artifacts``, carrying only the two members
    ``/chart/{job_id}`` needs to address one.
    """
    artifacts = core.scan_artifacts(job.run_dir)
    return {
        "job_id": job.id,
        "command": job.command,
        "status": job.status,
        "started": job.created,
        "elapsed": _elapsed(job),
        "returncode": job.returncode,
        "images": [
            {"name": artifact.name, "rel_path": artifact.rel_path}
            for artifact in artifacts
            if artifact.kind == "image"
        ],
        "interactives": [
            {"name": artifact.name, "rel_path": artifact.rel_path}
            for artifact in artifacts
            if artifact.kind == "html"
        ],
        "artifacts": [_artifact_payload(artifact) for artifact in artifacts],
    }


# --------------------------------------------------------------------------- #
# `dit web`
# --------------------------------------------------------------------------- #


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse the ``dit web`` options (kept out of ``Parameters`` on purpose)."""
    parser = argparse.ArgumentParser(
        prog="dit web",
        description="Serve the DuIvyTools web interface on the local machine.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"port to listen on, tried upwards for {PORT_SCAN_LIMIT} ports",
    )
    parser.add_argument(
        "--host", default=DEFAULT_HOST, help="address to bind (default 127.0.0.1)"
    )
    parser.add_argument(
        "--root",
        default="",
        help=(
            "restrict the file browser to DIR only (default: the whole"
            " filesystem); hand typed or pasted absolute paths are not"
            " restricted by --root"
        ),
    )
    parser.add_argument(
        "--runs",
        default="",
        help=(
            "run directory root (default <current directory>/"
            f"{RUNS_DIR_NAME}); it is cleared at start up and removed on exit"
        ),
    )
    parser.add_argument(
        "--token", default="", help="access token; required for a non loopback host"
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="do not open a browser"
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def serve(argv: Sequence[str] | None = None) -> None:
    """Start the local web interface (`dit web`)."""
    import uvicorn

    arguments = _parse_args(argv)
    is_local = _is_loopback(arguments.host)
    browse_root = _browse_root(arguments.root)
    browse_start = browse_root or os.path.realpath(os.getcwd())
    browse_mode = (
        "picker" if is_local and picker_available() else DEFAULT_BROWSE_MODE
    )
    port = _free_port(arguments.host, arguments.port)
    token = arguments.token or _random_token(arguments.host)
    try:
        application = create_app(
            runs_dir=arguments.runs or None,
            browse_mode=browse_mode,
            browse_start=browse_start,
            browse_root=browse_root,
            token=token,
        )
    except RuntimeError as error:
        # The runs root is checked before the server starts: a directory that
        # cannot be written must fail here, not when the user clicks Draw.
        raise SystemExit(f"dit web: {error}") from None
    urls = _serve_urls(arguments.host, port, token)
    for url in urls:
        print(f"DuIvyTools web interface: {url}", flush=True)
    if browse_root:
        print(f"browse: restricted to {browse_root} ({browse_mode})", flush=True)
    else:
        print(f"browse: unrestricted, starts at {browse_start}", flush=True)
        if not is_local:
            print(
                "warning: the whole filesystem is reachable from the network;"
                " pass --root DIR to confine it",
                flush=True,
            )
    print(
        "note: --root only limits the file browser; hand typed or pasted"
        " absolute paths are not restricted",
        flush=True,
    )
    print(f"browse mode: {browse_mode}", flush=True)
    print(f"runs: {application.state.runs_root} (removed on exit)", flush=True)
    if _auto_open_browser(arguments.host, arguments.no_browser):
        threading.Timer(BROWSER_DELAY, _open_browser, args=(urls[0],)).start()
    uvicorn.run(application, host=arguments.host, port=port, log_level="warning")


#: Text mode browsers fall back to a terminal this process does not own.
CONSOLE_BROWSERS = frozenset({"www-browser", "links", "links2", "elinks", "lynx", "w3m"})


def _auto_open_browser(host: str, no_browser: bool) -> bool:
    """Tell whether the page should open itself.

    A loopback binding means the person who started the server is sitting in
    front of it, so opening the page is a convenience. A wildcard or LAN bind is
    usually chosen so that *another* machine can reach the port, and stealing
    the local desktop with a 127.0.0.1 tab is not what was asked for; the
    printed URLs are the way in there.
    """
    return not no_browser and _is_loopback(host)


def _open_browser(url: str) -> None:
    """Open the page in a real browser, silently doing nothing when there is one.

    Under WSL the default lookup can land on ``www-browser``/``lynx``, which
    then fails with ``tcgetpgrp`` because there is no tty; there is nothing to
    open the page with in that case, and printing a failure would only worry the
    user who can click the printed URL themselves.
    """
    try:
        browser = webbrowser.get()
        if getattr(browser, "name", "") in CONSOLE_BROWSERS:
            return
        browser.open(url)
    except (webbrowser.Error, OSError):
        return


def _random_token(host: str) -> str:
    """A generated token for non loopback bindings; empty for loopback ones."""
    return "" if _is_loopback(host) else secrets.token_urlsafe(TOKEN_BYTES)


def _is_loopback(host: str) -> bool:
    """Tell whether a bind address stays on this machine."""
    return host.strip().lower() in LOOPBACK_HOSTS


def _serve_urls(host: str, port: int, token: str) -> list[str]:
    """Every address the interface answers on, loopback first."""
    if host.strip().lower() not in WILDCARD_HOSTS:
        return [_start_url(host, port, token)]
    return [_start_url("127.0.0.1", port, token)] + [
        _start_url(address, port, token) for address in _local_ipv4_addresses()
    ]


def _local_ipv4_addresses() -> list[str]:
    """The non-loopback IPv4 addresses of this machine, best effort."""
    found: set[str] = set()
    try:
        found.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            found.add(probe.getsockname()[0])
        finally:
            probe.close()
    except OSError:
        pass
    return sorted(
        address for address in found
        if not address.startswith(("127.", "169.254.", "0."))
    )


def _start_url(host: str, port: int, token: str) -> str:
    """The URL to print and to hand to the browser."""
    display = "127.0.0.1" if host.strip().lower() in WILDCARD_HOSTS else host
    url = f"http://{display}:{port}/"
    return f"{url}?{urlencode({'token': token})}" if token else url


def _free_port(host: str, port: int) -> int:
    """First free port in ``[port, port + PORT_SCAN_LIMIT]``; exits when busy.

    ``--port 0`` asks the operating system for a port. The number it hands out is
    resolved here, because printing the requested ``0`` would announce a URL that
    nothing listens on.
    """
    if port == 0:
        return _ephemeral_port(host)
    for candidate in range(port, port + PORT_SCAN_LIMIT + 1):
        if _port_free(host, candidate):
            return candidate
    raise SystemExit(
        f"no free port in {port}-{port + PORT_SCAN_LIMIT}, "
        "pick another one with --port"
    )


def _ephemeral_port(host: str) -> int:
    """The free port the operating system hands out for this host."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        probe.bind((host, 0))
        return int(probe.getsockname()[1])


def _port_free(host: str, port: int) -> bool:
    """Probe one address/port by binding it (a busy port never reports free)."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.bind((host, port))
    except OSError:
        return False
    return True
