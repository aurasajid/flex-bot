"""
Catalog, Category, Product Command Mapping & Customer Reply Template Manager.

Seeds default categories and the 9 required voucher prefix -> product bindings
idempotently without overwriting existing user prices or voucher stock.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from config.settings import get_settings
from database.sqlite_db import (
    _get_current_timestamp,
    create_product,
    execute_query,
    get_product,
    product_exists,
    record_activity,
)

logger = logging.getLogger("UCBot.catalog")

DEFAULT_CATEGORIES = [
    {
        "name": "Unipin Voucher",
        "description": "Free Fire Unipin UC and Diamond voucher packages",
        "icon": "UC",
        "heading": "Unipin Voucher - Price List",
        "display_order": 1,
    },
    {
        "name": "Level Up Pass",
        "description": "Level Up Pass and special progression packages",
        "icon": "LV",
        "heading": "Level Up Pass",
        "display_order": 2,
    },
]

# Exact 9 default voucher prefix -> product bindings required by spec
DEFAULT_PRODUCT_BINDINGS: List[Dict[str, Any]] = [
    {
        "product_name": "20UC",
        "display_name": "25 Diamond / 20 UC",
        "voucher_prefixes": "BDMB-T-S / UPBD-Q-S",
        "normal_price": 19.0,
        "special_price": 18.0,
        "delivery_prefix": "uc",
        "delivery_package": "20",
        "topup_prefix": "tp",
        "topup_package": "20",
        "code_alias": "25d",
        "display_order": 1,
    },
    {
        "product_name": "36UC",
        "display_name": "50 Diamond / 36 UC",
        "voucher_prefixes": "BDMB-U-S / UPBD-R-S",
        "normal_price": 34.0,
        "special_price": 32.0,
        "delivery_prefix": "uc",
        "delivery_package": "36",
        "topup_prefix": "tp",
        "topup_package": "36",
        "code_alias": "50d",
        "display_order": 2,
    },
    {
        "product_name": "80UC",
        "display_name": "115 Diamond / 80 UC",
        "voucher_prefixes": "BDMB-J-S / UPBD-G-S",
        "normal_price": 74.0,
        "special_price": 70.0,
        "delivery_prefix": "uc",
        "delivery_package": "80",
        "topup_prefix": "tp",
        "topup_package": "80",
        "code_alias": "115d",
        "display_order": 3,
    },
    {
        "product_name": "160UC",
        "display_name": "240 Diamond / 160 UC",
        "voucher_prefixes": "BDMB-I-S / UPBD-F-S",
        "normal_price": 150.0,
        "special_price": 145.0,
        "delivery_prefix": "uc",
        "delivery_package": "160",
        "topup_prefix": "tp",
        "topup_package": "160",
        "code_alias": "240d",
        "display_order": 4,
    },
    {
        "product_name": "161UC",
        "display_name": "Weekly Membership / 161 UC",
        "voucher_prefixes": "BDMB-Q-S / UPBD-N-S",
        "normal_price": 148.0,
        "special_price": 140.0,
        "delivery_prefix": "uc",
        "delivery_package": "161",
        "topup_prefix": "tp",
        "topup_package": "161",
        "code_alias": "weekly",
        "display_order": 5,
    },
    {
        "product_name": "405UC",
        "display_name": "610 Diamond / 405 UC",
        "voucher_prefixes": "BDMB-K-S / UPBD-H-S",
        "normal_price": 372.0,
        "special_price": 365.0,
        "delivery_prefix": "uc",
        "delivery_package": "405",
        "topup_prefix": "tp",
        "topup_package": "405",
        "code_alias": "610d",
        "display_order": 6,
    },
    {
        "product_name": "800UC",
        "display_name": "Monthly Membership / 800 UC",
        "voucher_prefixes": "BDMB-S-S / UPBD-P-S",
        "normal_price": 733.0,
        "special_price": 720.0,
        "delivery_prefix": "uc",
        "delivery_package": "800",
        "topup_prefix": "tp",
        "topup_package": "800",
        "code_alias": "monthly",
        "display_order": 7,
    },
    {
        "product_name": "810UC",
        "display_name": "1240 Diamond / 810 UC",
        "voucher_prefixes": "BDMB-L-S / UPBD-I-S",
        "normal_price": 743.0,
        "special_price": 730.0,
        "delivery_prefix": "uc",
        "delivery_package": "810",
        "topup_prefix": "tp",
        "topup_package": "810",
        "code_alias": "1240d",
        "display_order": 8,
    },
    {
        "product_name": "1625UC",
        "display_name": "2530 Diamond / 1625 UC",
        "voucher_prefixes": "BDMB-M-S / UPBD-J-S",
        "normal_price": 1490.0,
        "special_price": 1475.0,
        "delivery_prefix": "uc",
        "delivery_package": "1625",
        "topup_prefix": "tp",
        "topup_package": "1625",
        "code_alias": "2530d",
        "display_order": 9,
    },
]


def seed_default_catalog() -> None:
    """Idempotently seed default categories and 9 default product/voucher bindings."""
    ts = _get_current_timestamp()
    for cat in DEFAULT_CATEGORIES:
        existing = execute_query(
            "SELECT id FROM product_categories WHERE name = ?",
            (cat["name"],),
            fetch_one=True,
        )
        if not existing:
            execute_query(
                """
                INSERT INTO product_categories (name, description, icon, heading, display_order, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (cat["name"], cat["description"], cat["icon"], cat["heading"], cat["display_order"], ts, ts),
            )

    unipin_cat = execute_query("SELECT id FROM product_categories WHERE name = ?", ("Unipin Voucher",), fetch_one=True)
    default_cat_id = int(unipin_cat["id"]) if unipin_cat else None

    for idx, item in enumerate(DEFAULT_PRODUCT_BINDINGS, start=1):
        pname = item["product_name"]
        default_pid = str(100 + idx)
        if not product_exists(pname):
            create_product(pname, float(item["normal_price"]), 0.0)

        meta = execute_query(
            "SELECT product_name, product_id FROM product_catalog_meta WHERE product_name = ?",
            (pname,),
            fetch_one=True,
        )
        if not meta:
            prod_row = get_product(pname) or {}
            live_price = float(prod_row.get("price", item["normal_price"]))
            execute_query(
                """
                INSERT INTO product_catalog_meta (
                    product_name, product_id, display_name, category_id, product_type, code_alias,
                    voucher_prefixes, normal_price, special_price,
                    delivery_prefix, delivery_package, topup_prefix, topup_package,
                    is_active, display_order, updated_at
                ) VALUES (?, ?, ?, ?, 'voucher', ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    pname,
                    default_pid,
                    item["display_name"],
                    default_cat_id,
                    item["code_alias"],
                    item["voucher_prefixes"],
                    live_price,
                    item["special_price"],
                    item["delivery_prefix"],
                    item["delivery_package"],
                    item["topup_prefix"],
                    item["topup_package"],
                    item["display_order"],
                    ts,
                ),
            )
        elif not str(meta.get("product_id") or "").strip():
            execute_query(
                "UPDATE product_catalog_meta SET product_id = ?, updated_at = ? WHERE product_name = ?",
                (default_pid, ts, pname),
            )

    # Ensure every other existing product in `products` also has a permanent unique product_id
    all_prods = execute_query("SELECT product_name, price FROM products ORDER BY LOWER(product_name) ASC", (), fetch_all=True)
    used_ids = {
        str(r["product_id"]).strip()
        for r in execute_query("SELECT product_id FROM product_catalog_meta WHERE product_id != ''", (), fetch_all=True)
    }
    next_id = 200
    for pr in all_prods:
        pname = pr["product_name"]
        meta = execute_query("SELECT product_name, product_id FROM product_catalog_meta WHERE product_name = ?", (pname,), fetch_one=True)
        if meta and str(meta.get("product_id") or "").strip():
            continue
        while str(next_id) in used_ids:
            next_id += 1
        pid = str(next_id)
        used_ids.add(pid)
        if meta:
            execute_query("UPDATE product_catalog_meta SET product_id = ?, updated_at = ? WHERE product_name = ?", (pid, ts, pname))
        else:
            execute_query(
                """
                INSERT INTO product_catalog_meta (product_name, product_id, display_name, normal_price, is_active, updated_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (pname, pid, pname, float(pr.get("price") or 0.0), ts),
            )


# ═══════════════════════════════════════════════════════════
#                  CATEGORY MANAGEMENT
# ═══════════════════════════════════════════════════════════

def list_categories() -> List[Dict[str, Any]]:
    seed_default_catalog()
    rows = execute_query(
        """
        SELECT c.*, (SELECT COUNT(*) FROM product_catalog_meta m WHERE m.category_id = c.id) AS product_count
        FROM product_categories c
        ORDER BY LOWER(c.name) ASC
        """,
        (),
        fetch_all=True,
    )
    for r in rows:
        r["is_active"] = bool(r.get("is_active", 1))
    return rows


def save_category(
    *,
    category_id: Optional[int] = None,
    name: str,
    description: str = "",
    icon: str = "",
    heading: str = "",
    display_order: int = 0,
    is_active: bool = True,
    operator: str = "admin",
) -> Dict[str, Any]:
    clean_name = str(name or "").strip()
    if not clean_name:
        return {"ok": False, "error": "Category name is required."}
    ts = _get_current_timestamp()
    if category_id:
        execute_query(
            """
            UPDATE product_categories
            SET name = ?, description = ?, icon = ?, heading = ?, display_order = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (clean_name, description.strip(), icon.strip(), heading.strip() or clean_name, int(display_order), 1 if is_active else 0, ts, int(category_id)),
        )
        record_activity(operator, "category_updated", clean_name)
    else:
        exists = execute_query("SELECT id FROM product_categories WHERE name = ?", (clean_name,), fetch_one=True)
        if exists:
            return {"ok": False, "error": f"Category '{clean_name}' already exists."}
        execute_query(
            """
            INSERT INTO product_categories (name, description, icon, heading, display_order, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (clean_name, description.strip(), icon.strip(), heading.strip() or clean_name, int(display_order), 1 if is_active else 0, ts, ts),
        )
        record_activity(operator, "category_created", clean_name)
    return {"ok": True, "categories": list_categories()}


def delete_category(category_id: int, *, delete_products: bool = False, operator: str = "admin") -> Dict[str, Any]:
    cat = execute_query("SELECT * FROM product_categories WHERE id = ?", (int(category_id),), fetch_one=True)
    if not cat:
        return {"ok": False, "error": "Category not found."}
    if delete_products:
        rows = execute_query("SELECT product_name FROM product_catalog_meta WHERE category_id = ?", (int(category_id),), fetch_all=True)
        for r in rows:
            execute_query("DELETE FROM products WHERE product_name = ?", (r["product_name"],))
            execute_query("DELETE FROM product_catalog_meta WHERE product_name = ?", (r["product_name"],))
    else:
        execute_query("UPDATE product_catalog_meta SET category_id = NULL WHERE category_id = ?", (int(category_id),))
    execute_query("DELETE FROM product_categories WHERE id = ?", (int(category_id),))
    record_activity(operator, "category_deleted", cat["name"], f"delete_products={delete_products}")
    return {"ok": True, "categories": list_categories()}


# ═══════════════════════════════════════════════════════════
#        EXTENDED PRODUCTS & COMMAND MAPPINGS
# ═══════════════════════════════════════════════════════════

def list_catalog_products() -> List[Dict[str, Any]]:
    seed_default_catalog()
    prefix = get_settings().command_prefix or "."
    rows = execute_query(
        """
        SELECT
            p.product_name,
            p.price AS db_price,
            p.usdt_price,
            COALESCE(NULLIF(m.product_id, ''), '') AS product_id,
            m.display_name,
            m.category_id,
            c.name AS category_name,
            m.product_type,
            m.code_alias,
            m.voucher_prefixes,
            COALESCE(m.normal_price, p.price) AS normal_price,
            m.special_price,
            COALESCE(m.delivery_prefix, 'uc') AS delivery_prefix,
            COALESCE(m.delivery_package, '') AS delivery_package,
            COALESCE(m.topup_prefix, 'tp') AS topup_prefix,
            COALESCE(m.topup_package, '') AS topup_package,
            COALESCE(m.is_active, 1) AS is_active,
            COALESCE(m.display_order, 999) AS display_order,
            (SELECT COUNT(*) FROM product_codes pc WHERE pc.product_name = p.product_name AND pc.status = 'available') AS stock_count
        FROM products p
        LEFT JOIN product_catalog_meta m ON m.product_name = p.product_name
        LEFT JOIN product_categories c ON c.id = m.category_id
        ORDER BY LOWER(COALESCE(NULLIF(m.display_name, ''), p.product_name)) ASC
        """,
        (),
        fetch_all=True,
    )
    for r in rows:
        r["is_active"] = bool(r.get("is_active", 1))
        r["display_name"] = r.get("display_name") or r["product_name"]
        dp = r.get("delivery_prefix") or "uc"
        dpkg = r.get("delivery_package") or r.get("code_alias") or r["product_name"]
        tp = r.get("topup_prefix") or "tp"
        tpkg = r.get("topup_package") or dpkg
        r["delivery_preview"] = f"{prefix}{dp} {dpkg}"
        r["topup_preview"] = f"{prefix}{tp} {{uid}} {tpkg}"
    return rows


def upsert_catalog_product(payload: Dict[str, Any], operator: str = "admin") -> Dict[str, Any]:
    pname = str(payload.get("product_name") or "").strip()
    if not pname:
        return {"ok": False, "error": "Product Name is required."}

    try:
        normal_price = float(payload.get("normal_price", payload.get("price", 0)))
    except (TypeError, ValueError):
        return {"ok": False, "error": "Invalid Normal Price."}
    if normal_price < 0:
        return {"ok": False, "error": "Price cannot be negative."}

    sp_raw = payload.get("special_price")
    special_price: Optional[float] = None
    if sp_raw is not None and str(sp_raw).strip() != "":
        try:
            special_price = float(sp_raw)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Invalid Special Price."}
        if special_price < 0:
            return {"ok": False, "error": "Special Price cannot be negative."}

    delivery_prefix = str(payload.get("delivery_prefix") or "uc").strip().lower() or "uc"
    delivery_package = str(payload.get("delivery_package") or "").strip()
    topup_prefix = str(payload.get("topup_prefix") or "tp").strip().lower() or "tp"
    topup_package = str(payload.get("topup_package") or "").strip()

    # Conflict detection on delivery & top-up command mappings
    if delivery_package:
        conflict = execute_query(
            """
            SELECT product_name FROM product_catalog_meta
            WHERE LOWER(delivery_prefix) = ? AND LOWER(delivery_package) = ? AND product_name != ?
            """,
            (delivery_prefix, delivery_package.lower(), pname),
            fetch_one=True,
        )
        if conflict:
            return {"ok": False, "error": f"Delivery command '{delivery_prefix} {delivery_package}' conflicts with product '{conflict['product_name']}'."}

    if topup_package:
        conflict = execute_query(
            """
            SELECT product_name FROM product_catalog_meta
            WHERE LOWER(topup_prefix) = ? AND LOWER(topup_package) = ? AND product_name != ?
            """,
            (topup_prefix, topup_package.lower(), pname),
            fetch_one=True,
        )
        if conflict:
            return {"ok": False, "error": f"Top-up command '{topup_prefix} {{uid}} {topup_package}' conflicts with product '{conflict['product_name']}'."}

    ts = _get_current_timestamp()
    if not product_exists(pname):
        create_product(pname, normal_price, float(payload.get("usdt_price", 0.0) or 0.0))
    else:
        execute_query("UPDATE products SET price = ?, updated_at = ? WHERE product_name = ?", (normal_price, ts, pname))

    cat_id = payload.get("category_id")
    cat_id_val = int(cat_id) if (cat_id is not None and str(cat_id).strip() != "") else None

    # Permanent editable product_id validation (unique across all products)
    raw_pid = str(payload.get("product_id") or "").strip()
    if raw_pid:
        pid_conflict = execute_query(
            "SELECT product_name FROM product_catalog_meta WHERE product_id = ? AND product_name != ?",
            (raw_pid, pname),
            fetch_one=True,
        )
        if pid_conflict:
            return {"ok": False, "error": f"Product ID '{raw_pid}' is already assigned to '{pid_conflict['product_name']}'."}
    else:
        existing_pid_row = execute_query(
            "SELECT product_id FROM product_catalog_meta WHERE product_name = ?",
            (pname,),
            fetch_one=True,
        )
        if existing_pid_row and str(existing_pid_row.get("product_id") or "").strip():
            raw_pid = str(existing_pid_row["product_id"]).strip()
        else:
            used_ids = {
                str(r["product_id"]).strip()
                for r in execute_query("SELECT product_id FROM product_catalog_meta WHERE product_id != ''", (), fetch_all=True)
            }
            nxt = 200
            while str(nxt) in used_ids:
                nxt += 1
            raw_pid = str(nxt)

    existing_meta = execute_query("SELECT product_name FROM product_catalog_meta WHERE product_name = ?", (pname,), fetch_one=True)
    vals = (
        raw_pid,
        str(payload.get("display_name") or pname).strip(),
        cat_id_val,
        str(payload.get("product_type") or "voucher").strip(),
        str(payload.get("code_alias") or "").strip(),
        str(payload.get("voucher_prefixes") or "").strip(),
        normal_price,
        special_price,
        delivery_prefix,
        delivery_package,
        topup_prefix,
        topup_package,
        1 if payload.get("is_active", True) else 0,
        int(payload.get("display_order", 0) or 0),
        ts,
    )
    if existing_meta:
        execute_query(
            """
            UPDATE product_catalog_meta SET
                product_id=?, display_name=?, category_id=?, product_type=?, code_alias=?, voucher_prefixes=?,
                normal_price=?, special_price=?, delivery_prefix=?, delivery_package=?,
                topup_prefix=?, topup_package=?, is_active=?, display_order=?, updated_at=?
            WHERE product_name=?
            """,
            (*vals, pname),
        )
    else:
        execute_query(
            """
            INSERT INTO product_catalog_meta (
                product_name, product_id, display_name, category_id, product_type, code_alias, voucher_prefixes,
                normal_price, special_price, delivery_prefix, delivery_package,
                topup_prefix, topup_package, is_active, display_order, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (pname, *vals),
        )

    record_activity(operator, "catalog_product_saved", pname, f"id={raw_pid} normal={normal_price} special={special_price}")
    return {"ok": True, "products": list_catalog_products()}


def get_unipin_voucher_summary(search: str = "", status: str = "all") -> List[Dict[str, Any]]:
    """Return grouped Unipin voucher summary per package matching the clean overview table."""
    seed_default_catalog()
    rows = execute_query(
        """
        SELECT
            COALESCE(NULLIF(m.product_id, ''), '-') AS product_id,
            p.product_name,
            COALESCE(NULLIF(m.display_name, ''), p.product_name) AS display_name,
            COUNT(pc.id) AS total_voucher,
            SUM(CASE WHEN pc.status IN ('delivered', 'used') THEN 1 ELSE 0 END) AS delivered_count,
            SUM(CASE WHEN pc.status = 'available' THEN 1 ELSE 0 END) AS available_count
        FROM products p
        LEFT JOIN product_catalog_meta m ON m.product_name = p.product_name
        LEFT JOIN product_codes pc ON pc.product_name = p.product_name
        WHERE LOWER(p.product_name) LIKE '%uc%' OR LOWER(p.product_name) LIKE '%diamond%'
        GROUP BY p.product_name
        ORDER BY LOWER(p.product_name) ASC
        """,
        (),
        fetch_all=True,
    )
    q = search.strip().lower()
    st_filter = status.strip().lower()
    out: List[Dict[str, Any]] = []
    for r in rows:
        avail = int(r.get("available_count") or 0)
        deliv = int(r.get("delivered_count") or 0)
        total = int(r.get("total_voucher") or 0)
        row_status = "available" if avail > 0 else ("delivered" if deliv > 0 else "empty")
        if q and q not in str(r["product_name"]).lower() and q not in str(r["product_id"]).lower() and q not in str(r["display_name"]).lower():
            continue
        if st_filter != "all" and st_filter != row_status:
            continue
        out.append({
            "product_id": r["product_id"],
            "product_name": r["product_name"],
            "display_name": r["display_name"],
            "total_voucher": total,
            "delivered_count": deliv,
            "available_count": avail,
            "status": row_status,
        })
    return out


RATE_FORMAT_SETTING_KEY = "rate_format_config"

DEFAULT_RATE_FORMAT: Dict[str, Any] = {
    "title": "Unipin Voucher - Price List",
    "uc_spaces_2": 4,        # spaces after 2-digit UC (20, 36, 80) before 🆄🅲
    "uc_spaces_3": 2,        # spaces after 3-digit UC (160, 161, 405, 800, 810) before 🆄🅲
    "uc_spaces_4": 1,        # spaces after 4-digit UC (1625, 2000) before 🆄🅲
    "after_uc_spaces": 2,    # spaces after 🆄🅲 before ➪
    "after_arrow_spaces": 2, # spaces after ➪ before price
    "divider_length": 22,    # length of ─── divider
    "custom_row_spaces": {}, # {product_name: int extra/fewer spaces before arrow/badge}
}


def get_rate_format_config() -> Dict[str, Any]:
    from database.sqlite_db import get_setting
    saved = get_setting(RATE_FORMAT_SETTING_KEY, None)
    cfg = dict(DEFAULT_RATE_FORMAT)
    cfg["custom_row_spaces"] = {}
    if isinstance(saved, dict):
        if isinstance(saved.get("title"), str) and saved["title"].strip():
            cfg["title"] = saved["title"].strip()[:100]
        for k in ("uc_spaces_2", "uc_spaces_3", "uc_spaces_4", "after_uc_spaces", "after_arrow_spaces"):
            if k in saved:
                try:
                    cfg[k] = max(0, min(16, int(saved[k])))
                except (TypeError, ValueError):
                    pass
        if "divider_length" in saved:
            try:
                cfg["divider_length"] = max(4, min(40, int(saved["divider_length"])))
            except (TypeError, ValueError):
                pass
        crs = saved.get("custom_row_spaces")
        if isinstance(crs, dict):
            clean_crs: Dict[str, int] = {}
            for pname, val in crs.items():
                try:
                    iv = max(0, min(20, int(val)))
                    clean_crs[str(pname)] = iv
                except (TypeError, ValueError):
                    continue
            cfg["custom_row_spaces"] = clean_crs
    return cfg


def save_rate_format_config(payload: Dict[str, Any], operator: str = "admin") -> Dict[str, Any]:
    from database.sqlite_db import set_setting
    cur = get_rate_format_config()
    if "title" in payload and str(payload["title"]).strip():
        cur["title"] = str(payload["title"]).strip()[:100]
    for k in ("uc_spaces_2", "uc_spaces_3", "uc_spaces_4", "after_uc_spaces", "after_arrow_spaces"):
        if k in payload:
            try:
                cur[k] = max(0, min(16, int(payload[k])))
            except (TypeError, ValueError):
                pass
    if "divider_length" in payload:
        try:
            cur["divider_length"] = max(4, min(40, int(payload["divider_length"])))
        except (TypeError, ValueError):
            pass
    if isinstance(payload.get("custom_row_spaces"), dict):
        clean_crs: Dict[str, int] = {}
        for pname, val in payload["custom_row_spaces"].items():
            try:
                iv = max(0, min(20, int(val)))
                clean_crs[str(pname)] = iv
            except (TypeError, ValueError):
                continue
        cur["custom_row_spaces"] = clean_crs
    set_setting(RATE_FORMAT_SETTING_KEY, cur)
    record_activity(operator, "rate_format_updated", "rate_format", "Updated rate list spacing")
    return cur


def _fmt_price_num(val: Any) -> str:
    try:
        f = float(val)
        return f"{int(round(f)):,}" if abs(f - round(f)) < 0.005 else f"{f:,.2f}"
    except (TypeError, ValueError):
        return str(val)


def _uc_sort_key(item: Dict[str, Any]) -> tuple:
    import re
    m = re.match(r"^(\d+)", str(item.get("product_name") or ""))
    return (0, int(m.group(1)), str(item.get("product_name") or "").lower()) if m else (1, 0, str(item.get("display_name") or item.get("product_name") or "").lower())


def build_dynamic_rate_message(
    *,
    is_special_user: bool = False,
    custom_prices: Optional[Dict[str, float]] = None,
    html_mode: bool = False,
    format_override: Optional[Dict[str, Any]] = None,
) -> str:
    """Build dynamic `prefixrate` output styled with blockquote, UC badges, and configurable spacing."""
    import html as _html
    import re

    seed_default_catalog()
    custom_prices = custom_prices or {}
    fmt = get_rate_format_config()
    if isinstance(format_override, dict):
        merged = dict(fmt)
        for k in ("title", "uc_spaces_2", "uc_spaces_3", "uc_spaces_4", "after_uc_spaces", "after_arrow_spaces", "divider_length"):
            if k in format_override and format_override[k] is not None:
                merged[k] = format_override[k]
        if isinstance(format_override.get("custom_row_spaces"), dict):
            merged["custom_row_spaces"] = format_override["custom_row_spaces"]
        fmt = merged

    cats = [c for c in list_categories() if c.get("is_active")]
    prods = [p for p in list_catalog_products() if p.get("is_active")]

    by_cat: Dict[Optional[int], List[Dict[str, Any]]] = {}
    for p in prods:
        by_cat.setdefault(p.get("category_id"), []).append(p)

    # Put Unipin Voucher first if present
    cats.sort(key=lambda c: (0 if "unipin" in c["name"].lower() else 1, c["name"].lower()))

    body_lines: List[str] = []
    has_special = False
    sep = "─" * max(4, min(40, int(fmt.get("divider_length", 22))))
    after_uc_sp = " " * max(0, min(16, int(fmt.get("after_uc_spaces", 2))))
    after_arrow_sp = " " * max(0, min(16, int(fmt.get("after_arrow_spaces", 2))))
    crs = fmt.get("custom_row_spaces") if isinstance(fmt.get("custom_row_spaces"), dict) else {}

    def _uc_gap(pname: str, digits: int) -> str:
        if pname in crs:
            return " " * max(0, min(20, int(crs[pname])))
        if digits <= 2:
            return " " * max(0, min(16, int(fmt.get("uc_spaces_2", 4))))
        if digits == 3:
            return " " * max(0, min(16, int(fmt.get("uc_spaces_3", 2))))
        return " " * max(0, min(16, int(fmt.get("uc_spaces_4", 1))))

    def _label_gap(pname: str) -> str:
        if pname in crs:
            return " " * max(0, min(20, int(crs[pname])))
        return "  "

    def _resolve_price(item: Dict[str, Any]) -> tuple[float, str]:
        nonlocal has_special
        pname = item["product_name"]
        if pname in custom_prices:
            has_special = True
            return float(custom_prices[pname]), "⭐"
        if is_special_user and item.get("special_price") is not None:
            has_special = True
            return float(item["special_price"]), "⭐"
        return float(item.get("normal_price", item.get("db_price", 0)) or 0), ""

    for idx, c in enumerate(cats):
        items = by_cat.get(c["id"], [])
        if not items:
            continue
        is_unipin_cat = "unipin" in c["name"].lower()
        if is_unipin_cat:
            items = sorted(items, key=_uc_sort_key)
        else:
            items = sorted(items, key=lambda x: str(x.get("display_name") or x["product_name"]).lower())
            if body_lines:
                body_lines.append(sep)
            heading = str(c.get("heading") or c["name"])
            icon = str(c.get("icon") or "").strip()
            h_txt = f"{icon} {heading}".strip() if icon and icon.lower() not in {"uc", "lv"} else heading
            body_lines.append(_html.escape(h_txt) if html_mode else h_txt)
            body_lines.append(sep)

        for item in items:
            pname = str(item["product_name"])
            disp = str(item.get("display_name") or pname)
            price_val, mark = _resolve_price(item)
            p_str = _fmt_price_num(price_val) + mark

            uc_match = re.match(r"^(\d+)\s*UC$", pname, re.I)
            if is_unipin_cat and uc_match:
                amt = uc_match.group(1)
                gap = _uc_gap(pname, len(amt))
                body_lines.append(f"☞ {amt}{gap}🆄🅲{after_uc_sp}➪{after_arrow_sp}{p_str} BDT")
            else:
                label = _html.escape(disp) if html_mode else disp
                gap = _label_gap(pname)
                body_lines.append(f"☞ {label}{gap}➪{after_arrow_sp}{p_str} BDT")

    uncat = sorted(by_cat.get(None, []), key=lambda x: str(x.get("display_name") or x["product_name"]).lower())
    if uncat:
        if body_lines:
            body_lines.append(sep)
        body_lines.append("Other Products")
        body_lines.append(sep)
        for item in uncat:
            pname = str(item["product_name"])
            disp = str(item.get("display_name") or pname)
            price_val, mark = _resolve_price(item)
            p_str = _fmt_price_num(price_val) + mark
            label = _html.escape(disp) if html_mode else disp
            gap = _label_gap(pname)
            body_lines.append(f"☞ {label}{gap}➪{after_arrow_sp}{p_str} BDT")

    if has_special:
        body_lines.append("")
        body_lines.append("⭐ = Special Rate")

    inner = "\n".join(body_lines).strip()
    credit = get_settings().developer_credit
    title = str(fmt.get("title") or "Unipin Voucher - Price List")

    if html_mode:
        return (
            f"{_html.escape(title)}\n"
            f"<blockquote>{inner}</blockquote>\n"
            f"Powered by {_html.escape(credit)}"
        )
    return f"{title}\n\n{inner}\n\nPowered by {credit}"


def build_uc_to_diamond_message() -> str:
    """Build copyable code-block conversion table for `{prefix}uctodiamond` from catalog mappings."""
    import re
    seed_default_catalog()
    prods = [p for p in list_catalog_products() if p.get("is_active")]
    pairs: List[tuple[int, str]] = []
    for p in prods:
        pname = str(p.get("product_name") or "")
        disp = str(p.get("display_name") or "")
        m = re.match(r"^(\d+)\s*UC$", pname, re.I)
        if m and "/" in disp:
            uc_amt = int(m.group(1))
            left = disp.split("/", 1)[0].strip()
            pairs.append((uc_amt, f"{uc_amt} UC = {left}"))
    pairs.sort(key=lambda x: x[0])
    lines = [line for _, line in pairs] if pairs else [
        "20 UC = 25 Diamond",
        "36 UC = 50 Diamond",
        "80 UC = 115 Diamond",
        "160 UC = 240 Diamond",
        "161 UC = Weekly Membership",
        "405 UC = 610 Diamond",
        "800 UC = Monthly Membership",
        "810 UC = 1240 Diamond",
        "1625 UC = 2530 Diamond",
    ]
    return "```\n" + "\n".join(lines) + "\n```"


# ═══════════════════════════════════════════════════════════
#          READY-TO-USE CUSTOMER REPLY TEMPLATES
# ═══════════════════════════════════════════════════════════

REPLY_TEMPLATE_CATEGORIES: List[Dict[str, str]] = [
    {"key": "normal_replies", "label": "Normal Customer Replies"},
    {"key": "special_replies", "label": "Special Customer Replies"},
    {"key": "payment_instructions", "label": "Payment Instructions"},
    {"key": "payment_confirmation", "label": "Payment Confirmation"},
    {"key": "order_confirmation", "label": "Order Confirmation"},
    {"key": "order_processing", "label": "Order Processing"},
    {"key": "successful_transactions", "label": "Successful Transactions"},
    {"key": "failed_transactions", "label": "Failed Transactions"},
    {"key": "stock_unavailable", "label": "Stock Unavailable"},
    {"key": "maintenance_notifications", "label": "Maintenance Notifications"},
    {"key": "custom_replies", "label": "Custom Replies"},
]


def list_reply_templates(audience: str = "all", category: str = "all") -> List[Dict[str, Any]]:
    clauses: List[str] = []
    params: List[Any] = []
    if audience and audience != "all":
        clauses.append("audience = ?")
        params.append(audience)
    if category and category != "all":
        clauses.append("category = ?")
        params.append(category)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = execute_query(f"SELECT * FROM reply_templates {where} ORDER BY audience ASC, category ASC, id DESC", tuple(params), fetch_all=True)
    for r in rows:
        r["is_enabled"] = bool(r.get("is_enabled", 1))
    return rows


def save_reply_template(
    *,
    template_id: Optional[int] = None,
    title: str,
    audience: str = "normal",
    category: str = "custom_replies",
    content: str,
    is_enabled: bool = True,
    operator: str = "admin",
) -> Dict[str, Any]:
    clean_title = str(title or "").strip()
    clean_content = str(content or "").strip()
    if not clean_title or not clean_content:
        return {"ok": False, "error": "Title and message content are required."}
    aud = audience if audience in {"normal", "special", "all"} else "normal"
    ts = _get_current_timestamp()
    if template_id:
        execute_query(
            "UPDATE reply_templates SET title=?, audience=?, category=?, content=?, is_enabled=?, updated_at=? WHERE id=?",
            (clean_title, aud, str(category or "custom_replies").strip(), clean_content, 1 if is_enabled else 0, ts, int(template_id)),
        )
        record_activity(operator, "reply_template_updated", clean_title, f"audience={aud}")
    else:
        execute_query(
            "INSERT INTO reply_templates (title, audience, category, content, is_enabled, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (clean_title, aud, str(category or "custom_replies").strip(), clean_content, 1 if is_enabled else 0, ts),
        )
        record_activity(operator, "reply_template_created", clean_title, f"audience={aud}")
    return {"ok": True, "items": list_reply_templates()}


def duplicate_reply_template(template_id: int, operator: str = "admin") -> Dict[str, Any]:
    row = execute_query("SELECT * FROM reply_templates WHERE id = ?", (int(template_id),), fetch_one=True)
    if not row:
        return {"ok": False, "error": "Reply template not found."}
    ts = _get_current_timestamp()
    new_title = f"{row['title']} (Copy)"
    execute_query(
        "INSERT INTO reply_templates (title, audience, category, content, is_enabled, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (new_title, row["audience"], row["category"], row["content"], row["is_enabled"], ts),
    )
    record_activity(operator, "reply_template_duplicated", new_title)
    return {"ok": True, "items": list_reply_templates()}


def render_reply_for_customer(content: str, user_doc: Optional[Dict[str, Any]] = None) -> str:
    """Populate customer-specific placeholders safely for Quick Reply preview & sending."""
    u = user_doc or {}
    is_special = str(u.get("status", "")).lower() == "special"
    ctx = {
        "customer_name": str(u.get("name") or "Customer"),
        "ordered_by": str(u.get("name") or "Customer"),
        "user_id": str(u.get("user_id") or ""),
        "username": str(u.get("username") or ""),
        "balance": f"{float(u.get('balance', 0.0)):.2f}",
        "due_balance": f"{float(u.get('due_balance', 0.0)):.2f}",
        "due_limit": f"{float(u.get('due_limit', 0.0)):.2f}",
        "status": str(u.get("status") or "Regular"),
        "rate_list": build_dynamic_rate_message(is_special_user=is_special),
        "developer_credit": get_settings().developer_credit,
    }
    out = str(content or "")
    for k, v in ctx.items():
        out = out.replace("{" + k + "}", v)
    return out[:4096]


def delete_reply_template(template_id: int, operator: str = "admin") -> Dict[str, Any]:
    row = execute_query("SELECT title FROM reply_templates WHERE id = ?", (int(template_id),), fetch_one=True)
    if not row:
        return {"ok": False, "error": "Reply template not found."}
    execute_query("DELETE FROM reply_templates WHERE id = ?", (int(template_id),))
    record_activity(operator, "reply_template_deleted", row["title"])
    return {"ok": True, "items": list_reply_templates()}
