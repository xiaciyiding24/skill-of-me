#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农产品库存与供应链管理(inventory.py · v4.1)

按农产品批次管理入库/出库/溯源/保质期/采购。
旧版库存字段在首次读取时自动迁移为 category + quantity_kg,并回写 version=2。

用法:
  python inventory.py stock                       # 库存总览
  python inventory.py in --batch P20261021-01 --qty 500 --product 水稻 --category 农产品
  python inventory.py out --product 水稻 --qty 100 --batch P20261021-01
  python inventory.py order --supplier 农资公司 --item 有机肥 --qty 200 --price 1.5
  python inventory.py trace --batch P20261021-01
  python inventory.py migrate                     # 手动迁移旧库存数据
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import state

INVENTORY_TABLE = "inventory"
INVENTORY_VERSION = 2
STOCK_CATEGORIES = ["农产品", "加工品", "农资", "饲料", "兽药", "其他"]
UNIT_TYPES = ["kg", "吨", "箱", "袋", "瓶", "只", "头", "件"]
CATEGORY_ALIASES = {
    "green": "农产品",
    "roasted": "加工品",
    "packaged": "加工品",
    "supplies": "农资",
}
LOW_STOCK_KG = 10.0


def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _today() -> str:
    return date.today().isoformat()


def _default_inventory() -> dict:
    return {
        "batches": [],
        "stock_movements": [],
        "purchase_orders": [],
        "version": INVENTORY_VERSION,
        "last_updated": "",
    }


def _normalize_batch(b: dict) -> bool:
    """就地迁移单条批次,返回是否发生修改。"""
    changed = False
    if "quantity_kg" not in b and "stock_kg" in b:
        b["quantity_kg"] = _num(b.get("stock_kg"))
        changed = True
    b.pop("stock_kg", None)

    if not b.get("category"):
        legacy = b.pop("bean_type", "")
        b["category"] = CATEGORY_ALIASES.get(legacy, "其他")
        changed = True
    else:
        b.pop("bean_type", None)

    if not b.get("product"):
        b["product"] = b.get("sku_id") or b.get("name") or b.get("batch_id", "未知产品")
        changed = True
    b.setdefault("unit", "kg")
    b.setdefault("origin", "")
    b.setdefault("quality", "")
    b.setdefault("plot_id", "")
    b.setdefault("entry_date", str(b.get("created_at", ""))[:10] or _today())
    b.setdefault("expiry_date", "")
    b.setdefault("status", "in_stock")
    if "initial_kg" in b:
        b.setdefault("initial_quantity_kg", _num(b.get("initial_kg")))
        b.pop("initial_kg", None)
        changed = True
    return changed


def _ensure_inventory_table() -> dict:
    """读取并规范化 inventory;旧 schema 自动迁移后回写。"""
    data = state.read(INVENTORY_TABLE)
    if not isinstance(data, dict):
        data = _default_inventory()
        state.write(INVENTORY_TABLE, data)
        return data

    changed = False
    for key, default in (("batches", []), ("stock_movements", []), ("purchase_orders", [])):
        if not isinstance(data.get(key), list):
            data[key] = default
            changed = True
    for b in data["batches"]:
        if isinstance(b, dict) and _normalize_batch(b):
            changed = True
    if data.get("version") != INVENTORY_VERSION:
        data["version"] = INVENTORY_VERSION
        changed = True
    if changed:
        data["last_updated"] = datetime.now().isoformat(timespec="seconds")
        state.write(INVENTORY_TABLE, data)
    return data


