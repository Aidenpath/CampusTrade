"""
services/order_service.py —— 订单核心业务逻辑

┌─────────────────────────────────────────────────────────────────────┐
│                        订单状态机（完整版）                             │
│                                                                     │
│                         买家拍下商品                                   │
│                              │                                      │
│                              ▼                                      │
│                       ┌──────────────┐                              │
│                       │  0 已拍下     │                               │
│                       └──────┬───────┘                              │
│                              │                                      │
│              ┌───────────────┼───────────────┐                      │
│              │               │               │                      │
│              ▼               ▼               ▼                      │
│      在线支付          线下支付          取消/超时                       │
│              │               │               │                      │
│              ▼               ▼               ▼                      │
│       ┌──────────┐    ┌──────────┐    ┌──────────┐                  │
│       │ 1 已支付  │    │ 6 线下支付 │    │ 5 已取消  │                   │
│       └────┬─────┘    └────┬─────┘    └──────────┘                  │
│            │               │                  终态                   │
│            │               │                                        │
│            └───────┬───────┘                                        │
│                    │ 卖家锁定                                         │
│                    ▼                                                │
│             ┌──────────────┐                                        │
│             │  2 已锁定     │                                        │
│             └──────┬───────┘                                        │
│                    │ 买家线下确认                                      │
│                    ▼                                                │
│             ┌──────────────┐                                        │
│             │  3 线下确认    │                                        │
│             └──────┬───────┘                                        │
│                    │ 买家确认收货                                     │
│                    ▼                                                │
│             ┌──────────────┐                                        │
│             │  4 已完成     │  ← 终态                                 │
│             └──────────────┘                                        │
│                                                                     │
│ 注：状态1和状态6都流向状态2，但状态1有退款路径，状态6无退款路径                 │
└─────────────────────────────────────────────────────────────────────┘
"""
import config
import database
from datetime import datetime, timedelta


# ============ 业务异常 ============

class NotFoundError(Exception):
    pass


class ForbiddenError(Exception):
    pass


class ConflictError(Exception):
    pass


class ValidationError(Exception):
    pass


# ============ 商品查询 ============


def _enrich_timeout(order):
    """根据订单状态计算超时截止时间和自动操作说明。"""
    status = order["order_status"]
    created = order["order_time"]
    if isinstance(created, str):
        from datetime import datetime as dt
        created = dt.fromisoformat(created)
    if status == config.ORDER_PENDING:
        order["timeout_at"] = (created + timedelta(minutes=config.PAY_TIMEOUT_MINUTES)).isoformat()
        order["timeout_action"] = "超时自动取消"
    elif status == config.ORDER_PAID:
        order["timeout_at"] = (created + timedelta(minutes=config.LOCK_TIMEOUT_MINUTES)).isoformat()
        order["timeout_action"] = "超时自动取消"
    elif status == config.ORDER_OFFLINE:  # 新增：线下支付超时
        order["timeout_at"] = (created + timedelta(minutes=config.OFFLINE_TIMEOUT_MINUTES)).isoformat()
        order["timeout_action"] = "超时自动取消"
    else:
        order["timeout_at"] = None
        order["timeout_action"] = None
    return order

def _query_goods(goods_id, cur):
    cur.execute("SELECT * FROM goods WHERE id=%s", (goods_id,))
    return cur.fetchone()


def set_goods_status(goods_id, target_status, conn=None):
    """修改商品 status（与 shopping/services/goods_service.py 兼容）。"""
    if target_status not in config.GOODS_STATUS_MAP:
        raise ValidationError("非法的商品状态值")
    own = conn is None
    if own:
        conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            g = _query_goods(goods_id, cur)
            if not g:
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


# ============ 校验辅助 ============

def _get_order_or_404(order_id, cur, lock=False):
    sql = "SELECT * FROM orders WHERE id=%s" + (" FOR UPDATE" if lock else "")
    cur.execute(sql, (order_id,))
    order = cur.fetchone()
    if not order:
        raise NotFoundError("订单不存在")
    return order


