import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from routers import news, users, favorite, history, ai
from fastapi.middleware.cors import CORSMiddleware

from ai import rag
from config.cache_conf import redis_client
from config.db_conf import AsyncSessionLocal
from utils.exception_handlers import register_exception_handlers

app = FastAPI()

register_exception_handlers(app)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return RedirectResponse("/demo/")


@app.get("/healthz")
async def healthz():
    """依赖健康检查：MySQL / Redis / 向量库，任一不通返回 503，方便部署时探活。"""
    services = {}

    t = time.perf_counter()
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        services["mysql"] = {"ok": True, "ms": round((time.perf_counter() - t) * 1000)}
    except Exception as e:
        services["mysql"] = {"ok": False, "error": str(e)[:200]}

    t = time.perf_counter()
    try:
        await redis_client.ping()
        services["redis"] = {"ok": True, "ms": round((time.perf_counter() - t) * 1000)}
    except Exception as e:
        services["redis"] = {"ok": False, "error": str(e)[:200]}

    t = time.perf_counter()
    try:
        services["chroma"] = {
            "ok": True,
            "chunks": rag.get_collection().count(),
            "ms": round((time.perf_counter() - t) * 1000),
        }
    except Exception as e:
        services["chroma"] = {"ok": False, "error": str(e)[:200]}

    ok = all(item["ok"] for item in services.values())
    return JSONResponse(status_code=200 if ok else 503, content={"ok": ok, "services": services})


app.include_router(news.router)
app.include_router(users.router)
app.include_router(favorite.router)
app.include_router(history.router)
app.include_router(ai.router)

# 演示页：单文件前端，和后端同源部署，无需处理跨域
WEB_DIR = Path(__file__).resolve().parent / "web"
if WEB_DIR.is_dir():
    app.mount("/demo", StaticFiles(directory=str(WEB_DIR), html=True), name="demo")
