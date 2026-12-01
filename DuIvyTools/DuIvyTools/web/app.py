"""
app module is part of DuIvyTools. This module is the transport layer of the local
web interface: the FastAPI application factory, the routes, the response headers
and the three error channels.

It is deliberately thin glue. Everything the interface knows lives in ``core.py``
(pure functions: schema, argv, validation, workspace and artifact scanning) and
every side effect lives in ``jobs.py`` (the subprocess runner). A page handler
only resolves a selection, asks ``core`` for values and renders.

Two invariants are enforced here rather than in the templates:

* INV-5 -- a GET handler never starts a process and never writes a file. The only
  write paths are ``POST /run`` (one run directory), ``POST /workspace`` (the
  recent workspace store) and ``POST /api/job/{id}/cancel``.
* INV-8 -- the main area of a page carries exactly one of the three state
  containers, marked with ``data-state="empty" | "form" | "result"``. Templates
  must keep that attribute; the transport tests assert it.

Template contract (variable names the front-end relies on):

* every page: ``root``, ``index``, ``recent_jobs``, ``state``, ``toolbox``
  (``[{"name", "label"}]`` for the four fixed toolbox commands) and ``error``
  (the ``?error=`` banner text);
* ``state == "empty"``: ``recent_workspaces``;
* ``state == "form"``: ``spec``, ``command_options``, ``selection``, ``metadata``,
  ``preview``, ``form_values``, ``field_errors``, ``picker_files``
  (``[{"path", "name", "kind"}]``: the workspace files plus the gmx ascii dumps
  the toolbox commands read);
* ``state == "result"``: ``job`` (including ``cursor``, the ``since`` value to poll
  with next), ``artifacts``, ``log_tail``;
* ``error.html``: ``code``, ``message`` (plus the common page variables).

``GET /`` is the stable entry point and always renders S0; the three packaged
templates are required assets, and a missing one is reported as a broken install
rather than papered over by a second, in-module UI.

Written by DuIvy and provided to you by GPLv3 license.
"""

from __future__ import annotations

import argparse
import mimetypes
import os
import secrets
import socket
import threading
import time
import uuid
import webbrowser
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.templating import Jinja2Templates

from . import core
from .jobs import Job, JobManager, RunInProgress, Spawn

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

APP_TITLE = "DuIvyTools Web"

WEB_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"

#: Templates the pages cannot be built without; a missing one is a broken
#: install (``package_data``), so start-up says so instead of degrading.
REQUIRED_TEMPLATES = ("base.html", "console.html", "error.html")
MISSING_TEMPLATE = "missing template: {}"

#: Suffixes of the gmx ascii dumps ``dssp`` / ``dccm_ascii`` read. They are not
#: workspace-indexed (no command consumes them by file kind), so the file pickers
#: scan for them separately, under the same confinement as every other path.
PICKER_ASCII_SUFFIXES: tuple[str, ...] = (".dat", ".txt", ".ascii")
PICKER_ASCII_KIND = "ascii"
PICKER_ASCII_LIMIT = 1000

RUNS_DIR_NAME = "web_runs"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8888
PORT_SCAN_LIMIT = 10
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
WILDCARD_HOSTS = frozenset({"0.0.0.0", "::", ""})
TOKEN_COOKIE = "dit_token"
TOKEN_BYTES = 16
BROWSER_DELAY = 0.5

#: Name of the fixed directory ``/api/preview`` builds its argv against. It is
#: never created: the preview only needs the paths a real run would use.
PREVIEW_RUN_NAME = "_preview"
PREVIEW_COMMAND_PREFIX = "dit "
RUN_DIR_TOKEN_LENGTH = 8

GZIP_MINIMUM_SIZE = 1024
API_PREFIX = "/api/"
DOWNLOAD_PREFIX = "/download/"
STATIC_PREFIX = "/static/"

STATIC_CACHE_CONTROL = "no-cache"
PAGE_CACHE_CONTROL = "no-store"
ARTIFACT_CACHE_CONTROL = "private, max-age=31536000, immutable"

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