def _check_role(role, order, user_id, action_name):
    """检查操作权限。"""
    if role == "buyer" and order["buyer_id"] != user_id:
        raise ForbiddenError(f"仅买家可{action_name}")
    if role == "seller" and order["seller_id"] != user_id:
        raise ForbiddenError(f"仅卖家可{action_name}")
    if role == "both" and order["buyer_id"] != user_id and order["seller_id"] != user_id:
        raise ForbiddenError(f"无权{action_name}")
    # system 角色不需要校验 user_id


def _validate_transition(order, target_status):
    """校验状态转换是否合法。"""
    current = order["status"]
    transitions = config.ORDER_TRANSITIONS.get(current, [])
    allowed_targets = [t[0] for t in transitions]
    if target_status not in allowed_targets:
        raise ConflictError(
            f"订单状态 {config.ORDER_STATUS.get(current, current)} "
            f"不可转换为 {config.ORDER_STATUS.get(target_status, target_status)}"
        )


def _get_transition_info(order, target_status, role_filter=None):
    """获取状态转换的元信息 (角色, 操作名)。可用 role_filter 过滤指定角色。"""
    current = order["status"]
    for t in config.ORDER_TRANSITIONS.get(current, []):
        if t[0] == target_status:
            if role_filter and t[1] != role_filter:
                continue
            return t[1], t[2]
    return None, "未知操作"


def _get_transition_by_user(order, target_status, user_id):
    """根据用户角色查找匹配的状态转换条目。

    当同一个目标状态有 buyer/seller 两条记录时（如 0→5 买家取消/卖家取消，6→5 买家取消/卖家取消），
    根据 user_id 匹配 buyer 或 seller 角色返回正确的条目。
    """
    current = order["status"]
    for t in config.ORDER_TRANSITIONS.get(current, []):
        if t[0] != target_status:
            continue
        role = t[1]
        if role == "system":
            continue
        if role == "both":
            # 双方都可以操作，检查用户是否为买家或卖家
            if order["buyer_id"] == user_id or order["seller_id"] == user_id:
                return t[1], t[2]
        if role == "buyer" and order["buyer_id"] == user_id:
            return t[1], t[2]
        if role == "seller" and order["seller_id"] == user_id:
            return t[1], t[2]
    return _get_transition_info(order, target_status)


# ============ 商品状态联动 ============

def _get_goods_status_for_order(target_status):
    """订单状态 → 商品状态映射。
    下单拍下/支付/锁定途中 → 商品锁定(3)
    线下支付 → 商品锁定(3)  # 新增
    完成 → 商品已售(1)
    取消 → 商品恢复在售(0)
    """
    mapping = {
        config.ORDER_PENDING:   config.STATUS_GOODS_LOCKED,     # 拍下→商品锁定
        config.ORDER_OFFLINE:   config.STATUS_GOODS_LOCKED,     # 线下支付→商品锁定
        config.ORDER_COMPLETED: config.STATUS_GOODS_SOLD,       # 完成→已售
        config.ORDER_CANCELED:  config.STATUS_GOODS_ON_SALE,    # 取消→恢复在售
    }
    return mapping.get(target_status)


# ============ 数据迁移（兼容旧状态编号 0-4 → 新编号 0-6）============