def stock_in(batch_id: str, quantity_kg: float, product: str = "",
             category: str = "农产品", unit: str = "kg", origin: str = "",
             quality: str = "", plot_id: str = "", entry_date: str = "",
             expiry_date: str = "", notes: str = "") -> dict:
    """农产品入库。同一批次号再次入库时累加数量。"""
    quantity_kg = _num(quantity_kg)
    if quantity_kg <= 0:
        raise ValueError("入库数量必须大于 0")
    if category not in STOCK_CATEGORIES:
        raise ValueError(f"未知库存类别:{category}(可选:{'/'.join(STOCK_CATEGORIES)})")

    data = _ensure_inventory_table()
    ts = datetime.now().isoformat(timespec="seconds")
    product = product or batch_id

    for b in data["batches"]:
        if b.get("batch_id") == batch_id:
            b["quantity_kg"] = round(_num(b.get("quantity_kg")) + quantity_kg, 3)
            if b.get("status") == "depleted":
                b["status"] = "in_stock"
            for key, val in (("product", product), ("category", category),
                             ("unit", unit), ("origin", origin), ("quality", quality),
                             ("plot_id", plot_id), ("expiry_date", expiry_date)):
                if val:
                    b[key] = val
            b["updated_at"] = ts
            batch = b
            break
    else:
        batch = {
            "batch_id": batch_id,
            "product": product,
            "category": category,
            "quantity_kg": round(quantity_kg, 3),
            "initial_quantity_kg": round(quantity_kg, 3),
            "unit": unit,
            "origin": origin,
            "quality": quality,
            "plot_id": plot_id,
            "entry_date": entry_date or _today(),
            "expiry_date": expiry_date,
            "status": "in_stock",
            "created_at": ts,
            "updated_at": ts,
            "notes": notes,
        }
        data["batches"].append(batch)

    data["stock_movements"].append({
        "type": "in", "batch_id": batch_id, "product": product,
        "quantity_kg": round(quantity_kg, 3), "unit": unit,
        "ts": ts, "notes": notes,
    })
    data["last_updated"] = ts
    state.write(INVENTORY_TABLE, data)
    return batch


def stock_out(product: str, quantity_kg: float, batch_id: str = "",
              customer: str = "", notes: str = "") -> dict:
    """出库。指定 batch_id 时扣该批次;否则按入库日期 FIFO 扣减同名产品。"""
    quantity_kg = _num(quantity_kg)
    if quantity_kg <= 0:
        return {"error": "出库数量必须大于 0"}

    data = _ensure_inventory_table()
    ts = datetime.now().isoformat(timespec="seconds")
    need = quantity_kg
    deductions = []

    if batch_id:
        candidates = [b for b in data["batches"] if b.get("batch_id") == batch_id]
        if not candidates:
            return {"error": f"批次 {batch_id} 不存在"}
    else:
        candidates = sorted(
            [b for b in data["batches"]
             if b.get("product") == product and b.get("status") != "depleted"],
            key=lambda b: (b.get("entry_date", ""), b.get("created_at", "")),
        )
        if not candidates:
            return {"error": f"{product} 无可用库存"}

    available = sum(_num(b.get("quantity_kg")) for b in candidates)
    if available < need:
        return {"error": f"库存不足 (现有 {available:g} {candidates[0].get('unit', 'kg')},"
                         f"需 {need:g})"}

    for b in candidates:
        if need <= 0:
            break
        have = _num(b.get("quantity_kg"))
        if have <= 0:
            continue
        take = min(have, need)
        b["quantity_kg"] = round(have - take, 3)
        if b["quantity_kg"] <= 0:
            b["status"] = "depleted"
        b["updated_at"] = ts
        deductions.append({"batch_id": b.get("batch_id"), "quantity_kg": round(take, 3)})
        need = round(need - take, 3)

    data["stock_movements"].append({
        "type": "out", "product": product, "batch_id": batch_id,
        "quantity_kg": round(quantity_kg, 3),
        "unit": candidates[0].get("unit", "kg"),
        "customer": customer, "ts": ts, "notes": notes,
        "deductions": deductions,
    })
    data["last_updated"] = ts
    state.write(INVENTORY_TABLE, data)
    return {"success": True, "product": product, "quantity_kg": quantity_kg,
            "deductions": deductions}


