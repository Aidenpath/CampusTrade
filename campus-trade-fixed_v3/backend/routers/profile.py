"""
routers/profile.py — M5 个人中心全部功能（对接1-4组订单状态机）

M5-01 我的发布
M5-02 我的买到（对接 orders 表，status=4 已完成）
M5-03/04 收藏夹
M5-05 历史足迹
M5-07 评价管理（对接1-4组 reviews 表，字段 comment）
"""
from fastapi import APIRouter, Depends, HTTPException
from database import get_conn
from utils.auth import get_current_user

router = APIRouter(prefix="/api/profile", tags=["M5-个人中心"])


# ─── M5-01 我的发布 ────────────────────────────────────────────────────────────
@router.get("/my-goods")
def my_goods(current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT g.id, g.title, g.price, g.`condition`, g.campus,
                       g.status, g.heat, g.created_at,
                       (SELECT url FROM goods_images
                        WHERE goods_id=g.id ORDER BY sort_order,id LIMIT 1) AS cover_url
                FROM goods g
                WHERE g.seller_id=%s AND g.status != 2
                ORDER BY g.created_at DESC
            """, (current["id"],))
            rows = cur.fetchall()
    finally:
        conn.close()
    for r in rows:
        r["price"] = float(r["price"])
    return rows


# ─── M5-02 我的买到（status=4 已完成；也显示进行中订单）────────────────────────
@router.get("/my-orders")
def my_orders(current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    o.id          AS order_id,
                    o.status      AS order_status,
                    o.created_at  AS order_time,
                    g.id          AS goods_id,
                    g.title,
                    g.price,
                    g.campus,
                    (SELECT url FROM goods_images WHERE goods_id=g.id
                     ORDER BY sort_order,id LIMIT 1) AS cover_url,
                    u.username    AS seller_name,
                    u.avatar      AS seller_avatar,
                    CASE WHEN r.id IS NOT NULL THEN 1 ELSE 0 END AS reviewed
                FROM orders o
                JOIN goods  g ON g.id=o.goods_id
                JOIN users  u ON u.id=o.seller_id
                LEFT JOIN reviews r ON r.order_id=o.id
                WHERE o.buyer_id=%s AND o.status NOT IN (5)
                ORDER BY o.created_at DESC
            """, (current["id"],))
            rows = cur.fetchall()
    finally:
        conn.close()
    for r in rows:
        r["price"] = float(r["price"])
    return rows


# ─── M5-03 收藏夹 ─────────────────────────────────────────────────────────────
@router.get("/favorites")
def get_favorites(current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT g.id, g.title, g.price, g.`condition`, g.campus,
                       g.status, g.heat, f.created_at AS fav_time,
                       (SELECT url FROM goods_images WHERE goods_id=g.id
                        ORDER BY sort_order,id LIMIT 1) AS cover_url
                FROM goods g
                JOIN favorites f ON f.goods_id=g.id
                WHERE f.user_id=%s ORDER BY f.created_at DESC
            """, (current["id"],))
            rows = cur.fetchall()
    finally:
        conn.close()
    for r in rows:
        r["price"] = float(r["price"])
    return rows


# ─── M5-04 收藏/取消收藏（切换）────────────────────────────────────────────────
@router.post("/favorites/{goods_id}")
def toggle_favorite(goods_id: int, current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM favorites WHERE user_id=%s AND goods_id=%s",
                        (current["id"], goods_id))
            if cur.fetchone():
                cur.execute("DELETE FROM favorites WHERE user_id=%s AND goods_id=%s",
                            (current["id"], goods_id))
                conn.commit()
                return {"action": "canceled", "message": "已取消收藏"}
            else:
                cur.execute("INSERT INTO favorites(user_id,goods_id) VALUES(%s,%s)",
                            (current["id"], goods_id))
                conn.commit()
                return {"action": "added", "message": "收藏成功"}
    finally:
        conn.close()


@router.get("/favorites/{goods_id}/status")
def favorite_status(goods_id: int, current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM favorites WHERE user_id=%s AND goods_id=%s",
                        (current["id"], goods_id))
            return {"favorited": cur.fetchone() is not None}
    finally:
        conn.close()


# ─── M5-05 历史足迹 ────────────────────────────────────────────────────────────
@router.post("/history/{goods_id}")
def record_history(goods_id: int, current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO browse_history(user_id,goods_id,browse_time)
                VALUES(%s,%s,NOW())
                ON DUPLICATE KEY UPDATE browse_time=NOW()
            """, (current["id"], goods_id))
        conn.commit()
    finally:
        conn.close()
    return {"message": "足迹已记录"}


@router.get("/history")
def get_history(current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT g.id, g.title, g.price, g.`condition`, g.campus,
                       g.status, h.browse_time,
                       (SELECT url FROM goods_images WHERE goods_id=g.id
                        ORDER BY sort_order,id LIMIT 1) AS cover_url
                FROM goods g
                JOIN browse_history h ON h.goods_id=g.id
                WHERE h.user_id=%s ORDER BY h.browse_time DESC LIMIT 100
            """, (current["id"],))
            rows = cur.fetchall()
    finally:
        conn.close()
    for r in rows:
        r["price"] = float(r["price"])
    return rows


@router.delete("/history/{goods_id}")
def delete_history(goods_id: int, current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM browse_history WHERE user_id=%s AND goods_id=%s",
                        (current["id"], goods_id))
        conn.commit()
    finally:
        conn.close()
    return {"message": "足迹已删除"}


# ─── M5-07 评价管理（对接1-4组 reviews 表，通过 orders 关联买卖家）──────────────
@router.get("/reviews/received")
def reviews_received(current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT r.id, r.rating, r.comment AS content, r.created_at,
                       buyer.username AS reviewer_name,
                       buyer.avatar   AS reviewer_avatar,
                       g.title        AS goods_title
                FROM reviews r
                JOIN orders o   ON o.id=r.order_id
                JOIN users buyer ON buyer.id=o.buyer_id
                JOIN goods g    ON g.id=o.goods_id
                WHERE o.seller_id=%s ORDER BY r.created_at DESC
            """, (current["id"],))
            return cur.fetchall()
    finally:
        conn.close()


@router.get("/reviews/given")
def reviews_given(current=Depends(get_current_user)):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT r.id, r.rating, r.comment AS content, r.created_at,
                       seller.username AS seller_name,
                       seller.avatar   AS seller_avatar,
                       g.title         AS goods_title
                FROM reviews r
                JOIN orders o     ON o.id=r.order_id
                JOIN users seller ON seller.id=o.seller_id
                JOIN goods g      ON g.id=o.goods_id
                WHERE o.buyer_id=%s ORDER BY r.created_at DESC
            """, (current["id"],))
            return cur.fetchall()
    finally:
        conn.close()