def migrate_old_orders():
    """幂等迁移：旧版订单状态（0-4）→ 新版（0-6）。
    旧: 0=已拍下 1=已锁定 2=线下确认 3=已完成 4=已取消
    新: 0=已拍下 1=已支付 2=已锁定 3=线下确认 4=已完成 5=已取消 6=线下支付

    幂等性：只迁移一次，检测到已无旧版状态值则跳过。
    注意：旧 status=4(已取消) 未迁移，因为与新 status=4(已完成) 冲突。
    """
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            # 检查是否有旧版状态的订单需要迁移
            # 旧 1(已锁定) → 新 2(已锁定) — 升级前不会存在新 1(已支付) 和 新 6(线下支付)
            cur.execute("SELECT COUNT(*) AS cnt FROM orders WHERE status=1")
            result = cur.fetchone()
            if result and result["cnt"] > 0:
                print("[migrate] 检测到旧版订单，开始迁移...")

                # 旧 1(已锁定) → 新 2(已锁定)
                cur.execute("UPDATE orders SET status=2 WHERE status=1")
                if cur.rowcount:
                    print(f"[migrate] 旧 1(已锁定)→新 2(已锁定): {cur.rowcount} 条")

                # 旧 2(线下确认) → 新 3(线下确认)
                cur.execute("UPDATE orders SET status=3 WHERE status=2")
                if cur.rowcount:
                    print(f"[migrate] 旧 2(线下确认)→新 3(线下确认): {cur.rowcount} 条")

                # 旧 3(已完成) → 新 4(已完成)
                cur.execute("UPDATE orders SET status=4 WHERE status=3")
                if cur.rowcount:
                    print(f"[migrate] 旧 3(已完成)→新 4(已完成): {cur.rowcount} 条")

                # 注意：旧 4(已取消) 保持不变，因为新状态中 5 才是已取消
                # 但为了统一，可以将旧 4 迁移到新 5
                cur.execute("UPDATE orders SET status=5 WHERE status=4")
                if cur.rowcount:
                    print(f"[migrate] 旧 4(已取消)→新 5(已取消): {cur.rowcount} 条")

                print("[migrate] 订单状态迁移完成")
            else:
                # 检查是否已经迁移过（存在新状态 1 或 6）
                cur.execute("SELECT COUNT(*) AS cnt FROM orders WHERE status IN (1, 6)")
                result = cur.fetchone()
                if result and result["cnt"] > 0:
                    print("[migrate] 已迁移或无需迁移，跳过")
                else:
                    print("[migrate] 没有需要迁移的旧版订单")

        conn.commit()
    except Exception as e:
        print(f"[migrate] 迁移失败: {e}")
        conn.rollback()
        raise
    finally:
        conn.close()


# ============ 订单核心操作 ============

def create_order(goods_id, buyer_id):
    """
    买家拍下商品 → 订单状态 0(已拍下)，商品自动锁定。

    校验：
    - 商品必须在售
    - 不可对自己商品下单
    - 不可重复下单（同一商品不能有多个进行中订单）
    """
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            # 1. 查商品（加行锁防止并发下单）
            cur.execute("SELECT * FROM goods WHERE id=%s FOR UPDATE", (goods_id,))
            goods = cur.fetchone()
            if not goods:
                raise NotFoundError("商品不存在")
            if goods["seller_id"] == buyer_id:
                raise ValidationError("不能对自己发布的商品下单")
            if goods["status"] == config.STATUS_GOODS_OFFLINE:
                raise ValidationError("商品已下架")
            if goods["status"] == config.STATUS_GOODS_SOLD:
                raise ValidationError("商品已售出")
            if goods["status"] == config.STATUS_GOODS_LOCKED:
                raise ValidationError("该商品正在交易中")

            # 2. 查重复订单
            cur.execute(
                "SELECT id FROM orders WHERE goods_id=%s AND status NOT IN (%s, %s) LIMIT 1",
                (goods_id, config.ORDER_COMPLETED, config.ORDER_CANCELED),
            )
            if cur.fetchone():
                raise ConflictError("该商品已有进行中的订单")

            # 3. 创建订单（状态=0 已拍下）
            cur.execute(
                "INSERT INTO orders (goods_id, buyer_id, seller_id, status) VALUES (%s, %s, %s, %s)",
                (goods_id, buyer_id, goods["seller_id"], config.ORDER_PENDING),
            )
            order_id = cur.lastrowid

            # 4. 系统自动锁定商品
            cur.execute(
                "UPDATE goods SET status=%s WHERE id=%s",
                (config.STATUS_GOODS_LOCKED, goods_id),
            )
        conn.commit()
        return order_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def transition_order(order_id, user_id, target_status):
    """
    通用订单状态转换。
    由用户触发（seller/buyer），校验角色权限和状态机合法性。
    自动联动商品状态。
    """
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            order = _get_order_or_404(order_id, cur, lock=True)
            _validate_transition(order, target_status)
            role, action_name = _get_transition_by_user(order, target_status, user_id)

            if role == "system":
                raise ForbiddenError("该操作由系统自动触发")

            _check_role(role, order, user_id, action_name)

            # 更新订单状态
            cur.execute(
                "UPDATE orders SET status=%s WHERE id=%s",
                (target_status, order_id),
            )

            # 商品状态联动 — 也锁住商品行防止并发
            cur.execute("SELECT status FROM goods WHERE id=%s FOR UPDATE",
                (order["goods_id"],))
            goods_status = _get_goods_status_for_order(target_status)
            if goods_status is not None:
                cur.execute(
                    "UPDATE goods SET status=%s WHERE id=%s",
                    (goods_status, order["goods_id"]),
                )
        conn.commit()
        return action_name
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def offline_pay_order(order_id, user_id):
    """
    买家选择线下支付 → 订单状态 0→6（线下支付）
    买家直接与卖家线下交易，无需在线退款流程。
    """
    return transition_order(order_id, user_id, config.ORDER_OFFLINE)

