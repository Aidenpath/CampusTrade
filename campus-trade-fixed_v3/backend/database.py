"""
database.py — MySQL 连接与初始化（合并版）

建表范围：
  users / categories / campuses / goods / goods_images  ← 1-1 组
  orders / reviews                                       ← 1-4 组（最小字段）
  favorites / browse_history                             ← 1-5 组
"""
import os
import pymysql
from pymysql.cursors import DictCursor
import config


def _server_conn():
    return pymysql.connect(
        host=config.DB_HOST, port=config.DB_PORT,
        user=config.DB_USER, password=config.DB_PASSWORD,
        charset=config.DB_CHARSET, autocommit=True,
    )


def get_conn():
    return pymysql.connect(
        host=config.DB_HOST, port=config.DB_PORT,
        user=config.DB_USER, password=config.DB_PASSWORD,
        database=config.DB_NAME, charset=config.DB_CHARSET,
        cursorclass=DictCursor, autocommit=False,
    )


def _create_database():
    conn = _server_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{config.DB_NAME}` "
                f"DEFAULT CHARACTER SET {config.DB_CHARSET} "
                f"COLLATE {config.DB_CHARSET}_general_ci"
            )
    finally:
        conn.close()


DDL_STATEMENTS = [
    # 用户表
    """
    CREATE TABLE IF NOT EXISTS users (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        username    VARCHAR(50)  NOT NULL UNIQUE,
        password    VARCHAR(255) NOT NULL,
        phone       VARCHAR(20),
        campus      VARCHAR(50),
        avatar      VARCHAR(255) DEFAULT '/static/default_avatar.png',
        created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 分类表
    """
    CREATE TABLE IF NOT EXISTS categories (
        id         INT AUTO_INCREMENT PRIMARY KEY,
        name       VARCHAR(50) NOT NULL,
        parent_id  INT NULL,
        sort_order INT DEFAULT 0,
        INDEX idx_parent (parent_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 校区表
    """
    CREATE TABLE IF NOT EXISTS campuses (
        id   INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(50) NOT NULL UNIQUE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 商品表
    """
    CREATE TABLE IF NOT EXISTS goods (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        title       VARCHAR(100)  NOT NULL,
        price       DECIMAL(10,2) NOT NULL,
        `condition` VARCHAR(20)   NOT NULL,
        campus      VARCHAR(50)   NOT NULL,
        category_id INT           NOT NULL,
        description TEXT,
        seller_id   INT           NOT NULL,
        heat        INT    DEFAULT 0,
        status      TINYINT DEFAULT 0,
        created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        INDEX idx_seller   (seller_id),
        INDEX idx_status   (status),
        INDEX idx_category (category_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 商品图片表
    """
    CREATE TABLE IF NOT EXISTS goods_images (
        id         INT AUTO_INCREMENT PRIMARY KEY,
        goods_id   INT NOT NULL,
        url        VARCHAR(255) NOT NULL,
        sort_order INT DEFAULT 0,
        INDEX idx_goods (goods_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 订单表（1-4 组完整版，含 updated_at 用于超时检测）
    """
    CREATE TABLE IF NOT EXISTS orders (
        id         INT AUTO_INCREMENT PRIMARY KEY,
        goods_id   INT            NOT NULL,
        buyer_id   INT            NOT NULL,
        seller_id  INT            NOT NULL,
        status     TINYINT        DEFAULT 0,
        created_at DATETIME       DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME       DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        INDEX idx_buyer  (buyer_id),
        INDEX idx_seller (seller_id),
        INDEX idx_goods  (goods_id),
        INDEX idx_status (status)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 评价表（1-4 组版本：order_id UNIQUE，字段用 comment）
    """
    CREATE TABLE IF NOT EXISTS reviews (
        id         INT AUTO_INCREMENT PRIMARY KEY,
        order_id   INT            NOT NULL UNIQUE,
        rating     TINYINT        NOT NULL,
        comment    TEXT,
        created_at DATETIME       DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_order (order_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 收藏表（1-5 组 M5）
    """
    CREATE TABLE IF NOT EXISTS favorites (
        id         INT AUTO_INCREMENT PRIMARY KEY,
        user_id    INT NOT NULL,
        goods_id   INT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uq_user_goods (user_id, goods_id),
        INDEX idx_user (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # 历史足迹表（1-5 组 M5）
    """
    CREATE TABLE IF NOT EXISTS browse_history (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        user_id     INT NOT NULL,
        goods_id    INT NOT NULL,
        browse_time DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uq_user_goods (user_id, goods_id),
        INDEX idx_user (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
]


DEMO_CATEGORIES = {
    "电子数码": {
        "电脑办公": ["笔记本", "平板", "键鼠外设"],
        "手机通讯": ["手机", "智能手表", "耳机"],
    },
    "图书教材": {
        "教材教辅": ["计算机类", "外语类", "考研资料"],
        "课外读物": ["小说", "杂志"],
    },
    "生活用品": {
        "宿舍家居": ["小家电", "收纳", "床上用品"],
        "运动户外": ["球类", "健身器材"],
    },
}


def _seed_categories(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM categories")
        if cur.fetchone()["c"] > 0:
            return

        def insert_node(name, parent_id, order):
            cur.execute(
                "INSERT INTO categories (name, parent_id, sort_order) VALUES (%s, %s, %s)",
                (name, parent_id, order),
            )
            return cur.lastrowid

        def walk(node, parent_id):
            for i, (name, children) in enumerate(node.items()):
                nid = insert_node(name, parent_id, i)
                if isinstance(children, dict):
                    walk(children, nid)
                elif isinstance(children, list):
                    for j, leaf in enumerate(children):
                        insert_node(leaf, nid, j)

        walk(DEMO_CATEGORIES, None)
    conn.commit()


def _seed_campuses(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM campuses")
        if cur.fetchone()["c"] > 0:
            return
        for name in config.DEFAULT_CAMPUSES:
            cur.execute("INSERT INTO campuses (name) VALUES (%s)", (name,))
    conn.commit()


def _seed_users(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM users")
        if cur.fetchone()["c"] > 0:
            return
        # 演示账号，密码用 bcrypt 哈希（明文 123456）
        import bcrypt
        hashed = bcrypt.hashpw(b"123456", bcrypt.gensalt()).decode()
        demo = [
            ("alice", hashed, "13800000001", "本部"),
            ("bob",   hashed, "13800000002", "北区"),
        ]
        for u, p, phone, campus in demo:
            cur.execute(
                "INSERT INTO users (username, password, phone, campus) VALUES (%s,%s,%s,%s)",
                (u, p, phone, campus),
            )
    conn.commit()


def _seed_goods(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM goods")
        if cur.fetchone()["c"] > 0:
            return

        def leaf_id(name):
            cur.execute("SELECT id FROM categories WHERE name=%s LIMIT 1", (name,))
            row = cur.fetchone()
            return row["id"] if row else None

        demo_goods = [
            ("九成新 iPhone 13", 3200.00, "几乎全新", "本部", leaf_id("手机"),   1, "自用一年，无磕碰，配件齐全。", 28),
            ("联想小新 Pro 14",  4100.00, "有使用痕迹", "北区", leaf_id("笔记本"), 2, "毕业出，i5/16G/512G，电池健康度 90%。", 15),
            ("考研数学全套资料",    80.00, "有使用痕迹", "本部", leaf_id("考研资料"),1, "张宇+李永乐全套，有少量笔记。", 42),
        ]
        for title, price, cond, campus, cid, seller, desc, heat in demo_goods:
            if cid is None:
                continue
            cur.execute(
                "INSERT INTO goods (title, price, `condition`, campus, category_id, "
                "seller_id, description, heat, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0)",
                (title, price, cond, campus, cid, seller, desc, heat),
            )
            gid = cur.lastrowid
            cur.execute(
                "INSERT INTO goods_images (goods_id, url, sort_order) VALUES (%s,%s,0)",
                (gid, "/uploads/placeholder.png"),
            )
    conn.commit()




def _migrate_reviews(conn):
    """
    自动将旧版 reviews 表（content/buyer_id/seller_id 字段）迁移为新版（comment 字段）。
    CREATE TABLE IF NOT EXISTS 不会修改已存在的表，所以需要手动迁移一次。
    """
    with conn.cursor() as cur:
        # 检查旧字段 content 是否存在
        cur.execute("SHOW COLUMNS FROM reviews LIKE 'content'")
        if not cur.fetchone():
            return  # 已是新结构，无需迁移

        print("[migrate] reviews 表发现旧结构，开始迁移…")
        # 先加新列
        try:
            cur.execute("ALTER TABLE reviews ADD COLUMN comment TEXT")
        except Exception:
            pass
        # 把旧数据复制过来
        cur.execute("UPDATE reviews SET comment = content WHERE comment IS NULL")
        # 删除旧列
        for col in ("content", "buyer_id", "seller_id"):
            try:
                cur.execute(f"ALTER TABLE reviews DROP COLUMN `{col}`")
                print(f"[migrate] reviews.{col} 已删除")
            except Exception:
                pass
    conn.commit()
    print("[migrate] reviews 迁移完成")


def _migrate_orders(conn):
    """为旧版 orders 表补充 updated_at 字段（超时检测依赖）。"""
    with conn.cursor() as cur:
        cur.execute("SHOW COLUMNS FROM orders LIKE 'updated_at'")
        if cur.fetchone():
            return
        print("[migrate] orders 表缺少 updated_at，正在添加…")
        cur.execute(
            "ALTER TABLE orders ADD COLUMN updated_at DATETIME "
            "DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"
        )
    conn.commit()
    print("[migrate] orders.updated_at 添加完成")

def init_db():
    _create_database()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for ddl in DDL_STATEMENTS:
                cur.execute(ddl)
        conn.commit()
        _seed_categories(conn)
        _seed_campuses(conn)
        _seed_users(conn)
        _seed_goods(conn)
        _migrate_reviews(conn)
        _migrate_orders(conn)
    finally:
        conn.close()
    _ensure_placeholder_image()


def _ensure_placeholder_image():
    path = os.path.join(config.UPLOAD_DIR, "placeholder.png")
    if os.path.exists(path):
        return
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (400, 400), (235, 238, 245))
        d = ImageDraw.Draw(img)
        d.rectangle([10, 10, 390, 390], outline=(180, 188, 200), width=3)
        d.text((140, 190), "No Image", fill=(140, 150, 165))
        img.save(path)
    except Exception:
        pass