def create_purchase_order(supplier: str, item: str, quantity: float,
                          unit: str = "kg", price_cny: float = 0,
                          delivery_date: str = "", notes: str = "") -> dict:
    """创建采购订单。"""
    data = _ensure_inventory_table()
    po_id = f"PO-{datetime.now().strftime('%Y%m%d')}-{len(data['purchase_orders']) + 1:03d}"
    order = {
        "po_id": po_id,
        "supplier": supplier,
        "item": item,
        "quantity": quantity,
        "unit": unit,
        "price_cny": price_cny,
        "total_cny": round(price_cny * quantity, 2),
        "status": "ordered",
        "delivery_date": delivery_date,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "notes": notes,
    }
    data["purchase_orders"].append(order)
    data["last_updated"] = order["created_at"]
    state.write(INVENTORY_TABLE, data)
    return order


def list_batches(include_depleted: bool = False) -> list[dict]:
    """返回规范化后的批次列表。"""
    rows = _ensure_inventory_table()["batches"]
    if include_depleted:
        return list(rows)
    return [b for b in rows if b.get("status") != "depleted"]


def expiring_batches(days: int = 7, as_of: date | None = None) -> list[dict]:
    """返回 days 天内到期(含已过期)的批次。"""
    today = as_of or date.today()
    out = []
    for b in _ensure_inventory_table()["batches"]:
        expiry = b.get("expiry_date") or ""
        if not expiry or b.get("status") == "depleted":
            continue
        try:
            days_left = (date.fromisoformat(str(expiry)[:10]) - today).days
        except ValueError:
            continue
        if days_left <= days:
            out.append({
                "batch_id": b.get("batch_id", ""),
                "product": b.get("product", ""),
                "quantity_kg": _num(b.get("quantity_kg")),
                "expiry_date": str(expiry)[:10],
                "days_left": days_left,
            })
    out.sort(key=lambda x: x["days_left"])
    return out


def trace_batch(batch_id: str) -> dict:
    """批次溯源:从入库到出库的完整链路。"""
    data = _ensure_inventory_table()
    batch = next((b for b in data["batches"] if b.get("batch_id") == batch_id), None)
    if not batch:
        return {"error": f"批次 {batch_id} 不存在"}

    movements = [m for m in data["stock_movements"]
                 if m.get("batch_id") == batch_id
                 or any(d.get("batch_id") == batch_id for d in m.get("deductions", []))]
    return {"batch": batch, "movements": movements, "count": len(movements)}


def stock_summary(as_of: date | None = None) -> dict:
    """库存总览:按类别/产品汇总 + 低库存 + 临期。"""
    data = _ensure_inventory_table()
    batches = data.get("batches", [])
    active = [b for b in batches if b.get("status") != "depleted"]
    depleted = [b for b in batches if b.get("status") == "depleted"]

    by_category: dict[str, float] = {}
    by_product: dict[str, float] = {}
    for b in active:
        qty = _num(b.get("quantity_kg"))
        cat = b.get("category", "其他")
        by_category[cat] = round(by_category.get(cat, 0) + qty, 3)
        prod = b.get("product", "未知")
        by_product[prod] = round(by_product.get(prod, 0) + qty, 3)

    pending_po = [o for o in data.get("purchase_orders", []) if o.get("status") == "ordered"]
    return {
        "total_batches": len(batches),
        "active_batches": len(active),
        "depleted_batches": len(depleted),
        "total_quantity_kg": round(sum(by_product.values()), 3),
        "by_category": by_category,
        "by_product": by_product,
        "pending_purchase_orders": len(pending_po),
        "low_stock_batches": [b["batch_id"] for b in active
                              if 0 < _num(b.get("quantity_kg")) < LOW_STOCK_KG],
        "expiring_batches": expiring_batches(7, as_of),
    }