def cancel_order(order_id, user_id):
    """
    取消订单 / 退款 / 拒绝 / 取消订单（线下确认时）。
    - 状态 0(已拍下)：买家可取消、卖家可取消
    - 状态 1(已支付)：买家可退款、卖家可拒绝
    - 状态 3(线下确认)：买家/卖家均可取消（both 角色）
    由 transition_order 通过角色和状态机校验自动判断。
    取消后商品恢复在售。
    """
    return transition_order(order_id, user_id, config.ORDER_CANCELED)


# ============ 超时自动处理 ============

def _auto_transition(order_id, target_status, conn=None):
    """
    系统自动执行状态转换（不校验 user_id）。
    用于超时取消等场景。
    返回 (success: bool, action_name: str)。
    """
    own = conn is None
    if own:
        conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            order = _get_order_or_404(order_id, cur)

            _validate_transition(order, target_status)
            _, action_name = _get_transition_info(order, target_status, role_filter="system")

            if not action_name:
                raise ConflictError("系统无法触发该状态转换")

            cur.execute(
                "UPDATE orders SET status=%s WHERE id=%s",
                (target_status, order_id),
            )

            # 商品状态联动
            goods_status = _get_goods_status_for_order(target_status)
            if goods_status is not None:
                cur.execute(
                    "UPDATE goods SET status=%s WHERE id=%s",
                    (goods_status, order["goods_id"]),
                )
        if own:
            conn.commit()
        return True, action_name
    except Exception:
        if own:
            conn.rollback()
        raise
    finally:
        if own:
            conn.close()


def check_pending_timeout(conn=None):
    """
    扫描【0 已拍下】订单，超过 PAY_TIMEOUT_MINUTES 未支付 → 自动取消(5)。
    返回 (count, list_of_order_ids)。
    """
    own = conn is None
    if own:
        conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cutoff = datetime.now() - timedelta(minutes=config.PAY_TIMEOUT_MINUTES)
            cur.execute(
                "SELECT id, goods_id, created_at FROM orders "
                "WHERE status=%s AND created_at < %s",
                (config.ORDER_PENDING, cutoff),
            )
            expired = cur.fetchall()
            canceled = []
            for row in expired:
                try:
                    _auto_transition(row["id"], config.ORDER_CANCELED, conn)
                    canceled.append(row["id"])
                except Exception:
                    pass
        if own:
            conn.commit()
        return len(canceled), canceled
    finally:
        if own:
            conn.close()


# 添加线下支付超时检查函数
def check_offline_timeout(conn=None):
    """
    扫描【6 线下支付】订单，超过 OFFLINE_TIMEOUT_MINUTES 未锁定 → 自动取消(5)。
    返回 (count, list_of_order_ids)。
    """
    own = conn is None
    if own:
        conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cutoff = datetime.now() - timedelta(minutes=config.OFFLINE_TIMEOUT_MINUTES)
            cur.execute(
                "SELECT id, goods_id, created_at FROM orders "
                "WHERE status=%s AND created_at < %s",
                (config.ORDER_OFFLINE, cutoff),
            )
            expired = cur.fetchall()
            canceled = []
            for row in expired:
                try:
                    _auto_transition(row["id"], config.ORDER_CANCELED, conn)
                    canceled.append(row["id"])
                except Exception:
                    pass
        if own:
            conn.commit()
        return len(canceled), canceled
    finally:
        if own:
            conn.close()



