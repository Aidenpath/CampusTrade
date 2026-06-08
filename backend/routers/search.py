"""
routers/search.py — 搜索与筛选（1-4 组）
已从 SQLite 改为 MySQL（PyMySQL），get_db → get_conn，? → %s。
商品封面图通过 goods_images 子查询获取（适配 1-1 组图片表结构）。
"""
from fastapi import APIRouter, Query
from typing import Optional, List
from pydantic import BaseModel
from datetime import datetime

from database import get_conn

router = APIRouter(prefix="/api/goods", tags=["搜索与筛选"])


class GoodsSearchItem(BaseModel):
    id: int
    title: str
    price: float
    condition: str
    campus: str
    cover_url: Optional[str] = ""
    heat: int
    created_at: datetime
    seller_id: int
    seller_name: Optional[str] = None

    class Config:
        from_attributes = True


class SearchResponseData(BaseModel):
    list: List[GoodsSearchItem]
    total: int
    page: int
    limit: int
    totalPages: int


class SearchResponse(BaseModel):
    success: bool
    data: Optional[SearchResponseData] = None
    message: Optional[str] = None


class FilterOptionsResponse(BaseModel):
    campuses: List[str]
    conditions: List[str]


@router.get("/search", response_model=SearchResponse)
def search_products(
    keyword:  Optional[str]   = Query(None,       description="关键词"),
    campus:   Optional[str]   = Query(None,       description="校区"),
    minPrice: Optional[float] = Query(None,       description="最低价格"),
    maxPrice: Optional[float] = Query(None,       description="最高价格"),
    condition: Optional[str]  = Query(None,       description="新旧程度，多个用英文逗号分隔"),
    sortBy:   str             = Query("created_at", description="排序字段：price/heat/created_at"),
    order:    str             = Query("desc",      description="asc/desc"),
    page:     int             = Query(1, ge=1),
    limit:    int             = Query(20, ge=1, le=50),
):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 用子查询取第一张封面图（适配 goods_images 表）
            sql = """
                SELECT
                    g.id, g.title, g.price, g.`condition`, g.campus,
                    g.heat, g.created_at, g.seller_id,
                    u.username AS seller_name,
                    (SELECT url FROM goods_images
                     WHERE goods_id = g.id
                     ORDER BY sort_order, id LIMIT 1) AS cover_url
                FROM goods g
                LEFT JOIN users u ON u.id = g.seller_id
                WHERE g.status = 0
            """
            params = []

            if campus:
                sql += " AND g.campus = %s"
                params.append(campus)
            if minPrice is not None:
                sql += " AND g.price >= %s"
                params.append(minPrice)
            if maxPrice is not None:
                sql += " AND g.price <= %s"
                params.append(maxPrice)
            if condition and condition.strip():
                cond_list = [c.strip() for c in condition.split(",") if c.strip()]
                if cond_list:
                    placeholders = ",".join(["%s"] * len(cond_list))
                    sql += f" AND g.`condition` IN ({placeholders})"
                    params.extend(cond_list)

            # 关键词：拆字符 OR 预筛
            chars = []
            if keyword and keyword.strip():
                kw = keyword.strip()
                seen = set()
                for ch in kw:
                    if ch not in seen:
                        seen.add(ch)
                        chars.append(ch)
                if chars:
                    or_conds = []
                    for ch in chars:
                        or_conds.append("g.title LIKE %s")
                        params.append(f"%{ch}%")
                    sql += " AND (" + " OR ".join(or_conds) + ")"

            cur.execute(sql, params)
            rows = cur.fetchall()
    finally:
        conn.close()

    # 内存中按匹配率过滤
    THRESHOLD = 0.35
    filtered = []
    for row in rows:
        if not chars:
            ratio = 1.0
        else:
            title_chars = set(row["title"])
            matched = sum(1 for ch in chars if ch in title_chars)
            ratio = matched / len(chars)
        if ratio >= THRESHOLD:
            filtered.append(row)

    # 排序
    sort_map = {
        "price":      lambda x: x["price"],
        "heat":       lambda x: x["heat"],
        "created_at": lambda x: x["created_at"] or "",
    }
    if sortBy not in sort_map:
        sortBy = "created_at"
    filtered.sort(key=sort_map[sortBy], reverse=(order == "desc"))

    # 分页
    total      = len(filtered)
    total_pages = max(1, (total + limit - 1) // limit)
    start      = (page - 1) * limit
    page_items = filtered[start: start + limit]

    items = []
    for row in page_items:
        created_at = row["created_at"]
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(created_at)
        items.append(GoodsSearchItem(
            id=row["id"],
            title=row["title"],
            price=float(row["price"]),
            condition=row["condition"],
            campus=row["campus"],
            cover_url=row["cover_url"] or "",
            heat=row["heat"],
            created_at=created_at,
            seller_id=row["seller_id"],
            seller_name=row["seller_name"],
        ))

    return SearchResponse(
        success=True,
        data=SearchResponseData(
            list=items,
            total=total,
            page=page,
            limit=limit,
            totalPages=total_pages,
        ),
    )


@router.get("/filter-options", response_model=FilterOptionsResponse)
def get_filter_options():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT campus FROM goods "
                "WHERE status = 0 AND campus IS NOT NULL AND campus != ''"
            )
            campuses = [r["campus"] for r in cur.fetchall()]
    finally:
        conn.close()
    return FilterOptionsResponse(
        campuses=campuses,
        conditions=["全新", "几乎全新", "有使用痕迹", "老旧"],
    )