REDIRECT_FOUND = 302
STATUS_INTERNAL_ERROR = 500
STATUS_UNAUTHORIZED = 401
STATUS_NOT_MOUNTED = 409
STATUS_UNPROCESSABLE = 422
LOG_TAIL_LINES = 300
RECENT_JOBS_LIMIT = 8
ELAPSED_DECIMALS = 1

FILE_PARAM_KINDS = ("file", "file_multi")

INTERNAL_ERROR = "internal error"
JOB_NOT_FOUND = "任务不存在"
NOT_MOUNTED = "请先挂载工作区"
MOUNT_REQUIRED = "请填写工作区路径"
TOKEN_REQUIRED = "token required"
DOWNLOAD_FALLBACK_NAME = "download"
UNSUPPORTED_KIND = "不支持的文件类型：{}"
MISSING_FILE = "文件不存在：{}"
UNKNOWN_COMMAND = "未知命令：{}"
UNKNOWN_TOOL = "工具箱中没有命令：{}"
WRONG_COMMAND = "命令 {} 不能处理 {} 文件"
MISSING_NAME = "缺少文件参数 name"
BAD_BODY = "请求体不是合法 JSON"
BAD_FORM = "form 必须是对象"


# --------------------------------------------------------------------------- #
# Application context
# --------------------------------------------------------------------------- #


@dataclass
class _Context:
    """The per-application pieces every route needs."""

    store: dict[str, Any]
    manager: JobManager
    runs_root: Path
    templates: Jinja2Templates


