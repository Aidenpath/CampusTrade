"""
config.py — 全局配置
"""
import os

BACKEND_DIR  = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR  = os.path.dirname(BACKEND_DIR)
UPLOAD_DIR   = os.path.join(BACKEND_DIR, "uploads")
FRONTEND_DIR = os.path.join(PROJECT_DIR, "frontend")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# MySQL 配置
DB_HOST     = os.getenv("DB_HOST",     "127.0.0.1")
DB_PORT     = int(os.getenv("DB_PORT", "3306"))
DB_USER     = os.getenv("DB_USER",     "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "123456") #################################### 改成自己的数据库密码
DB_NAME     = os.getenv("DB_NAME",     "d2c_market")
DB_CHARSET  = "utf8mb4"

# JWT（三组统一密钥）
SECRET_KEY        = os.getenv("JWT_SECRET", "d2c-campus-market-secret-key-change-me")
JWT_ALGORITHM     = "HS256"
JWT_EXPIRE_MINUTES = 60 * 24 * 7   # 7 天

# 图片上传规则
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png"}
ALLOWED_IMAGE_MIME = {"image/jpeg", "image/png"}
MAX_IMAGE_SIZE     = 5 * 1024 * 1024
MIN_IMAGE_COUNT    = 1
MAX_IMAGE_COUNT    = 9

# 商品状态
GOODS_STATUS  = {0: "在售", 1: "已售", 2: "下架", 3: "锁定"}
STATUS_ON_SALE = 0
STATUS_SOLD    = 1
STATUS_OFFLINE = 2
STATUS_LOCKED  = 3

# 新旧程度
CONDITIONS = ["全新", "几乎全新", "有使用痕迹", "老旧"]

# 校区
DEFAULT_CAMPUSES = ["本部", "北区", "南校区", "东校区"]

# ============ 订单状态常量（1-4 组）============
ORDER_STATUS = {
    0: "已拍下", 1: "已支付", 2: "已锁定",
    3: "线下确认", 4: "已完成", 5: "已取消",
    6: "线下支付",  # 新增
}
ORDER_PENDING   = 0
ORDER_PAID      = 1
ORDER_LOCKED    = 2
ORDER_CONFIRMED = 3
ORDER_COMPLETED = 4
ORDER_CANCELED  = 5
ORDER_OFFLINE   = 6  # 新增：线下支付

ORDER_TRANSITIONS = {
    0: [(1, "buyer",  "买家支付"),
        (6, "buyer",  "线下支付"),  # 新增：买家选择线下支付
        (5, "buyer",  "买家取消"),
        (5, "seller", "卖家取消"),
        (5, "system", "超时未支付，系统自动取消")],
    1: [(2, "seller", "卖家锁定"),
        (5, "buyer",  "买家退款"),
        (5, "seller", "卖家拒绝"),
        (5, "system", "超时未确认，系统自动取消")],
    6: [(2, "seller", "卖家锁定"),  # 线下支付后，卖家和买家线下交易，由卖家锁定确认
        (5, "buyer",  "买家放弃" ),
        (5, "seller", "卖家拒绝"),  # 卖家可拒绝
        (5, "system", "超时未确认，系统自动取消")],  # 新增：线下支付的超时处理
    2: [(3, "buyer",  "买家线下确认")],
    3: [(4, "buyer",  "买家确认收货"),
        (5, "both",   "取消订单")],
}
PAY_TIMEOUT_MINUTES  = 30
LOCK_TIMEOUT_MINUTES = 60 * 24
OFFLINE_TIMEOUT_MINUTES = 7 * 24 * 60  # 新增：线下支付超时时间（7天）

GOODS_STATUS_MAP       = {0: "在售", 1: "已售", 2: "下架", 3: "锁定"}
STATUS_GOODS_ON_SALE   = 0
STATUS_GOODS_SOLD      = 1
STATUS_GOODS_OFFLINE   = 2
STATUS_GOODS_LOCKED    = 3