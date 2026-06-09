"""
routers/goods.py —— M1 接口路由

接口清单：
- POST /api/dev/login           自测登录（签发 JWT）
- GET  /api/categories          M1-01 / M1-06 分类树
- GET  /api/meta                发布页元数据（新旧程度 / 校区）
- POST /api/goods               M1-02 发布商品（multipart：字段 + 多图）
- GET  /api/goods/{id}          M1-03 商品详情（热度+1）
- PUT  /api/goods/{id}          M1-04 修改商品（multipart，可换图）
- DELETE /api/goods/{id}        M1-05 下架商品（逻辑删除）
- GET  /api/my/goods            我的发布（辅助前端联调）

把业务异常翻译成 HTTP 状态码。
"""
import json
from typing import List, Optional

from fastapi import (APIRouter, Depends, File, Form, HTTPException, UploadFile,
                     status)

import database
from services import goods_service as svc
from utils import auth, storage

router = APIRouter(prefix="/api", tags=["M1 商品发布与分类管理"])


def _handle_service_error(e: Exception):
    """业务异常 -> HTTP 状态码。"""
    if isinstance(e, svc.NotFoundError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))
    if isinstance(e, svc.ForbiddenError):
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(e))
    if isinstance(e, svc.ConflictError):
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    if isinstance(e, svc.ValidationError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    raise e


# ============ 自测登录 ============
@router.post("/dev/login")
def dev_login(payload: dict):
    """
    本组自测登录：用户名+密码校验，返回 JWT。
    M0/1-5 组完成后可直接替换为正式登录接口（token 互通）。
    """
    username = payload.get("username")
    password = payload.get("password")
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, password FROM users WHERE username=%s",
                        (username,))
            user = cur.fetchone()
    finally:
        conn.close()
    if not user or user["password"] != password:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误")
    token = auth.create_access_token(user["id"], user["username"])
    return {"token": token, "user_id": user["id"], "username": user["username"]}


# ============ 分类树 / 元数据 ============
@router.get("/categories")
def get_categories():
    """M1-01 / M1-06：返回无限级分类树。"""
    return {"categories": svc.get_category_tree()}


@router.get("/meta")
def get_meta():
    """发布页元数据：新旧程度枚举、校区列表。"""
    return svc.get_metadata()

async def _read_and_validate_images(files: List[UploadFile]):
    """读取上传文件并逐张校验，返回 [(data, ext), ...]。"""
    result = []
    for f in files:
        data = await f.read()
        try:
            ext = storage.validate_image(f.filename, f.content_type, data)
        except storage.ImageValidationError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"图片 {f.filename} 校验失败：{e}")
        result.append((data, ext))
    return result


# ============ 发布商品 M1-02 ============
@router.post("/goods")
async def create_goods(
    title: str = Form(...),
    price: float = Form(...),
    condition: str = Form(...),
    campus: str = Form(...),
    category_id: int = Form(...),
    description: str = Form(""),
    images: List[UploadFile] = File(...),
    current=Depends(auth.get_current_user),
):
    """发布商品（multipart/form-data：文本字段 + 1~9 张图片）。"""
    if not images:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "至少上传 1 张图片")
    if len(images) > 9:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "最多上传 9 张图片")
    image_files = await _read_and_validate_images(images)
    try:
        gid = svc.create_goods(
            seller_id=current["id"], title=title, price=price,
            condition=condition, campus=campus, category_id=category_id,
            description=description, image_files=image_files,
        )
        return {"goods_id": gid}
    except Exception as e:
        _handle_service_error(e)


# ============ 商品详情 M1-03 ============
@router.get("/goods/{goods_id}")
def goods_detail(goods_id: int, current=Depends(auth.get_optional_user)):
    """查看商品详情（未登录也可看），每次访问热度 +1。"""
    try:
        return svc.get_goods_detail(goods_id, increase_heat=True)
    except Exception as e:
        _handle_service_error(e)


# ============ 修改商品 M1-04 ============
@router.put("/goods/{goods_id}")
async def update_goods(
    goods_id: int,
    title: Optional[str] = Form(None),
    price: Optional[float] = Form(None),
    condition: Optional[str] = Form(None),
    campus: Optional[str] = Form(None),
    category_id: Optional[int] = Form(None),
    description: Optional[str] = Form(None),
    images: Optional[List[UploadFile]] = File(None),
    current=Depends(auth.get_current_user),
):
    """
    修改商品（仅本人 + 仅在售）。
    只传需要改的字段；传了 images 则整体替换图片。
    """
    fields = {}
    for k, v in [("title", title), ("price", price), ("condition", condition),
                 ("campus", campus), ("category_id", category_id),
                 ("description", description)]:
        if v is not None:
            fields[k] = v

    image_files = None
    # 仅当确实上传了非空文件时才替换图片
    if images and any(getattr(f, "filename", None) for f in images):
        image_files = await _read_and_validate_images(images)

    try:
        svc.update_goods(goods_id, current["id"], fields, image_files)
        return {"goods_id": goods_id, "msg": "修改成功"}
    except Exception as e:
        _handle_service_error(e)


# ============ 下架商品 M1-05 ============
@router.delete("/goods/{goods_id}")
def offline_goods(goods_id: int, current=Depends(auth.get_current_user)):
    """下架商品（逻辑删除，status=2）。"""
    try:
        svc.offline_goods(goods_id, current["id"])
        return {"goods_id": goods_id, "msg": "已下架"}
    except Exception as e:
        _handle_service_error(e)


# ============ 我的发布（辅助联调）============
@router.get("/my/goods")
def my_goods(current=Depends(auth.get_current_user)):
    """返回当前用户发布的商品（不含已下架），供前端列表展示。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT g.id, g.title, g.price, g.status, g.heat, "
                "(SELECT url FROM goods_images WHERE goods_id=g.id "
                " ORDER BY sort_order, id LIMIT 1) AS cover "
                "FROM goods g WHERE g.seller_id=%s AND g.status<>2 "
                "ORDER BY g.created_at DESC",
                (current["id"],),
            )
            rows = cur.fetchall()
        for r in rows:
            r["price"] = float(r["price"])
        return {"goods": rows}
    finally:
        conn.close()