def create_app(
    root: str | None = None,
    runs_dir: str | None = None,
    *,
    token: str = "",
    spawn: Spawn | None = None,
) -> FastAPI:
    """Build the DIT web application.

    Args:
        root: workspace to mount at start-up; ``None`` leaves the empty state.
        runs_dir: root of the per-job scratch directories, defaulting to
            ``~/.cache/DuIvyTools/web_runs``. It must never be inside the
            workspace, so that a run cannot modify the user's files.
        token: access token; empty disables the guard (loopback use only).
        spawn: subprocess factory. Injected by tests so that no real command is
            started; production leaves it to ``JobManager``.

    Returns:
        FastAPI: the configured application. ``app.state.store`` is the server
        side state dict, ``app.state.runs_root`` the scratch root.
    """
    runs_root = Path(os.path.realpath(str(runs_dir or _default_runs_dir())))
    context = _Context(
        store=_new_store(),
        manager=JobManager(runs_root, spawn=spawn),
        runs_root=runs_root,
        templates=_templates(),
    )
    context.store["jobs"] = context.manager
    application = FastAPI(
        title=APP_TITLE,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan(context.manager),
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
    if root:
        _mount_workspace(context, str(root), remember=False)
    return application


def _new_store() -> dict[str, Any]:
    """Create the server side state: single user, single workspace, one run."""
    return {
        "root": None,
        "index": None,
        "jobs": None,
        "selected": None,
        "command": None,
        "form_values": {},
        "field_errors": [],
        "lock": threading.RLock(),
    }


def _default_runs_dir() -> Path:
    """Default scratch root; never inside a workspace, never the current dir."""
    return Path(os.path.expanduser("~")) / ".cache" / "DuIvyTools" / RUNS_DIR_NAME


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


def _lifespan(manager: JobManager) -> Callable[[FastAPI], Any]:
    """Build the lifespan that stops every job when the server exits."""

    @asynccontextmanager
    async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
        yield
        manager.shutdown()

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
    """Attach every route of the interface, in page / fragment / api order."""
    application.add_api_route("/", _index, methods=["GET"])
    application.add_api_route("/workspace", _post_workspace, methods=["POST"])
    application.add_api_route("/f/{kind}/{name:path}", _select_file, methods=["GET"])
    application.add_api_route("/c/{command}", _select_tool, methods=["GET"])
    application.add_api_route("/run", _run, methods=["POST"])
    application.add_api_route("/j/{job_id}", _job_page, methods=["GET"])
    application.add_api_route("/x/form", _form_fragment, methods=["GET"])
    application.add_api_route("/api/preview", _api_preview, methods=["POST"])
    application.add_api_route("/api/job/{job_id}", _api_job, methods=["GET"])
    application.add_api_route(
        "/api/job/{job_id}/cancel", _api_cancel, methods=["POST"]
    )
    application.add_api_route(
        "/download/{job_id}/{name:path}", _download, methods=["GET"]
    )


def _index(request: Request) -> Response:
    """The stable entry point: always S0, whatever is selected elsewhere.

    Entering an action happens through ``/f/...``, ``/c/...`` or ``/x/form``;
    ``/`` stays the workspace switcher, so a browser refresh never drops the user
    back into a form they have left, and a plain ``<a href="/">`` is a valid
    "switch workspace" control.
    """
    return _render_console(request, "empty", _empty_payload())


def _empty_payload() -> dict[str, Any]:
    """S0 extras: the remembered workspace roots (read only)."""
    return {"recent_workspaces": core.recent_workspaces()}


async def _post_workspace(request: Request) -> Response:
    """Mount a workspace directory, S0 -> S0 (mounted) via a redirect."""
    fields = await _read_form(request)
    raw = str(fields.get("root") or "").strip()
    context = _context(request)
    message = _mount_workspace(context, raw) if raw else MOUNT_REQUIRED
    if message:
        return _redirect(_with_error("/", message))
    return _redirect("/")


def _mount_workspace(
    context: _Context, raw: str, remember: bool = True
) -> str | None:
    """Mount a directory; return an error message, or ``None`` on success."""
    candidate = os.path.abspath(os.path.expanduser(raw.strip()))
    if not os.path.isdir(candidate):
        return f"目录不存在：{raw}"
    resolved = os.path.realpath(candidate)
    index = core.scan_workspace(resolved)
    with context.store["lock"]:
        context.store.update(
            root=resolved,
            index=index,
            selected=None,
            command=None,
            form_values={},
            field_errors=[],
        )
    if remember:
        core.remember_workspace(resolved)
    return None


def _select_file(
    request: Request, kind: str, name: str, command: str | None = None
) -> Response:
    """S1 for one workspace file (`/f/{kind}/{name}`)."""
    if kind not in core.SUPPORTED_INPUT_KINDS:
        raise HTTPException(status_code=404, detail=UNSUPPORTED_KIND.format(kind))
    context = _context(request)
    root = _require_root(context)
    path = _confine_or_400(root, name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail=MISSING_FILE.format(name))
    selection = _file_selection(root, kind, path)
    spec = _spec_for(selection, command)
    _remember_selection(context, selection, spec)
    return _render_form(request, spec, selection)


def _select_tool(request: Request, command: str) -> Response:
    """S1 for one toolbox command (`/c/{command}`)."""
    if command not in core.TOOLBOX_COMMANDS:
        raise HTTPException(status_code=404, detail=UNKNOWN_TOOL.format(command))
    context = _context(request)
    selection = _tool_selection()
    spec = core.COMMANDS[command]
    _remember_selection(context, selection, spec)
    return _render_form(request, spec, selection)


async def _run(request: Request) -> Response:
    """Submit one run: validate, build the argv, start the job, redirect to S2."""
    context = _context(request)
    fields = await _read_form(request)
    command = str(fields.get("command") or "").strip()
    spec = core.COMMANDS.get(command)
    if spec is None:
        raise HTTPException(status_code=400, detail=UNKNOWN_COMMAND.format(command))
    selection = _selection_from_form(context, spec, fields)
    submitted, errors = _resolve_files(spec, fields, context.store["root"])
    errors = errors + core.validate(spec, submitted)
    if errors:
        return _reject(context, selection, spec, submitted, errors)
    try:
        run_dir = _new_run_dir(context.runs_root)
        argv = core.build_argv(spec, submitted, run_dir)
        job = context.manager.start(spec.name, argv, run_dir)
    except RunInProgress as error:
        return _reject(context, selection, spec, submitted, [], str(error))
    except (OSError, ValueError) as error:
        return _reject(context, selection, spec, submitted, [], str(error))
    _store_form(context, selection, spec, submitted, [])
    return _redirect(f"/j/{job.id}")


def _reject(
    context: _Context,
    selection: Mapping[str, Any],
    spec: core.CommandSpec,
    values: Mapping[str, Any],
    errors: Sequence[core.FieldError],
    message: str | None = None,
) -> Response:
    """Send a failed submit back to S1 with the input kept and an error banner."""
    _store_form(context, selection, spec, values, errors)
    detail = message or (errors[0].message if errors else INTERNAL_ERROR)
    return _redirect(_with_error(_form_location(selection, spec.name), detail))


def _job_page(request: Request, job_id: str) -> Response:
    """S2: the observation window of one run (read only)."""
    job = _context(request).manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=JOB_NOT_FOUND)
    payload = {
        "job": _job_summary(job),
        "artifacts": core.scan_artifacts(job.run_dir),
        "log_tail": job.tail(LOG_TAIL_LINES),
    }
    return _render_console(request, "result", payload)


