"""Single-process, loopback-only demo. No upload directory or background workers."""

from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .agent import Decision, Investigation
from .demo import example
from .records import MAX_BYTES, DataError
from .report import markdown

STATIC = Path(__file__).with_name("static")
app = FastAPI(title="SlicePilot", version="0.1.0", redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")
TTL = 1800
CAPACITY = 12
_lock = Lock()
_runs: dict[str, tuple[float, Investigation]] = {}


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline: Annotated[str, Field(min_length=1, max_length=MAX_BYTES)]
    candidate: Annotated[str, Field(min_length=1, max_length=MAX_BYTES)]


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Decision


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method == "POST":
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "仅限本地页面"}, 403)
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 9 or int(size) > MAX_BYTES * 4 + 1024:
            return JSONResponse({"detail": "请求过大或缺少长度"}, 413)
        if (
            int(size)
            and request.headers.get("content-type", "").split(";")[0] != "application/json"
        ):
            return JSONResponse({"detail": "请使用 JSON"}, 415)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, __: RequestValidationError):
    return JSONResponse({"detail": "请求格式不符合要求，请检查文件、大小或复核选项"}, 422)


def _prune():
    now = monotonic()
    for key, (created, _) in list(_runs.items()):
        if now - created >= TTL:
            del _runs[key]


def _remember(run):
    with _lock:
        _prune()
        if len(_runs) >= CAPACITY:
            del _runs[next(iter(_runs))]
        _runs[run.id] = (monotonic(), run)
        return run.snapshot()


def _get(key):
    _prune()
    if key not in _runs:
        raise HTTPException(404, "报告已过期，请重新运行诊断")
    return _runs[key][1]


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.post("/api/demo")
def demo():
    return _remember(Investigation(*example()))


@app.get("/api/example/{side}")
def sample(side: str):
    if side not in ("baseline", "candidate"):
        raise HTTPException(404)
    data = example()[int(side == "candidate")]
    return PlainTextResponse(
        data, headers={"Content-Disposition": f'attachment; filename="{side}.jsonl"'}
    )


@app.post("/api/runs")
def create_run(files: Upload):
    try:
        return _remember(Investigation(files.baseline, files.candidate))
    except DataError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/runs/{key}/review")
def review(key: str, body: Review):
    with _lock:
        try:
            return _get(key).review(body.decision)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc


@app.get("/api/runs/{key}/report")
def report(key: str):
    with _lock:
        text = markdown(_get(key).snapshot())
    return PlainTextResponse(
        text,
        headers={
            "Content-Disposition": 'attachment; filename="slicepilot-report.md"',
        },
    )
