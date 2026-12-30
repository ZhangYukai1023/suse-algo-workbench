"""Single-process demo. One event loop owns all task state."""
import asyncio
import json
import math
import os
import re
import secrets
import signal
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

BASE = Path(__file__).resolve().parent
RUNNER = Path(os.getenv("CALC_RUNNER", BASE / "build/runner")).resolve()
LIMIT = int(os.getenv("CALC_SLOTS", "2"))
TIMEOUT = float(os.getenv("CALC_TIMEOUT", "30"))
if not 1 <= LIMIT <= 64 or not 0 < TIMEOUT <= 86400:
    raise ValueError("Check CALC_SLOTS and CALC_TIMEOUT")
USERS = json.loads(os.getenv("CALC_USERS", "{}"))
if not USERS:
    USERS = {u: secrets.token_urlsafe(24) for u in ("alice", "bob")}
    print("临时演示密钥，仅限本机使用，重启失效", flush=True)
    for user, key in USERS.items():
        print(user, key, flush=True)
if (not isinstance(USERS, dict) or
        any(not u or not isinstance(k, str) or not re.fullmatch(r"[A-Za-z0-9_-]{24,}", k)
            for u, k in USERS.items()) or len(set(USERS.values())) != len(USERS)):
    raise ValueError("Use unique URL-safe random keys of at least 24 characters")

jobs = {}
running = {}
bearer = HTTPBearer(auto_error=False)


async def owner(auth: HTTPAuthorizationCredentials = Depends(bearer)):
    if auth and auth.credentials.isascii():
        for user, key in USERS.items():
            if secrets.compare_digest(key, auth.credentials):
                return user
    raise HTTPException(401, "访问密钥无效")


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    values: list[float] = Field(min_length=1, max_length=4096)


class Smooth(Inputs):
    algorithm: Literal["smooth"]
    window: int = Field(ge=1, le=4096, default=3, title="窗口长度")


class Scale(Inputs):
    algorithm: Literal["scale"]
    gain: float = Field(ge=-1000, le=1000, default=1.5, title="增益")
    offset: float = Field(ge=-1000, le=1000, default=0, title="偏移量")


async def compute(data):
    values = data["values"]
    params = [data["window"]] if data["algorithm"] == "smooth" else [data["gain"], data["offset"]]
    payload = " ".join(map(str, [len(values), *values, *params])) + "\n"
    with tempfile.TemporaryDirectory(prefix="calc-") as work:
        env = {k: v for k, v in os.environ.items() if k != "CALC_USERS"}
        env.update(TMPDIR=work, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
        if os.getenv("CALC_LIB_DIR"):
            env["LD_LIBRARY_PATH"] = os.environ["CALC_LIB_DIR"]
        p = await asyncio.create_subprocess_exec(
            str(RUNNER), data["algorithm"], cwd=work, env=env, start_new_session=True,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        try:
            raw, _ = await asyncio.wait_for(p.communicate(payload.encode()), TIMEOUT)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await p.wait()
            raise
        if p.returncode:
            raise ValueError("runner failed")
        result = list(map(float, raw.split()))
        if len(result) != len(values) or not all(map(math.isfinite, result)):
            raise ValueError("invalid output")
        return result


async def execute(job):
    start = time.monotonic()
    try:
        job.update(result=await compute(job["input"]), status="done")
    except asyncio.TimeoutError:
        job.update(status="failed", error="计算超时")
    except Exception:
        job.update(status="failed", error="计算失败，请检查程序、动态库依赖和数据格式")
    finally:
        job["ms"] = round((time.monotonic() - start) * 1000, 1)
        running.pop(job["user"])
        if not stopping:
            dispatch()


stopping = False


def dispatch():
    # FIFO among eligible jobs. A busy user cannot take another user's slot.
    for job in jobs.values():
        if len(running) >= LIMIT:
            break
        if job["status"] == "queued" and job["user"] not in running:
            job["status"] = "running"
            running[job["user"]] = asyncio.create_task(execute(job))


@asynccontextmanager
async def lifespan(app):
    global stopping
    stopping = False
    yield
    stopping = True
    tasks = list(running.values())
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="SUSE 算法工作台", lifespan=lifespan)


@app.get("/")
async def home():
    return FileResponse(BASE / "index.html")


@app.get("/api/me")
async def me(user=Depends(owner)):
    algorithms = []
    for name, title, model in [("smooth", "滑动平均", Smooth), ("scale", "线性变换", Scale)]:
        props = model.model_json_schema()["properties"]
        algorithms.append(dict(id=name, title=title, fields={
            k: v for k, v in props.items() if k not in ("values", "algorithm")}))
    return dict(user=user, slots=LIMIT, algorithms=algorithms)


@app.post("/api/jobs", status_code=202)
async def submit(data: Smooth | Scale, user=Depends(owner)):
    if isinstance(data, Smooth) and data.window > len(data.values):
        raise HTTPException(422, "窗口长度不能超过样本数")
    if any(abs(v) > 1e12 for v in data.values):
        raise HTTPException(422, "输入绝对值不能超过 10¹²")
    active = [j for j in jobs.values() if j["status"] in ("queued", "running")]
    if len(active) >= 32 or sum(j["user"] == user for j in active) >= 4:
        raise HTTPException(429, "待处理任务已达上限，请稍后重试")
    completed = [i for i, j in jobs.items() if j["user"] == user and j["status"] in ("done","failed")]
    for i in completed[:-16]:
        del jobs[i]
    jid = secrets.token_hex(16)
    jobs[jid] = dict(id=jid, user=user, input=data.model_dump(), status="queued", created=time.time())
    dispatch()
    return dict(id=jid, status=jobs[jid]["status"])


@app.get("/api/jobs")
async def history(user=Depends(owner)):
    return [dict(id=i, algorithm=j["input"]["algorithm"], status=j["status"], created=j["created"])
            for i, j in reversed(jobs.items()) if j["user"] == user]


@app.get("/api/jobs/{jid}")
async def detail(jid: str, user=Depends(owner)):
    job = jobs.get(jid)
    if not job or job["user"] != user:
        raise HTTPException(404, "任务不存在")
    return job


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8765")))