def check_locked_timeout(conn=None):
    """
    扫描【1 已支付】订单，超过 LOCK_TIMEOUT_MINUTES 未锁定 → 自动取消(5)。
    返回 (count, list_of_order_ids)。
    """
    own = conn is None
    if own:
        conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cutoff = datetime.now() - timedelta(minutes=config.LOCK_TIMEOUT_MINUTES)
            cur.execute(
                "SELECT id, goods_id, updated_at FROM orders "
                "WHERE status=%s AND updated_at < %s",
                (config.ORDER_PAID, cutoff),
            )
            expired = cur.fetchall()
            canceled = []
            for row in expired:
                try:
                    _auto_transition(row["id"], config.ORDER_CANCELED, conn)
                    canceled.append(row["id"])
                except Exception:
                    pass
        if own:
            conn.commit()
        return len(canceled), canceled
    finally:
        if own:
            conn.close()


# 修改 check_all_timeouts 函数，包含线下支付超时检查
def check_all_timeouts(conn=None):
    """
    执行全部超时检查（支付超时 + 锁定超时 + 线下支付超时）。
    返回统计字典。
    """
    own = conn is None
    if own:
        conn = database.get_conn()
    try:
        pay_n, pay_ids = check_pending_timeout(conn)
        lock_n, lock_ids = check_locked_timeout(conn)
        offline_n, offline_ids = check_offline_timeout(conn)  # 新增
        conn.commit()
        return {
            "payment_timeout": {"count": pay_n, "order_ids": pay_ids},
            "lock_timeout": {"count": lock_n, "order_ids": lock_ids},
            "offline_timeout": {"count": offline_n, "order_ids": offline_ids},  # 新增
            "total": pay_n + lock_n + offline_n,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        if own:
            conn.close()


# ============ 订单查询 ============

def list_my_orders(user_id):
    """返回当前用户参与的所有订单（含商品快照、封面图、评价状态），按时间倒序。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    o.id          AS order_id,
                    o.status      AS order_status,
                    o.created_at  AS order_time,
                    g.id          AS goods_id,
                    g.title       AS goods_title,
                    g.price       AS goods_price,
                    buyer.id      AS buyer_id,
                    buyer.username AS buyer_name,
                    seller.id     AS seller_id,
                    seller.username AS seller_name,
                    r.id          AS review_id,
                    r.rating      AS review_rating,
                    r.comment     AS review_comment,
                    (SELECT url FROM goods_images
                     WHERE goods_id = g.id
                     ORDER BY sort_order, id LIMIT 1) AS cover_url
                FROM orders o
                JOIN goods g       ON g.id = o.goods_id
                JOIN users buyer   ON buyer.id = o.buyer_id
                JOIN users seller  ON seller.id = o.seller_id
                LEFT JOIN reviews r ON r.order_id = o.id
                WHERE o.buyer_id=%s OR o.seller_id=%s
                ORDER BY o.created_at DESC
                """,
                (user_id, user_id),
            )
            rows = cur.fetchall()

        result = []
        for r in rows:
            r["goods_price"] = float(r["goods_price"]) if r["goods_price"] else 0
            r["status_text"] = config.ORDER_STATUS.get(r["order_status"], "未知")
            r["has_reviewed"] = r["review_id"] is not None
            _enrich_timeout(r)
            result.append(r)
        return result
    finally:
        conn.close()


