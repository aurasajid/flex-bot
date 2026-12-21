"""
REST API endpoints for programmatic UC/Shell/Topup orders and UID lookups.
Integrated with the unified SQLite database, commands/uc.py, commands/shell.py,
and services/uid_checker.py.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse

import database as db
from commands.shell import PRODUCT_MAPPING as SHELL_DB_MAPPING
from commands.uc import (
    TP_PRODUCT_MAPPING,
    UC_PRODUCT_MAPPING,
    call_topup_api_sync,
    get_voucher_code_atomic,
)
from services.uid_checker import fetch_uid_info

logger = logging.getLogger("UCBot.api")

router = APIRouter(prefix="/api", tags=["API Orders"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _validate_api_key(key: str) -> Optional[Dict[str, Any]]:
    """Validate API key and return user data."""
    if not key or not key.startswith("fl_"):
        return None

    key_data = await db.kv_get(f"apikey_{key}")
    if not key_data or not key_data.get("is_active"):
        return None

    user_id = key_data.get("user_id")
    if not user_id:
        return None

    user_doc = await db.get_user(user_id)
    if not user_doc:
        return None

    key_data["total_requests"] = key_data.get("total_requests", 0) + 1
    key_data["last_used"] = _now_iso()
    await db.kv_set(f"apikey_{key}", key_data)

    return {
        "user_id": str(user_id),
        "user_doc": user_doc,
        "key_data": key_data,
    }


async def _calc_prices(
    uid: str, orders: Dict[str, int], currency: str = "bdt"
) -> Tuple[float, Dict[str, float]]:
    prices = await db.get_prices_for_user(uid, list(orders.keys()), currency=currency)
    price_key = f"{currency}_price"
    total = 0.0
    per_unit: Dict[str, float] = {}
    for pname, qty in orders.items():
        val = prices.get(pname, {}).get(price_key)
        if val is None:
            return -1.0, {}
        unit = float(val)
        per_unit[pname] = unit
        total += unit * int(qty)
    return round(total, 6), per_unit


async def _check_stock(orders: Dict[str, int]) -> List[Dict[str, Any]]:
    failures: List[Dict[str, Any]] = []
    for pname, qty in orders.items():
        avail = await asyncio.to_thread(db.get_code_count, pname)
        avail_int = int(avail or 0)
        if avail_int < int(qty):
            failures.append({"product": pname, "requested": int(qty), "available": avail_int})
    return failures


async def _deduct(uid: str, amount: float, allow_due: bool = False) -> Dict[str, Any]:
    user_doc = await db.get_user(uid)
    if not user_doc:
        return {"success": False, "reason": "user_not_found"}

    balance = float(user_doc.get("balance", 0.0))
    due_balance = float(user_doc.get("due_balance", 0.0))
    due_limit = float(user_doc.get("due_limit", 0.0))

    if allow_due:
        available_due = due_limit - due_balance
        if due_limit <= 0 or available_due < amount:
            return {
                "success": False,
                "reason": "due_limit_exceeded",
                "due_needed": amount,
                "due_balance": due_balance,
                "due_limit": due_limit,
            }
        ok = await asyncio.to_thread(db.add_due, uid, amount)
        if not ok:
            return {"success": False, "reason": "db_error"}
        return {
            "success": True,
            "balance_before": balance,
            "balance_after": balance,
            "balance_used": 0.0,
            "due_before": due_balance,
            "due_after": round(due_balance + amount, 6),
            "due_used": amount,
            "due_limit": due_limit,
        }

    if balance < amount:
        return {"success": False, "reason": "insufficient_balance", "balance": balance}

    ok = await asyncio.to_thread(db.add_balance, uid, -amount)
    if not ok:
        return {"success": False, "reason": "db_error"}
    return {
        "success": True,
        "balance_before": balance,
        "balance_after": round(balance - amount, 6),
        "balance_used": amount,
        "due_before": due_balance,
        "due_after": due_balance,
        "due_used": 0.0,
        "due_limit": due_limit,
    }


async def _refund(uid: str, balance_used: float, due_used: float) -> None:
    if balance_used > 0:
        await asyncio.to_thread(db.add_balance, uid, balance_used)
    if due_used > 0:
        await asyncio.to_thread(db.add_due, uid, -due_used)


@router.get("/uid-check/{uid}")
async def api_uid_check(
    uid: str,
    x_api_key: str = Header(default="", alias="X-API-Key"),
):
    """Programmatic Free Fire UID/name lookup using configured 3-API fallback."""
    auth = await _validate_api_key(x_api_key)
    if not auth:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    result = await fetch_uid_info(uid)
    status = 200 if result.get("success") else (404 if result.get("invalid_uid") else 502)
    return JSONResponse(result, status_code=status)


@router.post("/order/voucher")
async def api_order_voucher(
    request: Request,
    x_api_key: str = Header(default="", alias="X-API-Key"),
):
    """Order UC vouchers via API."""
    auth = await _validate_api_key(x_api_key)
    if not auth:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")

    uid = auth["user_id"]
    user_doc = auth["user_doc"]

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    orders = body.get("orders", {})
    currency = (body.get("currency", "bdt") or "bdt").lower().strip()
    use_baki = bool(body.get("use_baki", False))
    player_id = str(body.get("player_id", "")).strip() or uid

    if not orders or not isinstance(orders, dict):
        raise HTTPException(status_code=400, detail="No orders specified")
    if currency not in ("bdt", "usdt"):
        raise HTTPException(status_code=400, detail="currency must be 'bdt' or 'usdt'")
    if currency == "usdt" and user_doc.get("usdt_status") != "active":
        raise HTTPException(status_code=403, detail="USDT not active for this user")

    total_qty = sum(int(q) for q in orders.values())
    if total_qty < 1 or total_qty > 100:
        raise HTTPException(status_code=400, detail="Order quantity must be between 1 and 100")

    valid_uc_names = set(UC_PRODUCT_MAPPING.values())
    invalid = [p for p in orders if p not in valid_uc_names]
    if invalid:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid products: {', '.join(invalid)}. Valid: {sorted(valid_uc_names)}",
        )

    failures = await _check_stock(orders)
    if failures:
        return JSONResponse(
            {"success": False, "error": "insufficient_stock", "details": failures},
            status_code=409,
        )

    total_cost, per_unit = await _calc_prices(uid, orders, currency)
    if total_cost < 0:
        raise HTTPException(status_code=400, detail="Price not set for one or more products")

    order_id = f"api_{int(time.time())}_{uid}"
    deduct_res = await _deduct(uid, total_cost, allow_due=use_baki)
    if not deduct_res.get("success"):
        reason = deduct_res.get("reason", "unknown")
        raise HTTPException(status_code=402, detail={"error": reason, **deduct_res})

    reserved: Dict[str, List[str]] = {}
    for pname, qty in orders.items():
        ok, codes, err = await get_voucher_code_atomic(pname, quantity=int(qty))
        if not ok:
            for prev_name, prev_codes in reserved.items():
                await asyncio.to_thread(db.add_product_codes, prev_name, prev_codes)
            await _refund(uid, deduct_res["balance_used"], deduct_res["due_used"])
            raise HTTPException(status_code=409, detail=f"Stock reservation failed for {pname}: {err}")
        reserved[pname] = codes

    response_codes = {
        pname: {
            "codes": codes,
            "qty": len(codes),
            "unit_price": per_unit[pname],
            "subtotal": round(per_unit[pname] * len(codes), 6),
        }
        for pname, codes in reserved.items()
    }

    payment = "baki" if use_baki else "balance"
    await db.add_delivery(
        order_id=order_id,
        user_id=uid,
        user_name=user_doc.get("name", uid),
        command="api_voucher",
        product_type="uc",
        currency=currency,
        payment=payment,
        status="delivered",
        products=[
            {"product_name": p, "qty": info["qty"], "unit_price": info["unit_price"], "subtotal": info["subtotal"]}
            for p, info in response_codes.items()
        ],
        total_price=total_cost,
        base_price=total_cost,
        fee_amount=0.0,
        is_admin=False,
        player_id=player_id,
        chat_id=0,
        **{
            k: deduct_res[k]
            for k in (
                "balance_before",
                "balance_after",
                "balance_used",
                "due_before",
                "due_after",
                "due_used",
                "due_limit",
            )
        },
    )

    return JSONResponse(
        {
            "success": True,
            "order_id": order_id,
            "user_id": uid,
            "currency": currency,
            "payment_method": payment,
            "total_cost": total_cost,
            "total_qty": total_qty,
            "balance_after": deduct_res["balance_after"],
            "due_after": deduct_res["due_after"],
            "products": response_codes,
            "timestamp": _now_iso(),
        }
    )


@router.post("/order/shell")
async def api_order_shell(
    request: Request,
    x_api_key: str = Header(default="", alias="X-API-Key"),
):
    """Order Shell products via API."""
    auth = await _validate_api_key(x_api_key)
    if not auth:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")

    uid = auth["user_id"]
    user_doc = auth["user_doc"]

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    orders = body.get("orders", {})
    currency = (body.get("currency", "bdt") or "bdt").lower().strip()
    use_baki = bool(body.get("use_baki", False))

    if not orders or not isinstance(orders, dict):
        raise HTTPException(status_code=400, detail="No orders specified")
    if currency not in ("bdt", "usdt"):
        raise HTTPException(status_code=400, detail="currency must be 'bdt' or 'usdt'")

    db_orders: Dict[str, int] = {}
    invalid: List[str] = []
    for prod, qty in orders.items():
        key = prod.lower().rstrip("sgshell").rstrip("indo").rstrip("my") if prod.lower() not in SHELL_DB_MAPPING else prod.lower()
        db_name = SHELL_DB_MAPPING.get(prod.lower()) or SHELL_DB_MAPPING.get(key)
        if not db_name and prod in SHELL_DB_MAPPING.values():
            db_name = prod
        if not db_name:
            invalid.append(prod)
        else:
            db_orders[db_name] = int(qty)

    if invalid:
        raise HTTPException(status_code=400, detail=f"Invalid shell products: {', '.join(invalid)}")

    failures = await _check_stock(db_orders)
    if failures:
        return JSONResponse(
            {"success": False, "error": "insufficient_stock", "details": failures},
            status_code=409,
        )

    total_cost, per_unit = await _calc_prices(uid, db_orders, currency)
    if total_cost < 0:
        raise HTTPException(status_code=400, detail="Price not set for one or more products")

    order_id = f"api_shell_{int(time.time())}_{uid}"
    deduct_res = await _deduct(uid, total_cost, allow_due=use_baki)
    if not deduct_res.get("success"):
        raise HTTPException(status_code=402, detail=deduct_res)

    reserved: Dict[str, List[str]] = {}
    for pname, qty in db_orders.items():
        ok, codes, err = await get_voucher_code_atomic(pname, quantity=qty)
        if not ok:
            for prev_name, prev_codes in reserved.items():
                await asyncio.to_thread(db.add_product_codes, prev_name, prev_codes)
            await _refund(uid, deduct_res["balance_used"], deduct_res["due_used"])
            raise HTTPException(status_code=409, detail=f"Stock reservation failed: {err}")
        reserved[pname] = codes

    response_codes = {
        pname: {
            "codes": codes,
            "qty": len(codes),
            "unit_price": per_unit[pname],
            "subtotal": round(per_unit[pname] * len(codes), 6),
        }
        for pname, codes in reserved.items()
    }

    return JSONResponse(
        {
            "success": True,
            "order_id": order_id,
            "currency": currency,
            "total_cost": total_cost,
            "products": response_codes,
            "timestamp": _now_iso(),
        }
    )


@router.post("/order/topup")
async def api_order_topup(
    request: Request,
    x_api_key: str = Header(default="", alias="X-API-Key"),
):
    """Topup order via API — instant response + async processing."""
    auth = await _validate_api_key(x_api_key)
    if not auth:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")

    uid = auth["user_id"]
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    player_id = str(body.get("player_id", "")).strip()
    package = str(body.get("package", "")).strip().lower()
    use_baki = bool(body.get("use_baki", False))
    callback_url = str(body.get("callback_url", "") or "").strip()

    if not player_id.isdigit() or len(player_id) < 5:
        raise HTTPException(status_code=400, detail="player_id must be 5+ digits")
    if package not in TP_PRODUCT_MAPPING:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid package. Available: {sorted(TP_PRODUCT_MAPPING.keys())}",
        )

    product_info = TP_PRODUCT_MAPPING[package]
    db_name = product_info["db_name"]
    total_cost, _ = await _calc_prices(uid, {db_name: 1}, "bdt")
    if total_cost < 0:
        raise HTTPException(status_code=400, detail=f"No price configured for {db_name}")

    deduct_res = await _deduct(uid, total_cost, allow_due=use_baki)
    if not deduct_res.get("success"):
        raise HTTPException(status_code=402, detail=deduct_res)

    order_id = f"api_topup_{int(time.time())}_{uid}"
    await db.add_transaction(
        trxid=order_id,
        amount=total_cost,
        gateway="TopUp_API",
        subtype=package,
        user_id=uid,
        status="pending",
        from_balance=deduct_res["balance_used"],
        from_due=deduct_res["due_used"],
        currency="bdt",
        player_id=player_id,
    )

    asyncio.create_task(
        _process_topup_async(
            order_id=order_id,
            uid=uid,
            player_id=player_id,
            package=package,
            product_info=product_info,
            total=total_cost,
            deduct_res=deduct_res,
            callback_url=callback_url,
        )
    )

    return JSONResponse(
        {
            "success": True,
            "order_id": order_id,
            "status": "processing",
            "player_id": player_id,
            "package": package,
            "total_cost": total_cost,
            "timestamp": _now_iso(),
        }
    )


async def _process_topup_async(
    *,
    order_id: str,
    uid: str,
    player_id: str,
    package: str,
    product_info: dict,
    total: float,
    deduct_res: dict,
    callback_url: str,
) -> None:
    start = time.time()
    api_status = "failed"
    player_name = "Unknown"
    fail_reason = ""
    voucher_code: Optional[str] = None

    try:
        if product_info["code_type"] == "voucher":
            ok, codes, err = await get_voucher_code_atomic(product_info["api_code"], quantity=1)
            if not ok:
                fail_reason = err
                await _refund(uid, deduct_res["balance_used"], deduct_res["due_used"])
            else:
                voucher_code = codes[0]
                ok_api, resp, pname = await call_topup_api_sync(
                    order_id, player_id, product_info, voucher_code
                )
                player_name = pname
                if ok_api:
                    api_status = "success"
                else:
                    fail_reason = str(resp.get("error", "Topup failed"))
                    if resp.get("should_refund"):
                        await _refund(uid, deduct_res["balance_used"], deduct_res["due_used"])
        else:
            ok_api, resp, pname = await call_topup_api_sync(order_id, player_id, product_info, None)
            player_name = pname
            if ok_api:
                api_status = "success"
            else:
                fail_reason = str(resp.get("error", "Topup failed"))
                if resp.get("should_refund"):
                    await _refund(uid, deduct_res["balance_used"], deduct_res["due_used"])

        await db.update_transaction(
            order_id,
            status=api_status,
            player=player_name,
            charged=total if api_status == "success" else 0.0,
        )

        if callback_url:
            payload = {
                "order_id": order_id,
                "status": api_status,
                "player_id": player_id,
                "player_name": player_name,
                "package": package,
                "total_cost": total,
                "fail_reason": fail_reason if api_status != "success" else None,
                "timestamp": _now_iso(),
                "processing_time_sec": round(time.time() - start, 2),
            }
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    await client.post(callback_url, json=payload)
            except Exception as exc:
                logger.warning("API callback failed for %s: %s", order_id, exc)
    except Exception as exc:
        logger.error("Async topup error order=%s: %s", order_id, exc, exc_info=True)
        await _refund(uid, deduct_res["balance_used"], deduct_res["due_used"])


@router.get("/order/status/{order_id}")
async def api_order_status(
    order_id: str,
    x_api_key: str = Header(default="", alias="X-API-Key"),
):
    auth = await _validate_api_key(x_api_key)
    if not auth:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")

    tx = await db.get_transaction(order_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Order not found")
    if tx.get("user_id") != auth["user_id"]:
        raise HTTPException(status_code=403, detail="Not your order")

    return JSONResponse(tx)


@router.get("/balance")
async def api_balance(x_api_key: str = Header(default="", alias="X-API-Key")):
    auth = await _validate_api_key(x_api_key)
    if not auth:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")

    user_doc = auth["user_doc"]
    return JSONResponse(
        {
            "user_id": auth["user_id"],
            "name": user_doc.get("name", ""),
            "balance_bdt": round(float(user_doc.get("balance", 0)), 2),
            "due_balance_bdt": round(float(user_doc.get("due_balance", 0)), 2),
            "due_limit_bdt": round(float(user_doc.get("due_limit", 0)), 2),
            "timestamp": _now_iso(),
        }
    )


@router.get("/products")
async def api_products(
    x_api_key: str = Header(default="", alias="X-API-Key"),
    currency: str = "bdt",
):
    auth = await _validate_api_key(x_api_key)
    if not auth:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")

    uid = auth["user_id"]
    currency = currency.lower().strip()
    if currency not in ("bdt", "usdt"):
        currency = "bdt"

    all_products = await db.get_all_products()
    user_prices = await db.get_prices_for_user(
        uid, [p["product_name"] for p in all_products], currency=currency
    )
    products = [
        {
            "name": p["product_name"],
            "price": user_prices.get(p["product_name"], {}).get(f"{currency}_price"),
            "currency": currency,
            "stock": len(p.get("codes", [])),
        }
        for p in all_products
    ]
    return JSONResponse({"products": products, "timestamp": _now_iso()})


@router.post("/webhook/topup")
async def api_webhook_topup(request: Request):
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    order_id = data.get("orderid") or data.get("order_id") or data.get("orderId")
    if not order_id:
        raise HTTPException(status_code=400, detail="Missing order_id")

    status = str(data.get("status", "updated"))
    await db.update_transaction(str(order_id), status=status)
    return JSONResponse({"ok": True, "order_id": order_id})
