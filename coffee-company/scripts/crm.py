#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CRM 客户管理:customers.json 的 CRUD CLI。

销售 Agent 维护客户邮箱/联系方式后写这里;notify.py 发邮件从这里读 email。
这是把旧版散落在 sales_pipeline.leads 的客户邮箱独立成专门的客户表。

CLI 子命令:
  add     新增客户     python crm.py add --name 张三 --email a@x.com --platform alibaba
  list    列出客户     python crm.py list [--status active]
  find    查找客户     python crm.py find --name 张三   或 --email a@x.com
  update  更新客户     python crm.py update --id CUST-001 --status active
  import  批量导入     python crm.py import customers.csv

字段:customer_id/name/company/platform/email/phone/wechat/country/
     status(lead/active/inactive)/first_contact/last_contact/notes
"""
from __future__ import annotations
import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import state


def _new_customer_id() -> str:
    """生成客户 ID:CUST-YYYYMMDD-NNN。"""
    today = datetime.now().strftime("%Y%m%d")
    existing = state.read("customers")
    seq = len([c for c in existing if isinstance(c, dict)
               and c.get("customer_id", "").startswith(f"CUST-{today}")]) + 1
    return f"CUST-{today}-{seq:03d}"


def add_customer(name: str, **fields) -> dict:
    """新增客户,返回新客户记录。"""
    now = datetime.now().strftime("%Y-%m-%d")
    rec = {
        "customer_id": _new_customer_id(),
        "name": name,
        "company": fields.get("company", ""),
        "platform": fields.get("platform", ""),
        "email": fields.get("email", ""),
        "phone": fields.get("phone", ""),
        "wechat": fields.get("wechat", ""),
        "country": fields.get("country", ""),
        "status": fields.get("status", "lead"),
        "first_contact": now,
        "last_contact": now,
        "notes": fields.get("notes", ""),
    }
    state.append("customers", rec)
    return rec


def find_customer(**filters) -> list[dict]:
    """按字段等值查找客户。"""
    return state.query("customers", **filters)


def update_customer(customer_id: str, **fields) -> dict | None:
    """更新客户(按 customer_id)。"""
    customers = state.read("customers")
    for c in customers:
        if isinstance(c, dict) and c.get("customer_id") == customer_id:
            c.update({k: v for k, v in fields.items() if v is not None})
            if fields:
                c["last_contact"] = datetime.now().strftime("%Y-%m-%d")
            state.write("customers", customers)
            return c
    return None


def get_email(customer_id_or_name: str) -> str | None:
    """供 notify.py 调用:按 customer_id 或 name 取邮箱。"""
    for c in state.read("customers"):
        if not isinstance(c, dict):
            continue
        if c.get("customer_id") == customer_id_or_name or c.get("name") == customer_id_or_name:
            return c.get("email") or None
    return None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_record(r: dict) -> None:
    print(json.dumps(r, ensure_ascii=False, indent=2))


def cmd_add(args):
    rec = add_customer(
        args.name, company=args.company, platform=args.platform,
        email=args.email, phone=args.phone, wechat=args.wechat,
        country=args.country, status=args.status, notes=args.notes)
    print(f"✓ 新增客户 {rec['customer_id']}")
    _print_record(rec)


def cmd_list(args):
    if args.status:
        results = find_customer(status=args.status)
    elif args.platform:
        results = find_customer(platform=args.platform)
    else:
        results = state.read("customers")
    if not results:
        print("(无客户记录)")
        return
    print(f"共 {len(results)} 位客户:")
    print(f"{'ID':<18} {'姓名':<10} {'公司':<16} {'平台':<10} {'邮箱':<24} {'状态':<8}")
    print("-" * 90)
    for c in results:
        if not isinstance(c, dict):
            continue
        print(f"{c.get('customer_id',''):<18} {c.get('name',''):<10} "
              f"{c.get('company',''):<16} {c.get('platform',''):<10} "
              f"{c.get('email',''):<24} {c.get('status',''):<8}")


def cmd_find(args):
    filters = {}
    if args.id:
        filters["customer_id"] = args.id
    if args.name:
        filters["name"] = args.name
    if args.email:
        filters["email"] = args.email
    results = find_customer(**filters)
    if not results:
        print("未找到匹配客户")
        return
    for r in results:
        _print_record(r)
    print(f"\n{len(results)} 条结果")


def cmd_update(args):
    fields = {}
    for k in ("company", "platform", "email", "phone", "wechat", "country", "status", "notes"):
        v = getattr(args, k, None)
        if v is not None:
            fields[k] = v
    rec = update_customer(args.id, **fields)
    if rec:
        print(f"✓ 已更新 {args.id}")
        _print_record(rec)
    else:
        print(f"✗ 未找到客户 {args.id}")


def cmd_import(args):
    """从 CSV 批量导入。CSV 需含 name 列,其他列可选。"""
    path = Path(args.file)
    if not path.exists():
        print(f"✗ 文件不存在:{path}")
        return
    added = 0
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = row.get("name", "").strip()
            if not name:
                continue
            add_customer(name, **{k: v.strip() for k, v in row.items() if k != "name"})
            added += 1
    print(f"✓ 导入完成,新增 {added} 位客户")


def main():
    parser = argparse.ArgumentParser(description="CRM 客户管理(customers.json)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="新增客户")
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--company", default="")
    p_add.add_argument("--platform", default="", help="alibaba/amazon/1688/...")
    p_add.add_argument("--email", default="")
    p_add.add_argument("--phone", default="")
    p_add.add_argument("--wechat", default="")
    p_add.add_argument("--country", default="")
    p_add.add_argument("--status", default="lead", choices=["lead", "active", "inactive"])
    p_add.add_argument("--notes", default="")
    p_add.set_defaults(func=cmd_add)

    p_list = sub.add_parser("list", help="列出客户")
    p_list.add_argument("--status", default="", choices=["", "lead", "active", "inactive"])
    p_list.add_argument("--platform", default="")
    p_list.set_defaults(func=cmd_list)

    p_find = sub.add_parser("find", help="查找客户")
    p_find.add_argument("--id", default="")
    p_find.add_argument("--name", default="")
    p_find.add_argument("--email", default="")
    p_find.set_defaults(func=cmd_find)

    p_upd = sub.add_parser("update", help="更新客户")
    p_upd.add_argument("--id", required=True, help="customer_id")
    p_upd.add_argument("--company", default=None)
    p_upd.add_argument("--platform", default=None)
    p_upd.add_argument("--email", default=None)
    p_upd.add_argument("--phone", default=None)
    p_upd.add_argument("--wechat", default=None)
    p_upd.add_argument("--country", default=None)
    p_upd.add_argument("--status", default=None, choices=["lead", "active", "inactive", None])
    p_upd.add_argument("--notes", default=None)
    p_upd.set_defaults(func=cmd_update)

    p_imp = sub.add_parser("import", help="从 CSV 批量导入")
    p_imp.add_argument("file", help="CSV 文件路径(需含 name 列)")
    p_imp.set_defaults(func=cmd_import)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
