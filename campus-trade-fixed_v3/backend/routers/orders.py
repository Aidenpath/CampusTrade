"""
routers/orders.py —— 订单 API 路由

状态机编号：
  0 已拍下 → 买家支付 → 1 已支付 → 卖家锁定 → 2 已锁定
  0 已拍下 → 线下支付 → 6 线下支付 → 卖家锁定 → 2 已锁定
  → 买家线下确认 → 3 线下确认 → 买家确认收货 → 4 已完成
  0(已拍下) → 买家/卖家取消
  1(已支付) → 买家退款
  6(线下支付) → 买家放弃/卖家拒绝/超时取消

接口清单：
  POST   /api/orders                   创建订单（买家拍下）
  GET    /api/orders                   我的订单列表
  GET    /api/orders/{id}              订单详情
  DELETE /api/orders/{id}              物理删除已取消订单
  POST   /api/orders/{id}/online-pay   买家支付（0→1）
  POST   /api/orders/{id}/offline-pay  线下支付（0→6）  # 新增
  POST   /api/orders/{id}/lock         卖家锁定（1→2 或 6→2）
  POST   /api/orders/{id}/confirm      买家线下确认（2→3）
  POST   /api/orders/{id}/complete     买家确认收货（3→4）
  POST   /api/orders/{id}/cancel       取消订单（0/1/6→5）
  POST   /api/orders/check-timeouts    手动触发超时检查
  GET    /api/orders/{id}/status       订单状态判断（是否完成/可评价）
  POST   /api/orders/{id}/review       添加评价
  GET    /api/orders/{id}/review       获取评价
"""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from services import order_service as svc
from utils.auth import get_current_user
from config import (
    ORDER_PENDING,
    ORDER_PAID,
    ORDER_LOCKED,
    ORDER_CONFIRMED,
    ORDER_COMPLETED,
    ORDER_CANCELED,
    PAY_TIMEOUT_MINUTES,
    LOCK_TIMEOUT_MINUTES,
)

router = APIRouter(prefix="/api/orders", tags=["订单管理"])


class CreateOrderRequest(BaseModel):
    goods_id: int


class ReviewRequest(BaseModel):
    rating: int
    comment: str = ""


