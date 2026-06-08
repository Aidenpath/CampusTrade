"""
main.py — 校园二手交易平台 · 合并主入口

包含模块：
  M0  用户注册/登录/退出（1-5 组）
  M1  商品发布/分类/详情/修改/下架（1-1 组）
  M2  搜索与筛选（1-4 组）
  M5  个人中心（1-5 组）

启动命令（在 backend/ 目录下）：
    pip install -r ../requirements.txt
    uvicorn main:app --reload --port 8000
然后浏览器打开 http://127.0.0.1:8000/
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

import config
import database
from routers import goods, search, users, profile, orders

app = FastAPI(
    title="校园二手交易平台",
    description="1-1 / 1-4 / 1-5 组合并版",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册所有路由
app.include_router(search.router)  # 必须在 goods 前，否则 /api/goods/search 会被 /api/goods/{id} 拦截
app.include_router(goods.router)
app.include_router(users.router)
app.include_router(profile.router)
app.include_router(orders.router)


@app.on_event("startup")
def on_startup():
    database.init_db()
    print(">>> 数据库已就绪：", config.DB_NAME)
    print(">>> 打开 http://127.0.0.1:8000/  开始体验")
    print(">>> 接口文档 http://127.0.0.1:8000/docs")


# 静态挂载
app.mount("/uploads", StaticFiles(directory=config.UPLOAD_DIR), name="uploads")

_static_dir = os.path.join(config.FRONTEND_DIR, "static")
if os.path.isdir(_static_dir):
    app.mount("/static", StaticFiles(directory=_static_dir), name="static")

_pages_dir = os.path.join(config.FRONTEND_DIR, "pages")
if os.path.isdir(_pages_dir):
    app.mount("/pages", StaticFiles(directory=_pages_dir, html=True), name="pages")


@app.get("/")
def index():
    return RedirectResponse(url="/pages/login.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
