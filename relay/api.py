"""Stateless decision API. Only the review endpoint produces a manifest."""
import csv
import io
import logging
import time
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .planning import archive, forecast, plan

WEB = Path(__file__).resolve().parent.parent / "web"
app = FastAPI(title="StockRelay", version="1.0.0", docs_url=None, redoc_url=None)
log = logging.getLogger("uvicorn.error")
slots = BoundedSemaphore(5)
live_slots = BoundedSemaphore(2)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    mode: Literal["replay", "forecast", "live"] = "replay"
    day: int = Field(24, ge=23, le=30)
    shift: Literal["am", "pm"] = "am"
    buffer: int = Field(6, ge=1, le=12)
    radius: int = Field(750, ge=250, le=4000, multiple_of=250)
    budget: int = Field(100, ge=10, le=120, multiple_of=10)


@app.middleware("http")
async def headers(request: Request, call_next):
    start = time.perf_counter()
    if len(request.scope["query_string"]) > 512:
        return Response("Query exceeds 512 bytes", status_code=414)
    if request.method not in ("GET", "HEAD"):
        return Response(status_code=405, headers={"Allow": "GET, HEAD"})
    response = await call_next(request)
    response.headers.update({
        "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store", "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
        "Server-Timing": f"app;dur={(time.perf_counter()-start)*1000:.1f}",
    })
    return response


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(WEB / "index.html")


@app.get("/health")
def health():
    return {"status": "ok", "records": archive()["quality"]["accepted"]}


@app.get("/api/evaluation")
def evaluation():
    data = archive()
    return {"quality": data["quality"], "stations": len(data["sites"]),
            "source": data["source"], "sha256": data["sha256"],
            "am": forecast("am")[1], "pm": forecast("pm")[1]}


@lru_cache(maxsize=48)
def cached(policy):
    return plan(**policy.model_dump())


def decide(policy):
    pool = live_slots if policy.mode == "live" else slots
    if not pool.acquire(blocking=False):
        raise HTTPException(503, "Busy. Please retry in a few seconds.", headers={"Retry-After": "5"})
    try:
        if policy.mode != "live":
            return cached(policy)
        try:
            return plan(**policy.model_dump())
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
            log.warning("GBFS unavailable: %s", type(exc).__name__)
            raise HTTPException(503, "No fresh Oslo feed. Retry later or select Replay for archived data.") from exc
    finally:
        pool.release()


@app.get("/api/plan")
def get_plan(policy: Annotated[Policy, Query()]):
    """Generate a proposal without reserving bikes or changing operator data."""
    return decide(policy)


class Review(Policy):
    reviewed: Literal["yes"]
    plan_id: str = Field(pattern=r"^[0-9a-f]{20}$")


@app.get("/api/manifest.csv")
def export(review: Annotated[Review, Query()]):
    """Recompute the plan and refuse outdated reviews. Station IDs only."""
    policy = Policy(**review.model_dump(exclude={"reviewed", "plan_id"}))
    result = decide(policy)
    if review.plan_id != result["id"]:
        raise HTTPException(409, "The data or policy changed. Refresh and review the new plan.")
    if not result["moves"]:
        raise HTTPException(409, "No eligible transfers.")
    buf = io.StringIO(newline="")
    out = csv.writer(buf)
    out.writerow(["proposal_id", "mode", "window_oslo_or_unix", "from_id", "to_id", "bikes",
                  "direct_metres", "max_metres", "buffer", "budget", "source"])
    window = result["updated"] or f"2025-09-{policy.day} {policy.shift}"
    for move in result["moves"]:
        out.writerow(["SR-" + result["id"], policy.mode, window, *move, policy.radius,
                      policy.buffer, policy.budget, "Oslo City Bike NLOD 2.0 - derived plan"])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="stockrelay-{review.plan_id}.csv"'})


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/api/advice")
def advise(policy: Annotated[Policy, Query()]):
    """Find a verified minimum direct radius in 250-metre increments."""
    from .advisor import propose

    snapshot = decide(policy)
    if not slots.acquire(blocking=False):
        raise HTTPException(503, "Advisor busy. Please retry.", headers={"Retry-After": "5"})
    try:
        stations = snapshot["stations"]
        sites = {s["id"]: (s["name"], s["lat"], s["lon"]) for s in stations}
        supply = {s["id"]: s["balance"] for s in stations if s["balance"] > 0}
        demand = {s["id"]: -s["balance"] for s in stations if s["balance"] < 0}
        result = propose(sites, supply, demand, policy.budget)
        return {"plan_id": snapshot["id"], **result}
    finally:
        slots.release()