def migrate() -> dict:
    """手动迁移旧库存 schema,返回迁移结果。"""
    data = _ensure_inventory_table()
    return {
        "version": data.get("version"),
        "batches": len(data.get("batches", [])),
        "note": "旧字段 bean_type/stock_kg 已映射为 category/quantity_kg",
    }


def cli() -> None:
    ap = argparse.ArgumentParser(description="农产品库存与供应链管理")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("stock", help="库存总览")
    sub.add_parser("migrate", help="迁移旧库存 schema")
    p_exp = sub.add_parser("expiring", help="临期/过期批次")
    p_exp.add_argument("--days", type=int, default=7, help="未来 N 天内到期(默认 7)")

    p_in = sub.add_parser("in", help="入库")
    p_in.add_argument("--batch", required=True, help="批次号")
    p_in.add_argument("--qty", "--kg", dest="quantity_kg", type=float, required=True, help="数量")
    p_in.add_argument("--product", default="", help="产品名,默认同批次号")
    p_in.add_argument("--category", default="农产品", choices=STOCK_CATEGORIES)
    p_in.add_argument("--unit", default="kg", choices=UNIT_TYPES)
    p_in.add_argument("--origin", default="", help="产地")
    p_in.add_argument("--quality", default="", help="品质等级")
    p_in.add_argument("--plot", default="", help="关联地块")
    p_in.add_argument("--entry", default="", help="入库日期 YYYY-MM-DD")
    p_in.add_argument("--expiry", default="", help="保质期至 YYYY-MM-DD")
    p_in.add_argument("--notes", default="", help="备注")

    p_out = sub.add_parser("out", help="出库")
    p_out.add_argument("--product", "--sku", dest="product", required=True, help="产品名")
    p_out.add_argument("--qty", "--kg", dest="quantity_kg", type=float, required=True, help="数量")
    p_out.add_argument("--batch", default="", help="批次号(不填则 FIFO)")
    p_out.add_argument("--customer", default="", help="客户名")
    p_out.add_argument("--notes", default="")

    p_order = sub.add_parser("order", help="创建采购订单")
    p_order.add_argument("--supplier", required=True, help="供应商")
    p_order.add_argument("--item", required=True, help="采购物品")
    p_order.add_argument("--qty", type=float, required=True, help="数量")
    p_order.add_argument("--unit", default="kg", choices=UNIT_TYPES)
    p_order.add_argument("--price", type=float, default=0, help="单价(¥)")
    p_order.add_argument("--delivery", default="", help="预期交付日期")

    p_trace = sub.add_parser("trace", help="批次溯源")
    p_trace.add_argument("--batch", required=True, help="批次号")

    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return

    if args.cmd == "stock":
        print(json.dumps(stock_summary(), ensure_ascii=False, indent=2))
    elif args.cmd == "migrate":
        print(json.dumps(migrate(), ensure_ascii=False, indent=2))
    elif args.cmd == "expiring":
        print(json.dumps(expiring_batches(args.days), ensure_ascii=False, indent=2))
    elif args.cmd == "in":
        try:
            r = stock_in(args.batch, args.quantity_kg, args.product, args.category,
                         args.unit, args.origin, args.quality, args.plot,
                         args.entry, args.expiry, args.notes)
        except ValueError as exc:
            print(f"错误:{exc}")
            raise SystemExit(1)
        print(json.dumps(r, ensure_ascii=False, indent=2))
    elif args.cmd == "out":
        r = stock_out(args.product, args.quantity_kg, args.batch, args.customer, args.notes)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        if "error" in r:
            raise SystemExit(1)
    elif args.cmd == "order":
        r = create_purchase_order(args.supplier, args.item, args.qty,
                                  args.unit, args.price, args.delivery)
        print(json.dumps(r, ensure_ascii=False, indent=2))
    elif args.cmd == "trace":
        r = trace_batch(args.batch)
        print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cli()
