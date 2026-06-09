"""
services/goods_service.py —— M1 全部业务逻辑

包含：分类树、发布、详情(热度+1)、修改、下架，以及给 1-4 组用的状态机口子。
所有 SQL 参数化（防注入）；写操作放在事务里，异常回滚。

自定义业务异常（路由层翻译成 HTTP 状态码）：
- NotFoundError   404
- ForbiddenError  403
- ConflictError   409
- ValidationError 400
"""
import database
import config
from utils import categories as cat_utils
from utils import storage


# ============ 业务异常 ============
class NotFoundError(Exception):
    pass


class ForbiddenError(Exception):
    pass


class ConflictError(Exception):
    pass


class ValidationError(Exception):
    pass


# ============ 元数据 / 分类树 ============
def get_metadata():
    """返回前端发布页需要的枚举：新旧程度、校区列表。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM campuses ORDER BY id")
            campuses = [r["name"] for r in cur.fetchall()]
        return {"conditions": config.CONDITIONS, "campuses": campuses}
    finally:
        conn.close()


def get_category_tree():
    """M1-01 / M1-06：返回无限级嵌套分类树。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, parent_id, sort_order FROM categories")
            rows = cur.fetchall()
        return cat_utils.build_category_tree(rows)
    finally:
        conn.close()


def _all_category_rows(cur):
    cur.execute("SELECT id, name, parent_id, sort_order FROM categories")
    return cur.fetchall()


# ============ 发布商品 M1-02 ============
def create_goods(seller_id, title, price, condition, campus, category_id,
                 description, image_files):
    """
    发布商品。image_files 为已通过校验的 [(data, ext), ...]，1~9 张。
    返回新商品 id。
    """
    # —— 字段校验 ——
    title = (title or "").strip()
    if not title:
        raise ValidationError("标题不能为空")
    if len(title) > 100:
        raise ValidationError("标题不能超过 100 字")
    try:
        price = float(price)
    except (TypeError, ValueError):
        raise ValidationError("价格格式不正确")
    if price < 0:
        raise ValidationError("价格不能为负")
    if condition not in config.CONDITIONS:
        raise ValidationError("新旧程度取值非法")
    if not campus:
        raise ValidationError("校区不能为空")
    if not image_files:
        raise ValidationError("至少上传 1 张图片")
    if len(image_files) > config.MAX_IMAGE_COUNT:
        raise ValidationError(f"最多上传 {config.MAX_IMAGE_COUNT} 张图片")

    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            # 校验分类存在且为叶子节点
            rows = _all_category_rows(cur)
            ids = {r["id"] for r in rows}
            if category_id not in ids:
                raise ValidationError("所选分类不存在")
            if not cat_utils.is_leaf_category(rows, category_id):
                raise ValidationError("只能选择最末级（叶子）分类")

            # 校验校区合法
            cur.execute("SELECT COUNT(*) AS c FROM campuses WHERE name=%s", (campus,))
            if cur.fetchone()["c"] == 0:
                raise ValidationError("所选校区不存在")

            # 插入商品
            cur.execute(
                "INSERT INTO goods (title, price, `condition`, campus, category_id, "
                "seller_id, description, heat, status) VALUES (%s,%s,%s,%s,%s,%s,%s,0,0)",
                (title, price, condition, campus, category_id, seller_id, description or ""),
            )
            goods_id = cur.lastrowid

            # 保存图片并入库
            for order, (data, ext) in enumerate(image_files):
                url = storage.save_image(data, ext)
                cur.execute(
                    "INSERT INTO goods_images (goods_id, url, sort_order) VALUES (%s,%s,%s)",
                    (goods_id, url, order),
                )
        conn.commit()
        return goods_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def _load_goods_images(cur, goods_id):
    cur.execute(
        "SELECT url FROM goods_images WHERE goods_id=%s ORDER BY sort_order, id",
        (goods_id,),
    )
    return [r["url"] for r in cur.fetchall()]


