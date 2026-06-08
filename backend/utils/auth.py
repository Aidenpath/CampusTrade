"""
utils/auth.py — JWT 鉴权（三组统一版）

- 库：PyJWT
- 密钥：config.SECRET_KEY（三组对齐）
- get_current_user() 返回 {"id": int, "username": str}
- get_optional_user() 未登录返回 None
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, Header, HTTPException, status
from passlib.context import CryptContext

import config

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── 密码 ────────────────────────────────────────────────────────────────────

def hash_password(plain: str) -> str:
    return pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# ── Token ────────────────────────────────────────────────────────────────────

def create_access_token(user_id: int, username: str = "") -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub":      str(user_id),
        "username": username,
        "iat":      now,
        "exp":      now + timedelta(minutes=config.JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, config.SECRET_KEY, algorithm=config.JWT_ALGORITHM)


def _decode(token: str) -> dict:
    try:
        return jwt.decode(token, config.SECRET_KEY, algorithms=[config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录已过期，请重新登录")
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "无效的登录凭证")


def _extract_token(authorization: str) -> str:
    if not authorization:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "未登录，请先登录")
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "鉴权格式错误")
    return parts[1]


def get_current_user(authorization: str = Header(None)) -> dict:
    """强制登录依赖，返回 {"id": int, "username": str}"""
    token = _extract_token(authorization)
    payload = _decode(token)
    return {"id": int(payload["sub"]), "username": payload.get("username", "")}


def get_optional_user(authorization: str = Header(None)) -> Optional[dict]:
    """可选登录依赖，未登录返回 None"""
    if not authorization:
        return None
    try:
        return get_current_user(authorization)
    except HTTPException:
        return None
