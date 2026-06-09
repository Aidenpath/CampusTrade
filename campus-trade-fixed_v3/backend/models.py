"""
models.py —— Pydantic 数据模型（请求/响应格式，用于接口文档与校验）
"""
from typing import List, Optional

from pydantic import BaseModel


# ---- 通用 ----
class ApiResponse(BaseModel):
    code: int = 0
    msg: str = "success"
    data: Optional[dict] = None


# ---- 登录（自测）----
class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    user_id: int
    username: str


# ---- 分类树 ----
class CategoryNode(BaseModel):
    id: int
    name: str
    is_leaf: bool
    children: List["CategoryNode"] = []


# ---- 商品 ----
class GoodsDetail(BaseModel):
    id: int
    title: str
    price: float
    condition: str
    campus: str
    category_id: int
    category_path: List[str]
    description: Optional[str] = ""
    seller_id: int
    seller_name: str
    heat: int
    status: int
    status_text: str
    images: List[str]
    created_at: str
    updated_at: str


class CreateGoodsResponse(BaseModel):
    goods_id: int


class MetaResponse(BaseModel):
    conditions: List[str]
    campuses: List[str]