# ============ 查看商品详情 M1-03（热度+1）============
def get_goods_detail(goods_id, increase_heat=True):
    """
    返回商品详情（含图片数组、卖家、分类路径、热度）。
    每次访问热度 +1（SRS 规则，无论是否登录）。
    下架(status=2)商品不可访问。
    """
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM goods WHERE id=%s", (goods_id,))
            g = cur.fetchone()
            if not g or g["status"] == config.STATUS_OFFLINE:
                raise NotFoundError("商品不存在或已下架")

            if increase_heat:
                cur.execute("UPDATE goods SET heat = heat + 1 WHERE id=%s", (goods_id,))
                g["heat"] += 1

            # 卖家信息
            cur.execute("SELECT username FROM users WHERE id=%s", (g["seller_id"],))
            seller = cur.fetchone()
            seller_name = seller["username"] if seller else "未知用户"

            images = _load_goods_images(cur, goods_id)
            rows = _all_category_rows(cur)
            cat_path = cat_utils.get_category_path(rows, g["category_id"])
        conn.commit()

        return {
            "id": g["id"],
            "title": g["title"],
            "price": float(g["price"]),
            "condition": g["condition"],
            "campus": g["campus"],
            "category_id": g["category_id"],
            "category_path": cat_path,
            "description": g["description"],
            "seller_id": g["seller_id"],
            "seller_name": seller_name,
            "heat": g["heat"],
            "status": g["status"],
            "status_text": config.GOODS_STATUS.get(g["status"], "未知"),
            "images": images,
            "created_at": str(g["created_at"]),
            "updated_at": str(g["updated_at"]),
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============ 修改商品 M1-04（仅本人 + 仅在售）============
def update_goods(goods_id, user_id, fields, image_files=None):
    """
    修改商品。fields 为待更新字段 dict（title/price/condition/campus/category_id/description）。
    image_files 不为 None 时替换全部图片（删除旧图）。
    仅商品所有者、且状态为「在售」可改。
    """
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM goods WHERE id=%s", (goods_id,))
            g = cur.fetchone()
            if not g or g["status"] == config.STATUS_OFFLINE:
                raise NotFoundError("商品不存在或已下架")
            if g["seller_id"] != user_id:
                raise ForbiddenError("只能修改自己发布的商品")
            if g["status"] != config.STATUS_ON_SALE:
                raise ConflictError("只有在售商品可以修改")

            # 组装可更新字段
            allowed = {"title", "price", "condition", "campus", "category_id", "description"}
            sets, vals = [], []
            for k, v in (fields or {}).items():
                if k not in allowed:
                    continue
                if k == "title":
                    v = (v or "").strip()
                    if not v:
                        raise ValidationError("标题不能为空")
                if k == "price":
                    v = float(v)
                    if v < 0:
                        raise ValidationError("价格不能为负")
                if k == "condition" and v not in config.CONDITIONS:
                    raise ValidationError("新旧程度取值非法")
                if k == "category_id":
                    rows = _all_category_rows(cur)
                    if v not in {r["id"] for r in rows}:
                        raise ValidationError("所选分类不存在")
                    if not cat_utils.is_leaf_category(rows, v):
                        raise ValidationError("只能选择最末级（叶子）分类")
                col = "`condition`" if k == "condition" else k
                sets.append(f"{col}=%s")
                vals.append(v)

            if sets:
                vals.append(goods_id)
                cur.execute(f"UPDATE goods SET {', '.join(sets)} WHERE id=%s", vals)

            # 替换图片
            if image_files is not None:
                if not image_files:
                    raise ValidationError("至少保留 1 张图片")
                if len(image_files) > config.MAX_IMAGE_COUNT:
                    raise ValidationError(f"最多上传 {config.MAX_IMAGE_COUNT} 张图片")
                old = _load_goods_images(cur, goods_id)
                cur.execute("DELETE FROM goods_images WHERE goods_id=%s", (goods_id,))
                for order, (data, ext) in enumerate(image_files):
                    url = storage.save_image(data, ext)
                    cur.execute(
                        "INSERT INTO goods_images (goods_id, url, sort_order) VALUES (%s,%s,%s)",
                        (goods_id, url, order),
                    )
                conn.commit()
                for u in old:
                    storage.delete_image(u)   # 提交成功后再删旧文件
            else:
                conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============ 下架商品 M1-05（逻辑删除）============
def offline_goods(goods_id, user_id):
    """逻辑删除：status 改为 2（下架）。仅本人，且当前未下架。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM goods WHERE id=%s", (goods_id,))
            g = cur.fetchone()
            if not g:
                raise NotFoundError("商品不存在")
            if g["seller_id"] != user_id:
                raise ForbiddenError("只能下架自己发布的商品")
            if g["status"] == config.STATUS_OFFLINE:
                raise ConflictError("商品已是下架状态")
            cur.execute(
                "UPDATE goods SET status=%s WHERE id=%s",
                (config.STATUS_OFFLINE, goods_id),
            )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============ 状态机口子（给 1-4 订单组）============
def set_goods_status(goods_id, target_status, conn=None):
    """
    供 1-4 组在订单事务里改商品状态（在售0/已售1/下架2/锁定3）。
    若传入 conn 则复用其事务（不自动提交）；否则自建连接并提交。
    """
    if target_status not in config.GOODS_STATUS:
        raise ValidationError("非法的商品状态值")
    own = conn is None
    if own:
        conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM goods WHERE id=%s", (goods_id,))
            if not cur.fetchone():
                raise NotFoundError("商品不存在")
            cur.execute("UPDATE goods SET status=%s WHERE id=%s", (target_status, goods_id))
        if own:
            conn.commit()
        return True
    except Exception:
        if own:
            conn.rollback()
        raise
    finally:
        if own:
            conn.close()

