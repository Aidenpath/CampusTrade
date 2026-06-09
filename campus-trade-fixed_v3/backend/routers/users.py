"""
routers/users.py — M0 通用功能：注册、登录、退出、获取当前用户信息
由 1-5组 负责维护

【对接修改说明】
- 数据库从 SQLite 改为 MySQL（PyMySQL），占位符 ? → %s
- get_current_user 返回 dict {"id":..,"username":..}，与 1-1 组一致
- users 表头像字段使用 avatar（与 1-1 组对齐）
"""
import os
import shutil
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Header
from pydantic import BaseModel, validator

from database import get_conn
import config
from utils.auth import hash_password, verify_password, create_access_token, get_current_user

router = APIRouter(prefix="/api/users", tags=["M0-用户"])

ALLOWED_CAMPUSES = ["本部", "北区", "南校区", "东校区"]


# ─── 请求/响应模型 ────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    username: str
    password: str
    phone: str
    campus: str

    @validator("username")
    def username_not_empty(cls, v):
        if not v.strip():
            raise ValueError("用户名不能为空")
        if len(v) > 20:
            raise ValueError("用户名不超过20个字符")
        return v.strip()

    @validator("password")
    def password_length(cls, v):
        if len(v) < 6:
            raise ValueError("密码至少6位")
        return v

    @validator("phone")
    def phone_format(cls, v):
        if not v.isdigit() or len(v) != 11:
            raise ValueError("手机号须为11位数字")
        return v


class LoginRequest(BaseModel):
    username: str
    password: str


class UpdateProfileRequest(BaseModel):
    phone: Optional[str] = None
    campus: Optional[str] = None


# ─── M0-01 用户注册 ────────────────────────────────────────────────────────────

@router.post("/register", summary="M0-01 用户注册")
def register(req: RegisterRequest):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (req.username,))
            if cur.fetchone():
                raise HTTPException(status_code=400, detail="用户名已存在，请换一个")

            hashed = hash_password(req.password)
            cur.execute(
                "INSERT INTO users(username, password, phone, campus) VALUES(%s, %s, %s, %s)",
                (req.username, hashed, req.phone, req.campus),
            )
            conn.commit()
            new_id = cur.lastrowid

        token = create_access_token(new_id, req.username)
        return {
            "message": "注册成功",
            "token": token,
            "user_id": new_id,
            "username": req.username,
        }
    finally:
        conn.close()


# ─── M0-02 用户登录 ────────────────────────────────────────────────────────────

@router.post("/login", summary="M0-02 用户登录")
def login(req: LoginRequest):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE username = %s", (req.username,))
            user = cur.fetchone()
    finally:
        conn.close()

    if not user or not verify_password(req.password, user["password"]):
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    token = create_access_token(user["id"], user["username"])
    return {
        "token": token,
        "user_id": user["id"],
        "username": user["username"],
        # 1-1 组 users 表头像字段叫 avatar，做兼容
        "avatar_url": user.get("avatar") or user.get("avatar_url") or "/static/default_avatar.png",
        "campus": user.get("campus"),
    }


# ─── M0-04 退出登录 ────────────────────────────────────────────────────────────

@router.post("/logout", summary="M0-04 退出登录")
def logout():
    return {"message": "已退出登录"}


# ─── 获取当前用户信息 ─────────────────────────────────────────────────────────

@router.get("/me", summary="获取当前登录用户信息")
def get_me(current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, phone, campus, avatar, created_at FROM users WHERE id = %s",
                (current["id"],),
            )
            user = cur.fetchone()
    finally:
        conn.close()

    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    # 统一对外用 avatar_url 字段名
    user["avatar_url"] = user.pop("avatar", None) or "/static/default_avatar.png"
    return user


# ─── M5-06 修改个人资料 ────────────────────────────────────────────────────────

@router.put("/me", summary="M5-06 修改个人资料（手机号/校区）")
def update_profile(req: UpdateProfileRequest, current=Depends(get_current_user)):
    fields, values = [], []
    if req.phone is not None:
        if not req.phone.isdigit() or len(req.phone) != 11:
            raise HTTPException(400, detail="手机号须为11位数字")
        fields.append("phone = %s")
        values.append(req.phone)
    if req.campus is not None:
        fields.append("campus = %s")
        values.append(req.campus)

    if not fields:
        raise HTTPException(400, detail="没有要修改的内容")

    values.append(current["id"])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = %s", values)
        conn.commit()
    finally:
        conn.close()
    return {"message": "修改成功"}


# ─── M5-06 上传头像 ────────────────────────────────────────────────────────────

@router.post("/me/avatar", summary="M5-06 上传头像")
async def upload_avatar(
    file: UploadFile = File(...),
    current=Depends(get_current_user),
):
    if file.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(400, detail="头像仅支持 jpg/png 格式")

    ext = "jpg" if file.content_type == "image/jpeg" else "png"
    filename = f"avatar_{current['id']}.{ext}"
    save_path = os.path.join(config.UPLOAD_DIR, filename)

    with open(save_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    avatar_url = f"/uploads/{filename}"
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 1-1 组字段名是 avatar，写两个都试一下（取决于实际建表）
            cur.execute("UPDATE users SET avatar = %s WHERE id = %s", (avatar_url, current["id"]))
        conn.commit()
    finally:
        conn.close()
    return {"message": "头像上传成功", "avatar_url": avatar_url}
