# 校园二手交易平台 — 三组合并版

## 包含功能

| 模块 | 功能 | 负责组 |
|------|------|--------|
| M0   | 用户注册、登录、退出、修改资料、上传头像 | 1-5 组 |
| M1   | 商品发布、分类树、商品详情、修改、下架 | 1-1 组 |
| M2   | 商品搜索与筛选 | 1-4 组 |
| M3   | 订单管理、支付、评价（状态机） | 1-4 组 |
| M5   | 个人中心（我的发布/买到/收藏夹/足迹/评价） | 1-5 组 |

---

## 环境要求

- Python 3.9+
- MySQL 8.0+（需提前安装并启动）
- 网络可访问 Google Fonts（前端字体，无网络也能运行，只是字体降级）

---

## 一键启动

### 第一步：安装依赖（只需一次）

```bash
cd campus-trade-merged
pip install -r requirements.txt
```

### 第二步：确认 MySQL 配置

打开 `backend/config.py`，确认以下配置与你的 MySQL 一致：

```python
DB_HOST     = "127.0.0.1"   # MySQL 地址
DB_PORT     = 3306
DB_USER     = "root"
DB_PASSWORD = "123456"       # ← 改成你的 MySQL 密码
DB_NAME     = "d2c_market"  # 库名（会自动创建）
```

### 第三步：启动后端

```bash
cd backend
uvicorn main:app --reload --port 8000
```

### 第四步：打开浏览器

访问 http://127.0.0.1:8000/

**演示账号：** alice / 123456　或　bob / 123456

---

## 让其他人也能访问（ngrok）

```bash
# 另开一个终端
ngrok http 8000
```

Terminal 会显示 `https://xxxxx.ngrok-free.app`，把这个地址发给同学即可，
他们不需要连同一个 Wi-Fi。

---

## 接口文档

启动后访问 http://127.0.0.1:8000/docs

---

## 项目结构

```
campus-trade-merged/
├── backend/
│   ├── main.py          # 启动入口，注册所有路由
│   ├── config.py        # 全局配置（数据库、JWT、文件路径）
│   ├── database.py      # MySQL 建库建表、演示数据播种
│   ├── models.py        # Pydantic 数据模型
│   ├── utils/
│   │   ├── auth.py      # JWT 鉴权（三组统一 SECRET_KEY）
│   │   ├── storage.py   # 图片上传存储
│   │   └── categories.py# 分类树工具
│   ├── routers/
│   │   ├── goods.py     # M1 商品路由（1-1 组）
│   │   ├── search.py    # M2 搜索路由（1-4 组）
│   │   ├── orders.py    # M3 订单管理路由（1-4 组）
│   │   ├── users.py     # M0 用户路由（1-5 组）
│   │   └── profile.py   # M5 个人中心路由（1-5 组）
│   ├── services/
│   │   ├── goods_service.py  # M1 业务逻辑
│   │   └── order_service.py  # M3 订单业务逻辑
│   └── uploads/         # 上传的图片存放目录
└── frontend/
    ├── pages/
    │   ├── login.html   # 登录页（1-5 设计）
    │   ├── register.html# 注册页（1-5 设计）
    │   ├── profile.html # 个人中心（1-5 设计）
    │   ├── publish.html # 发布商品（1-1 设计）
    │   ├── mine.html    # 我的发布（1-1 设计）
    │   ├── detail.html  # 商品详情（1-1 设计，含收藏按钮）
    │   ├── edit.html    # 编辑商品（1-1 设计）
    │   └── orders.html  # 订单管理（1-4 设计，含状态机与评价）
    └── static/
        ├── css/style.css
        └── js/
            ├── utils.js         # 统一请求工具（三组合并）
            └── components/
                ├── CategoryTree.js
                └── ImageUploader.js
```

---

## JWT 说明

三组使用同一个 `SECRET_KEY`（见 `backend/utils/auth.py`），token 完全互通。
任意一个登录接口登录后，其他组的接口都能识别。