def _handle(e: Exception):
    """业务异常转 HTTP 状态码。"""
    if isinstance(e, svc.NotFoundError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))
    if isinstance(e, svc.ForbiddenError):
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(e))
    if isinstance(e, svc.ConflictError):
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    if isinstance(e, svc.ValidationError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    raise e


@router.post("", summary="创建订单（买家拍下）")
def api_create_order(
    body: CreateOrderRequest,
    user=Depends(get_current_user),
):
    """0(已拍下) 买家拍下商品，商品自动锁定。"""
    try:
        order_id = svc.create_order(body.goods_id, user["id"])
        return {"order_id": order_id, "message": "下单成功，商品已锁定"}
    except Exception as e:
        _handle(e)


@router.get("", summary="我的订单列表")
def api_list_orders(user=Depends(get_current_user)):
    try:
        orders = svc.list_my_orders(user["id"])
        return {"orders": orders, "total": len(orders)}
    except Exception as e:
        _handle(e)


@router.get("/{order_id}", summary="订单详情")
def api_get_order(order_id: int, user=Depends(get_current_user)):
    try:
        return svc.get_order_detail(order_id, user["id"])
    except Exception as e:
        _handle(e)


@router.delete("/{order_id}", summary="删除已取消订单")
def api_delete_order(order_id: int, user=Depends(get_current_user)):
    """仅限已取消(5)状态的订单。"""
    try:
        svc.hard_delete_order(order_id, user["id"])
        return {"message": "订单已删除"}
    except Exception as e:
        _handle(e)


@router.post("/{order_id}/online-pay", summary="买家支付（0→1）")
def api_pay_order(order_id: int, user=Depends(get_current_user)):
    """买家支付，订单状态 0→1（已支付）。"""
    try:
        action = svc.transition_order(order_id, user["id"], ORDER_PAID)
        return {"message": f"操作成功：{action}"}
    except Exception as e:
        _handle(e)


@router.post("/{order_id}/lock", summary="卖家锁定（1→2）")
def api_lock_order(order_id: int, user=Depends(get_current_user)):
    """卖家锁定，订单状态 1→2（已锁定）。"""
    try:
        action = svc.transition_order(order_id, user["id"], ORDER_LOCKED)
        return {"message": f"操作成功：{action}"}
    except Exception as e:
        _handle(e)


@router.post("/{order_id}/offline-pay", summary="线下支付（0→6）")
def api_offline_pay_order(order_id: int, user=Depends(get_current_user)):
    """买家选择线下支付，订单状态 0→6（线下支付）。买家与卖家线下交易，无在线退款流程。"""
    try:
        action = svc.offline_pay_order(order_id, user["id"])
        return {"message": f"操作成功：{action}"}
    except Exception as e:
        _handle(e)


@router.post("/{order_id}/confirm", summary="买家线下确认（2→3）")
def api_confirm_order(order_id: int, user=Depends(get_current_user)):
    """双方约定线下交易后，买家点击确认，订单状态 2→3。"""
    try:
        action = svc.transition_order(order_id, user["id"], ORDER_CONFIRMED)
        return {"message": f"操作成功：{action}"}
    except Exception as e:
        _handle(e)


@router.post("/{order_id}/complete", summary="买家确认收货（3→4）")
def api_complete_order(order_id: int, user=Depends(get_current_user)):
    """买家确认收货，订单状态 3→4，商品标记已售。"""
    try:
        action = svc.transition_order(order_id, user["id"], ORDER_COMPLETED)
        return {"message": f"操作成功：{action}"}
    except Exception as e:
        _handle(e)


@router.post("/{order_id}/cancel", summary="取消订单/退款（0/1→5）")
def api_cancel_order(order_id: int, user=Depends(get_current_user)):
    """取消或退款订单。状态0(已拍下)买家/卖家可取消；状态1(已支付)买家可退款。取消后商品恢复在售。"""
    try:
        action = svc.cancel_order(order_id, user["id"])
        return {"message": f"操作成功：{action}"}
    except Exception as e:
        _handle(e)


@router.post("/check-timeouts", summary="手动触发超时检查")
def api_check_timeouts(user=Depends(get_current_user)):
    """
    扫描超时订单并自动取消：
    - 【0 已拍下】超过 {PAY_TIMEOUT_MINUTES} 分钟未支付 → 自动取消
    - 【1 已支付】超过 {LOCK_TIMEOUT_MINUTES} 分钟未锁定 → 自动取消
    """
    try:
        result = svc.check_all_timeouts()
        msg_parts = []
        if result["payment_timeout"]["count"]:
            msg_parts.append(f"支付超时取消 {result['payment_timeout']['count']} 单")
        if result["lock_timeout"]["count"]:
            msg_parts.append(f"锁定超时取消 {result['lock_timeout']['count']} 单")
        msg = "、".join(msg_parts) if msg_parts else "无超时订单"
        return {"message": f"超时检查完成：{msg}", "detail": result}
    except Exception as e:
        _handle(e)


@router.get("/{order_id}/status", summary="订单状态判断")
def api_check_status(order_id: int, user=Depends(get_current_user)):
    try:
        return svc.check_order_status(order_id, user["id"])
    except Exception as e:
        _handle(e)


@router.post("/{order_id}/review", summary="添加评价")
def api_add_review(
    order_id: int,
    body: ReviewRequest,
    user=Depends(get_current_user),
):
    try:
        review_id = svc.add_review(order_id, user["id"], body.rating, body.comment)
        return {"review_id": review_id, "message": "评价成功"}
    except Exception as e:
        _handle(e)


@router.get("/{order_id}/review", summary="查看评价")
def api_get_review(order_id: int, user=Depends(get_current_user)):
    try:
        review = svc.get_review(order_id, user["id"])
        if review is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "暂无评价")
        return review
    except Exception as e:
        _handle(e)