def get_order_detail(order_id, user_id):
    """返回订单详情，仅买卖双方可查看。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            order = _get_order_or_404(order_id, cur)
            if order["buyer_id"] != user_id and order["seller_id"] != user_id:
                raise ForbiddenError("无权查看该订单")

            goods = _query_goods(order["goods_id"], cur)
            if not goods:
                raise NotFoundError("关联商品不存在")

            cur.execute("SELECT username FROM users WHERE id=%s", (order["seller_id"],))
            seller = cur.fetchone()
            cur.execute("SELECT username FROM users WHERE id=%s", (order["buyer_id"],))
            buyer = cur.fetchone()

            # 查询评价（如果已完成）
            review = None
            if order["status"] == config.ORDER_COMPLETED:
                cur.execute("SELECT * FROM reviews WHERE order_id=%s", (order_id,))
                review = cur.fetchone()
                if review:
                    review["created_at"] = str(review["created_at"])

        detail = {
                "order_id": order["id"],
                "order_status": order["status"],
                "status": order["status"],
                "status_text": config.ORDER_STATUS.get(order["status"], "未知"),
                "order_time": str(order["created_at"]),
                "goods_id": goods["id"],
                "goods_title": goods["title"],
                "goods_price": float(goods["price"]),
                "buyer_id": order["buyer_id"],
                "buyer_name": buyer["username"] if buyer else "未知",
                "seller_id": order["seller_id"],
                "seller_name": seller["username"] if seller else "未知",
                "created_at": str(order["created_at"]),
                "updated_at": str(order["updated_at"]),
                "review": review,
                "can_review": order["status"] == config.ORDER_COMPLETED and review is None,
            }
        _enrich_timeout(detail)
        return detail
    except Exception:
        raise
    finally:
        conn.close()


def hard_delete_order(order_id, user_id):
    """物理删除订单。仅限已取消(5)状态，且仅买卖双方可操作。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            order = _get_order_or_404(order_id, cur)
            if order["buyer_id"] != user_id and order["seller_id"] != user_id:
                raise ForbiddenError("无权删除该订单")
            if order["status"] != config.ORDER_CANCELED:
                raise ConflictError("仅已取消的订单可删除")
            cur.execute("DELETE FROM orders WHERE id=%s", (order_id,))
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============ 评价功能 ============

def add_review(order_id, user_id, rating, comment=""):
    """为已完成订单添加评价。仅买家、仅一次。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            order = _get_order_or_404(order_id, cur)

            if order["buyer_id"] != user_id:
                raise ForbiddenError("仅买家可评价")
            if order["status"] != config.ORDER_COMPLETED:
                raise ValidationError("仅已完成订单可评价")
            if rating < 1 or rating > 5:
                raise ValidationError("评分必须为 1-5")

            cur.execute("SELECT id FROM reviews WHERE order_id=%s", (order_id,))
            if cur.fetchone():
                raise ConflictError("该订单已评价")

            cur.execute(
                "INSERT INTO reviews (order_id, rating, comment) VALUES (%s, %s, %s)",
                (order_id, rating, comment),
            )
            review_id = cur.lastrowid
        conn.commit()
        return review_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_review(order_id, user_id):
    """获取订单评价。仅订单参与者可查看。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            order = _get_order_or_404(order_id, cur)
            if order["buyer_id"] != user_id and order["seller_id"] != user_id:
                raise ForbiddenError("无权查看该订单评价")

            cur.execute("SELECT * FROM reviews WHERE order_id=%s", (order_id,))
            review = cur.fetchone()
            if not review:
                return None
            review["created_at"] = str(review["created_at"])
            return review
    finally:
        conn.close()


def check_order_status(order_id, user_id):
    """订单状态综合查询：是否完成、是否可评价、评价情况。"""
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            order = _get_order_or_404(order_id, cur)
            if order["buyer_id"] != user_id and order["seller_id"] != user_id:
                raise ForbiddenError("无权查看该订单")

            is_completed = order["status"] == config.ORDER_COMPLETED

            review = None
            if is_completed:
                cur.execute("SELECT * FROM reviews WHERE order_id=%s", (order_id,))
                review = cur.fetchone()
                if review:
                    review["created_at"] = str(review["created_at"])

            return {
                "order_id": order["id"],
                "status": order["status"],
                "status_text": config.ORDER_STATUS.get(order["status"], "未知"),
                "is_completed": is_completed,
                "can_review": is_completed and review is None,
                "has_reviewed": review is not None,
                "review": review,
            }
    finally:
        conn.close()
