"""
Database package exporting synchronous SQLite operations and async wrappers
for FastAPI endpoints and async command handlers.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional, Union

from database.sqlite_db import (
    add_balance,
    add_delivery_sync,
    add_due,
    add_due_history_sync,
    add_due_limit,
    add_due_users,
    add_invoice_ids,
    add_product_codes,
    add_product_codes_detailed,
    add_regular_users,
    add_transaction_sync,
    batch_create_products,
    batch_create_users,
    batch_delete_products,
    batch_delete_users,
    batch_set_user_product_prices,
    check_health,
    clear_all_due_users,
    clear_all_regular_users,
    clear_all_user_product_prices,
    close_all_connections,
    count_due_users,
    count_invoice_ids,
    count_products,
    count_regular_users,
    count_user_custom_prices,
    count_users,
    create_product,
    create_user,
    delete_all_codes,
    delete_all_invoice_ids,
    delete_codes_by_ids,
    delete_invoice_id,
    delete_multiple_codes,
    delete_multiple_invoice_ids,
    delete_product,
    delete_product_code,
    delete_user,
    delete_user_latest_invoice,
    ensure_unique_active_code_index,
    execute_query,
    finalize_reserved_codes,
    get_activity_logs,
    get_all_products,
    get_all_settings,
    get_all_user_product_prices,
    get_all_users,
    get_api_metrics,
    get_balance,
    get_code_count,
    get_connection,
    get_dashboard_stats,
    get_db,
    get_db_path,
    get_due,
    get_due_limit,
    get_due_users,
    get_effective_price,
    get_invoice_ids,
    get_product,
    get_product_codes,
    get_products_out_of_stock,
    get_products_with_codes,
    get_regular_users,
    get_setting,
    get_transaction_sync,
    get_user as get_user_sync,
    get_user_latest_invoice,
    get_user_product_price,
    get_users_by_status,
    get_users_with_custom_pricing,
    get_users_with_due,
    has_custom_price,
    init_database,
    invoice_id_exists,
    is_due_user,
    is_regular_user,
    kv_delete_sync,
    kv_get_sync,
    kv_scan_sync,
    kv_set_sync,
    normalize_voucher_code,
    pop_product_code,
    product_exists as product_exists_sync,
    record_activity,
    record_api_metric,
    release_reserved_codes,
    remove_due_user,
    remove_multiple_due_users,
    remove_multiple_regular_users,
    remove_multiple_user_product_prices,
    remove_regular_user,
    remove_user_product_price as remove_user_product_price_sync,
    reserve_and_deliver_codes,
    reset_api_metrics,
    search_transactions,
    search_users,
    set_balance,
    set_due,
    set_due_limit,
    set_setting,
    set_user_latest_invoice,
    set_user_product_price as set_user_product_price_sync,
    update_product as update_product_sync,
    update_transaction_sync,
    update_user as update_user_sync,
    user_exists,
)


# ── Async compatibility wrappers (used by apikey.py, ratemanage.py, api_routes.py) ──

async def kv_get(key: str, default: Any = None) -> Any:
    return await asyncio.to_thread(kv_get_sync, key, default)


async def kv_set(key: str, value: Any) -> bool:
    return await asyncio.to_thread(kv_set_sync, key, value)


async def kv_delete(key: str) -> bool:
    return await asyncio.to_thread(kv_delete_sync, key)


async def kv_scan(prefix: str) -> Dict[str, Any]:
    return await asyncio.to_thread(kv_scan_sync, prefix)


async def get_user(user_id: Union[int, str]) -> Optional[Dict[str, Any]]:
    return await asyncio.to_thread(get_user_sync, user_id)


async def update_user(user_id: Union[int, str], **updates) -> bool:
    return await asyncio.to_thread(update_user_sync, user_id, **updates)


async def get_all_products(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from database.sqlite_db import get_all_products as _sync_get_all_products
    return await asyncio.to_thread(_sync_get_all_products, limit)


async def get_product(product_name: str) -> Optional[Dict[str, Any]]:
    from database.sqlite_db import get_product as _sync_get_product
    return await asyncio.to_thread(_sync_get_product, product_name)


async def product_exists(product_name: str) -> bool:
    return await asyncio.to_thread(product_exists_sync, product_name)


async def update_product(
    product_name: str,
    price: Optional[float] = None,
    *,
    bdt_price: Optional[float] = None,
    usdt_price: Optional[float] = None,
    **updates,
) -> bool:
    return await asyncio.to_thread(
        update_product_sync,
        product_name,
        price,
        bdt_price=bdt_price,
        usdt_price=usdt_price,
        **updates,
    )


async def set_user_product_price(
    user_id: Union[int, str],
    product_name: str,
    price: Optional[float] = None,
    *,
    bdt_price: Optional[float] = None,
    usdt_price: Optional[float] = None,
) -> bool:
    return await asyncio.to_thread(
        set_user_product_price_sync,
        user_id,
        product_name,
        price,
        bdt_price=bdt_price,
        usdt_price=usdt_price,
    )


async def remove_user_product_price(user_id: Union[int, str], product_name: str) -> bool:
    return await asyncio.to_thread(remove_user_product_price_sync, user_id, product_name)


async def clear_user_product_prices(user_id: Union[int, str]) -> bool:
    return await asyncio.to_thread(clear_all_user_product_prices, user_id)


async def get_prices_for_user(
    user_id: Union[int, str],
    product_names: List[str],
    currency: str = "bdt",
) -> Dict[str, Dict[str, Optional[float]]]:
    def _compute() -> Dict[str, Dict[str, Optional[float]]]:
        user_doc = get_user_sync(user_id) or {}
        detail = user_doc.get("product_prices_detail", {})
        out: Dict[str, Dict[str, Optional[float]]] = {}
        for pname in product_names:
            prod = get_product_sync(pname)
            custom = detail.get(pname, {})
            if currency == "usdt":
                val = custom.get("usdt_price")
                if val is None and prod:
                    val = prod.get("usdt_price")
                out[pname] = {"usdt_price": val}
            else:
                val = custom.get("bdt_price")
                if val is None and prod:
                    val = prod.get("price")
                out[pname] = {"bdt_price": val}
        return out

    from database.sqlite_db import get_product as get_product_sync
    return await asyncio.to_thread(_compute)


async def add_transaction(**kwargs) -> bool:
    return await asyncio.to_thread(add_transaction_sync, **kwargs)


async def get_transaction(trxid: str) -> Optional[Dict[str, Any]]:
    return await asyncio.to_thread(get_transaction_sync, trxid)


async def update_transaction(trxid: str, **updates) -> bool:
    return await asyncio.to_thread(update_transaction_sync, trxid, **updates)


async def add_delivery(**kwargs) -> bool:
    return await asyncio.to_thread(add_delivery_sync, **kwargs)


async def add_due_history(user_id: Union[int, str], product_name: str, qty: int = 1) -> bool:
    return await asyncio.to_thread(add_due_history_sync, user_id, product_name, qty)