def _form_fragment(
    request: Request,
    command: str | None = None,
    kind: str | None = None,
    name: str | None = None,
) -> Response:
    """Return the whole page for another action, so pjax can swap main.content."""
    context = _context(request)
    selection = _fragment_selection(context, kind, name)
    spec = _spec_for(selection, command)
    _remember_selection(context, selection, spec)
    return _render_form(request, spec, selection)


def _fragment_selection(
    context: _Context, kind: str | None, name: str | None
) -> dict[str, Any]:
    """Resolve the selection of a form fragment request (falls back to the store)."""
    if kind == "tool":
        return _tool_selection()
    if kind:
        if kind not in core.SUPPORTED_INPUT_KINDS:
            raise HTTPException(status_code=400, detail=UNSUPPORTED_KIND.format(kind))
        if not name:
            raise HTTPException(status_code=400, detail=MISSING_NAME)
        root = _require_root(context)
        return _file_selection(root, kind, _confine_or_400(root, name))
    with context.store["lock"]:
        current = context.store["selected"]
    if current is None:
        raise HTTPException(status_code=400, detail=MISSING_NAME)
    return dict(current)


# --------------------------------------------------------------------------- #
# JSON API
# --------------------------------------------------------------------------- #


async def _api_preview(request: Request) -> Response:
    """Dry run one form: argv, quoted command line and field level errors."""
    context = _context(request)
    payload = await _json_body(request)
    command = str(payload.get("command") or "").strip()
    spec = core.COMMANDS.get(command)
    if spec is None:
        raise HTTPException(status_code=400, detail=UNKNOWN_COMMAND.format(command))
    form = payload.get("form") or {}
    if not isinstance(form, dict):
        raise HTTPException(status_code=400, detail=BAD_FORM)
    resolved, errors = _resolve_files(spec, form, context.store["root"])
    errors = errors + core.validate(spec, resolved)
    argv, text = _preview_argv(context, spec, resolved)
    return JSONResponse(
        {
            "argv": argv,
            "text": text,
            "errors": _field_errors_payload(errors),
            "ok": not errors,
        }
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
# Download
# --------------------------------------------------------------------------- #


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


def _media_type(filename: str) -> str:
    """Guess the content type of an artifact, defaulting to octets."""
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
    payload = _page_context(context, request, "empty")
    payload.update({"code": code, "message": message})
    return context.templates.TemplateResponse(
        request, "error.html", payload, status_code=code
    )


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def _render_console(
    request: Request,
    view: str,
    extra: Mapping[str, Any],
    status: int = 200,
) -> Response:
    """Render one of the three mutually exclusive main area states."""
    context = _context(request)
    payload = _page_context(context, request, view)
    payload.update(extra)
    return context.templates.TemplateResponse(
        request, "console.html", payload, status_code=status
    )


def _render_form(request: Request, spec: core.CommandSpec,
                 selection: Mapping[str, Any]) -> Response:
    """Render S1 for one command and selection."""
    payload = _form_payload(_context(request), spec, selection)
    return _render_console(request, "form", payload)


def _page_context(
    context: _Context, request: Request, view: str
) -> dict[str, Any]:
    """The variables every page receives, whatever its state."""
    with context.store["lock"]:
        root = context.store["root"]
        index = context.store["index"]
    return {
        "root": root,
        "index": index,
        "recent_jobs": _recent_jobs(context.manager),
        "state": view,
        "toolbox": _toolbox_options(),
        "error": request.query_params.get("error"),
    }


def _toolbox_options() -> list[dict[str, str]]:
    """The four fixed toolbox entries, in sidebar order, as ``{name, label}``."""
    return [
        {"name": name, "label": name} for name in core.TOOLBOX_COMMANDS
    ]


def _form_payload(
    context: _Context, spec: core.CommandSpec, selection: Mapping[str, Any]
) -> dict[str, Any]:
    """S1 variables: schema, actions, metadata, preview and current values."""
    with context.store["lock"]:
        values = dict(context.store["form_values"])
        field_errors = list(context.store["field_errors"])
    argv, text = _preview_argv(context, spec, values)
    return {
        "spec": spec,
        "command_options": _command_options(selection["kind"], spec.name),
        "selection": dict(selection),
        "metadata": _metadata(selection),
        "preview": text,
        "form_values": values,
        "field_errors": _field_errors_payload(field_errors),
        "picker_files": _picker_files(context),
    }


def _picker_files(context: _Context) -> list[dict[str, str]]:
    """Every file a form may pick, with its absolute path and display name.

    ``core.scan_workspace`` indexes only the four kinds a command consumes by
    file kind (ui-design §4), because the sidebar must not offer anything that
    cannot be acted on. The file *pickers* have a different job: ``dssp`` and
    ``dccm_ascii`` read gmx ascii dumps (``.dat`` / ``.txt`` / ``.ascii``), so
    the picker list is the index plus those files. The sidebar keeps its four
    groups either way.
    """
    with context.store["lock"]:
        root = context.store["root"]
        index = context.store["index"]
    if not root or index is None:
        return []
    files = [
        {
            "path": str(Path(root) / entry.path),
            "name": entry.name,
            "kind": kind,
        }
        for kind, entries in index.groups.items()
        for entry in entries
    ]
    files.extend(_ascii_picker_files(root))
    return files


def _ascii_picker_files(root: str) -> list[dict[str, str]]:
    """List the gmx ascii dumps of a workspace, confined like every other path."""
    found: list[dict[str, str]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            if os.path.splitext(filename)[1].lower() not in PICKER_ASCII_SUFFIXES:
                continue
            if len(found) >= PICKER_ASCII_LIMIT:
                return found
            try:
                path = core.confine(root, os.path.join(dirpath, filename))
            except core.OutOfRoot:
                continue
            found.append(
                {"path": str(path), "name": filename, "kind": PICKER_ASCII_KIND}
            )
    return found


def _preview_argv(
    context: _Context, spec: core.CommandSpec, values: Mapping[str, Any]
) -> tuple[list[str], str]:
    """Build the argv a submit would use, against the fixed preview directory."""
    try:
        argv = core.build_argv(spec, values, context.runs_root / PREVIEW_RUN_NAME)
    except (TypeError, ValueError):
        return [], PREVIEW_COMMAND_PREFIX + spec.name
    return argv, PREVIEW_COMMAND_PREFIX + core.preview(argv)


def _command_options(kind: str, current: str) -> list[dict[str, Any]]:
    """The actions offered for one selection; the toolbox has exactly one."""
    names = (
        core.TOOLBOX_COMMANDS
        if kind == "tool"
        else core.COMMANDS_FOR_INPUT.get(kind, ())
    )
    return [
        {"name": name, "label": name, "selected": name == current} for name in names
    ]


def _metadata(selection: Mapping[str, Any]) -> dict[str, Any]:
    """File metadata for a file selection; the toolbox reads no workspace file."""
    if selection["kind"] == "tool" or not selection["path"]:
        return {}
    return core.file_metadata(selection["path"])


def _recent_jobs(manager: JobManager) -> list[dict[str, Any]]:
    """The sidebar's recent runs, newest first, capped."""
    return [
        {
            "id": job.id,
            "command": job.command,
            "status": job.status,
            "started": time.strftime("%H:%M:%S", time.localtime(job.created)),
        }
        for job in manager.recent()[:RECENT_JOBS_LIMIT]
    ]


def _field_errors_payload(
    errors: Sequence[core.FieldError],
) -> list[dict[str, str]]:
    """Field errors as the plain dicts the templates and JSON clients expect."""
    return [{"field": error.field, "message": error.message} for error in errors]


# --------------------------------------------------------------------------- #
# Selection and form values
# --------------------------------------------------------------------------- #


def _require_root(context: _Context) -> str:
    """Return the mounted workspace root, or refuse the request."""
    root = context.store["root"]
    if not root:
        raise HTTPException(status_code=STATUS_NOT_MOUNTED, detail=NOT_MOUNTED)
    return root


def _file_selection(root: str, kind: str, path: Path) -> dict[str, Any]:
    """Build a file selection: workspace relative name plus absolute path."""
    relative = os.path.relpath(str(path), root).replace(os.sep, "/")
    return {"kind": kind, "name": relative, "path": str(path)}


def _tool_selection() -> dict[str, Any]:
    """Build a toolbox selection: it addresses no workspace file."""
    return {"kind": "tool", "name": "", "path": ""}


def _confine_or_400(root: str, raw: str) -> Path:
    """Resolve a user supplied path inside the workspace, or refuse with a 400."""
    try:
        return core.confine(root, raw)
    except core.OutOfRoot as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


def _spec_for(
    selection: Mapping[str, Any], command: str | None
) -> core.CommandSpec:
    """Resolve the command of a selection, refusing commands bound elsewhere."""
    kind = selection["kind"]
    requested = (command or "").strip()
    if kind == "tool":
        if requested not in core.TOOLBOX_COMMANDS:
            raise HTTPException(
                status_code=400, detail=UNKNOWN_TOOL.format(requested or "(空)")
            )
        return core.COMMANDS[requested]
    allowed = core.COMMANDS_FOR_INPUT[kind]
    name = requested or core.default_command(kind)
    if name not in allowed:
        raise HTTPException(
            status_code=400, detail=WRONG_COMMAND.format(name, kind)
        )
    return core.COMMANDS[name]


def _selection_from_form(
    context: _Context, spec: core.CommandSpec, fields: Mapping[str, object]
) -> dict[str, Any]:
    """Recover the selection a submit belongs to, for the "back to the form" link.

    The store is authoritative while the user stays in one view; a submit that
    arrives without it (a second tab, or a server restarted under a stale page)
    falls back to the file the command's own input field names.
    """
    if spec.name in core.TOOLBOX_COMMANDS:
        return _tool_selection()
    with context.store["lock"]:
        current = context.store["selected"]
    if current is not None and current["kind"] == spec.group and current["name"]:
        return dict(current)
    return _selection_from_input(context, spec, fields)


def _selection_from_input(
    context: _Context, spec: core.CommandSpec, fields: Mapping[str, object]
) -> dict[str, Any]:
    """Derive a file selection from the first file argument of a submitted form."""
    root = context.store["root"]
    param = next((item for item in spec.params if item.kind in FILE_PARAM_KINDS), None)
    if root is None or param is None:
        return {"kind": spec.group, "name": "", "path": ""}
    value = _submitted(fields, param)
    tokens = value if isinstance(value, (list, tuple)) else [value]
    first = next((str(token).strip() for token in tokens if str(token).strip()), "")
    try:
        path = core.confine(root, first.split(",")[0] or ".")
    except core.OutOfRoot:
        return {"kind": spec.group, "name": "", "path": ""}
    return _file_selection(root, spec.group, path)


def _remember_selection(
    context: _Context, selection: Mapping[str, Any], spec: core.CommandSpec
) -> None:
    """Store a fresh selection, carrying over the values the new form can keep.

    Field errors survive a redirect back to the very same form (that is how a
    rejected submit shows its red text next to the offending field) and are
    dropped as soon as the user looks at something else.
    """
    with context.store["lock"]:
        carried = context.store["form_values"]
        same_form = (
            context.store["command"] == spec.name
            and context.store["selected"] == dict(selection)
        )
        errors = context.store["field_errors"] if same_form else []
        values = _seed_values(carried, spec, selection)
    _store_form(context, selection, spec, values, errors)


def _store_form(
    context: _Context,
    selection: Mapping[str, Any],
    spec: core.CommandSpec,
    values: Mapping[str, Any],
    errors: Sequence[core.FieldError],
) -> None:
    """Record what the form currently holds, so re-rendering keeps the input."""
    with context.store["lock"]:
        context.store.update(
            selected=dict(selection),
            command=spec.name,
            form_values=dict(values),
            field_errors=list(errors),
        )


def _seed_values(
    carried: Mapping[str, Any],
    spec: core.CommandSpec,
    selection: Mapping[str, Any],
) -> dict[str, Any]:
    """Keep the values that survive an action switch, then prefill the file field."""
    names = {param.name for param in spec.params}
    values = {key: value for key, value in carried.items() if key in names}
    if selection["kind"] == "tool":
        return values
    suffix = os.path.splitext(selection["name"])[1].lower()
    for param in spec.params:
        if param.kind not in FILE_PARAM_KINDS:
            continue
        if param.accepts and suffix not in param.accepts:
            continue
        if _slot_count_matches(values.get(param.name), param):
            continue
        values[param.name] = _prefill(param, selection["path"])
    return values


def _slot_count_matches(value: object, param: core.ParamSpec) -> bool:
    """Tell whether an already carried value fills the field the way it wants."""
    if _blank(value):
        return False
    if not param.slots:
        return True
    if not isinstance(value, (list, tuple)):
        return len(param.slots) == 1
    return len(value) == len(param.slots)


def _prefill(param: core.ParamSpec, path: str) -> object:
    """Prefill one file field: one value, or the first of the fixed slots."""
    if param.kind == "file":
        return path
    if param.slots:
        return [path] + [""] * (len(param.slots) - 1)
    return [path]


def _form_location(selection: Mapping[str, Any], command: str) -> str:
    """The S1 URL of a selection, for redirects and the "back" link."""
    if selection["kind"] == "tool":
        return "/c/" + quote(str(command))
    if not selection.get("name"):
        return "/"
    kind = selection["kind"]
    return (
        f"/f/{kind}/{quote(str(selection['name']), safe='/')}"
        f"?command={quote(str(command))}"
    )


def _with_error(url: str, message: str) -> str:
    """Append an ``?error=`` banner to a URL, encoded once."""
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urlencode({'error': message})}"


def _redirect(url: str) -> RedirectResponse:
    """Answer with the 302 the contract uses for every form submission."""
    return RedirectResponse(url, status_code=REDIRECT_FOUND)


# --------------------------------------------------------------------------- #
# Request parsing and path confinement
# --------------------------------------------------------------------------- #


async def _read_form(request: Request) -> dict[str, object]:
    """Read a urlencoded body into ``{field: str | list[str]}``.

    Repeated keys become lists, which is how the multi value fields (``-f``,
    ``-c``, ``-l``, ``-al``) arrive; a single occurrence stays a string, which is
    what ``core`` accepts for both shapes.
    """
    body = await request.body()
    grouped: dict[str, list[str]] = {}
    decoded = body.decode("utf-8", "replace")
    for key, value in parse_qsl(decoded, keep_blank_values=True):
        grouped.setdefault(key, []).append(value)
    return {
        key: values[0] if len(values) == 1 else values
        for key, values in grouped.items()
    }


def _resolve_files(
    spec: core.CommandSpec, form: Mapping[str, object], root: str | None
) -> tuple[dict[str, object], list[core.FieldError]]:
    """Map every submitted file argument onto a path inside the workspace."""
    resolved: dict[str, object] = dict(form)
    errors: list[core.FieldError] = []
    for param in spec.params:
        if param.kind not in FILE_PARAM_KINDS:
            continue
        value = _submitted(form, param)
        if _blank(value):
            continue
        try:
            resolved[param.name] = _confine_value(value, root)
        except core.OutOfRoot as error:
            errors.append(core.FieldError(param.name, str(error)))
    return resolved, errors


def _submitted(
    form: Mapping[str, object], param: core.ParamSpec
) -> object:
    """Read one field the way ``core`` does: by name, then long flag, then flag."""
    for key in (param.name, param.long_flag, param.flag):
        if key in form:
            return form[key]
    return None


def _blank(value: object) -> bool:
    """Tell whether a submitted value means "field left empty"."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple)):
        return all(_blank(item) for item in value)
    return False


def _confine_value(value: object, root: str | None) -> object:
    """Confine a whole field: one path, or a list of them."""
    if isinstance(value, (list, tuple)):
        return [_confine_token(item, root) for item in value]
    return _confine_token(value, root)


def _confine_token(token: object, root: str | None) -> str:
    """Confine one argument, honouring the comma groups of ``xvg_ave_bar``."""
    parts = [part.strip() for part in str(token).split(",")]
    confined = [
        _confine_once(part, root) if part else "" for part in parts
    ]
    return ",".join(confined)


def _confine_once(text: str, root: str | None) -> str:
    """Resolve one path inside the workspace root, refusing anything else."""
    if root is None:
        raise core.OutOfRoot(NOT_MOUNTED)
    return str(core.confine(root, text))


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


# --------------------------------------------------------------------------- #
# Job payloads
# --------------------------------------------------------------------------- #


def _job_summary(job: Job) -> dict[str, Any]:
    """The job fields the S2 template displays."""
    return {
        "id": job.id,
        "command": job.command,
        "status": job.status,
        "returncode": job.returncode,
        "elapsed": _elapsed(job),
        "cursor": _job_cursor(job),
        "error": job.error,
    }


def _job_cursor(job: Job) -> int:
    """Total number of log lines ever written, i.e. the next ``since`` value.

    ``len(job.lines())`` would be wrong: the in-memory deque is capped, so it
    stops growing at the buffer size while the client keeps polling. ``jobs``
    exposes the running total as the second element of ``lines_since``.
    """
    return job.lines_since(0)[1]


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


# --------------------------------------------------------------------------- #
# `dit web`
# --------------------------------------------------------------------------- #


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse the ``dit web`` options (kept out of ``Parameters`` on purpose)."""
    parser = argparse.ArgumentParser(
        prog="dit web",
        description="Serve the DuIvyTools web interface on the local machine.",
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
        "--root", default="", help="workspace to mount (default: current directory)"
    )
    parser.add_argument(
        "--runs",
        default="",
        help=f"run directory root (default ~/.cache/DuIvyTools/{RUNS_DIR_NAME})",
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
    root = os.path.realpath(arguments.root or os.getcwd())
    port = _free_port(arguments.host, arguments.port)
    token = arguments.token or _random_token(arguments.host)
    application = create_app(
        root=root, runs_dir=arguments.runs or None, token=token
    )
    url = _start_url(arguments.host, port, token)
    print(f"DuIvyTools web interface: {url}")
    print(f"workspace: {root}")
    print(f"runs: {application.state.runs_root}")
    if not arguments.no_browser:
        threading.Timer(BROWSER_DELAY, webbrowser.open, args=(url,)).start()
    uvicorn.run(application, host=arguments.host, port=port, log_level="warning")


def _random_token(host: str) -> str:
    """A generated token for non loopback bindings; empty for loopback ones."""
    return "" if _is_loopback(host) else secrets.token_urlsafe(TOKEN_BYTES)


def _is_loopback(host: str) -> bool:
    """Tell whether a bind address stays on this machine."""
    return host.strip().lower() in LOOPBACK_HOSTS


def _start_url(host: str, port: int, token: str) -> str:
    """The URL to print and to hand to the browser."""
    display = "127.0.0.1" if host.strip().lower() in WILDCARD_HOSTS else host
    url = f"http://{display}:{port}/"
    return f"{url}?{urlencode({'token': token})}" if token else url


def _free_port(host: str, port: int) -> int:
    """First free port in ``[port, port + PORT_SCAN_LIMIT]``; exits when busy."""
    for candidate in range(port, port + PORT_SCAN_LIMIT + 1):
        if _port_free(host, candidate):
            return candidate
    raise SystemExit(
        f"no free port in {port}-{port + PORT_SCAN_LIMIT}, "
        "pick another one with --port"
    )


def _port_free(host: str, port: int) -> bool:
    """Probe one address/port by binding it (a busy port never reports free)."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.bind((host, port))
    except OSError:
        return False
    return True
