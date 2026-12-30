#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通知模块:邮箱 SMTP 发送 + 微信出稿件 + 邮件日志。

detect-adapt:
  邮箱:配置 SMTP_HOST/USER/PASS 时真实发送;否则生成 .eml 草稿供人工发。
  微信:永远只生成稿件(用户未选真实集成),提示手动复制到企业微信发送。

所有发送结果写 email_log.json(to/subject/status/message_id/ts)。

CLI:
  python notify.py send --to a@x.com --subject 标题 --body 正文 [--attach file1,file2]
  python notify.py send --customer 杭州鲜农商贸 --subject 合同 --body 正文  # 从 crm 取邮箱
  python notify.py wechat --to 客户名 --content "合同已发,请查收"
  python notify.py log [--last 10]
"""
from __future__ import annotations
import argparse
import json
import os
import sys
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import config
import state
import crm


# ---------------------------------------------------------------------------
# 邮件发送
# ---------------------------------------------------------------------------
def _has_smtp() -> bool:
    return all([config.SMTP_HOST, config.SMTP_USER, config.SMTP_PASS])


def _build_message(to: str, subject: str, body: str,
                   attachments: list[str] | None = None) -> MIMEMultipart:
    """构建 MIME 邮件对象。"""
    msg = MIMEMultipart()
    msg["From"] = f"{config.SMTP_FROM_NAME} <{config.SMTP_USER}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    for att_path in (attachments or []):
        p = Path(att_path)
        if not p.exists():
            continue
        part = MIMEBase("application", "octet-stream")
        part.set_payload(p.read_bytes())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition",
                        f'attachment; filename="{p.name}"')
        msg.attach(part)
    return msg


def _save_eml_draft(msg: MIMEMultipart, to: str, subject: str) -> Path:
    """无 SMTP 配置时,把邮件存为 .eml 草稿供人工发送。"""
    stem = f"draft_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{subject[:20]}"
    # 文件名安全化
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in stem)
    path = config.OUTPUTS_DIR / f"{safe}.eml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(msg.as_bytes())
    return path


def _log_email(to: str, subject: str, status: str,
               message_id: str = "", note: str = "",
               attachments: list[str] | None = None) -> None:
    """写邮件发送日志到 email_log.json。"""
    state.append("email_log", {
        "to": to,
        "subject": subject,
        "body_preview": "",  # 不存全文,避免日志膨胀
        "attachments": attachments or [],
        "status": status,  # sent / draft / failed
        "message_id": message_id,
        "note": note,
    })


def send_email(to: str, subject: str, body: str,
               attachments: list[str] | None = None) -> dict:
    """发送邮件。有 SMTP 真实发送,无则生成 .eml 草稿。

    返回:{"status": "sent"|"draft"|"failed", "to": str, "subject": str, ...}
    """
    attachments = attachments or []
    msg = _build_message(to, subject, body, attachments)

    if not _has_smtp():
        draft_path = _save_eml_draft(msg, to, subject)
        note = (f"未配置 SMTP_HOST/USER/PASS,已生成 .eml 草稿:{draft_path}。"
                f"请用邮件客户端打开草稿发送,或配置 SMTP 后重发。")
        _log_email(to, subject, "draft", note=note, attachments=attachments)
        return {"status": "draft", "to": to, "subject": subject,
                "draft_path": str(draft_path), "note": note}

    try:
        if config.SMTP_USE_SSL:
            import smtplib
            server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=30)
        else:
            import smtplib
            server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30)
            server.starttls()
        server.login(config.SMTP_USER, config.SMTP_PASS)
        server.sendmail(config.SMTP_USER, [to], msg.as_string())
        server.quit()
        msg_id = msg.get("Message-ID", "")
        _log_email(to, subject, "sent", message_id=msg_id, attachments=attachments)
        return {"status": "sent", "to": to, "subject": subject,
                "message_id": msg_id}
    except Exception as exc:
        # 发送失败,降级为草稿
        draft_path = _save_eml_draft(msg, to, subject)
        note = f"SMTP 发送失败({exc}),已降级为草稿:{draft_path}"
        _log_email(to, subject, "failed", note=note, attachments=attachments)
        return {"status": "failed", "to": to, "subject": subject,
                "error": str(exc), "draft_path": str(draft_path), "note": note}


# ---------------------------------------------------------------------------
# 微信出稿件(永远只出稿件,用户未选真实集成)
# ---------------------------------------------------------------------------
def send_wechat_draft(to: str, content: str,
                      attachments: list[str] | None = None) -> dict:
    """生成微信发送稿件(不真实发送,提示手动复制到企业微信)。

    用户未选微信真实集成,所以永远只出稿件。
    """
    safe = "".join(c if c.isalnum() or c in "-_" else "_"
                   for c in f"wechat_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{to[:10]}")
    path = config.OUTPUTS_DIR / f"{safe}.md"
    path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        f"# 微信发送稿件",
        f"",
        f"**收件人:** {to}",
        f"**生成时间:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"",
        f"## 正文(请复制到企业微信发送)",
        f"",
        f"```",
        content,
        f"```",
    ]
    if attachments:
        lines += ["", "## 附件(请手动上传)", ""]
        for a in attachments:
            lines.append(f"- {a}")
    lines += ["", "> ⚠️ 本系统未接入企业微信 API,需手动复制正文到企业微信发送。"]

    path.write_text("\n".join(lines), encoding="utf-8")
    _log_email(to, f"[微信]{content[:30]}", "draft",
               note=f"微信稿件:{path}", attachments=attachments)
    return {"status": "draft", "to": to, "draft_path": str(path),
            "note": "微信稿件已生成,请手动复制到企业微信发送"}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def cmd_send(args):
    to = args.to
    if not to and args.customer:
        # 从 crm 按客户名/ID 取邮箱
        to = crm.get_email(args.customer)
        if not to:
            print(f"✗ 未在 customers.json 找到 {args.customer} 的邮箱")
            return
    if not to:
        print("✗ 请用 --to 指定邮箱,或 --customer 指定客户名(从 CRM 取邮箱)")
        return

    body = args.body
    if args.body_file:
        body = Path(args.body_file).read_text(encoding="utf-8")
    attachments = [a.strip() for a in args.attach.split(",")] if args.attach else []

    result = send_email(to, args.subject, body, attachments)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_wechat(args):
    content = args.content
    if args.content_file:
        content = Path(args.content_file).read_text(encoding="utf-8")
    attachments = [a.strip() for a in args.attach.split(",")] if args.attach else []
    result = send_wechat_draft(args.to, content, attachments)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_log(args):
    logs = state.read("email_log")
    if not logs:
        print("(无邮件日志)")
        return
    n = args.last if args.last else len(logs)
    for r in logs[-n:]:
        ts = r.get("ts", "")
        status = r.get("status", "")
        to = r.get("to", "")
        subj = r.get("subject", "")
        icon = {"sent": "✉️", "draft": "📝", "failed": "❌"}.get(status, "?")
        print(f"{icon} [{ts}] {status:<6} -> {to:<24} | {subj}")


def main():
    parser = argparse.ArgumentParser(description="通知模块(邮箱 SMTP + 微信稿件)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_send = sub.add_parser("send", help="发送邮件(SMTP 真实发送或生成草稿)")
    p_send.add_argument("--to", default="", help="收件邮箱")
    p_send.add_argument("--customer", default="", help="客户名/ID(从 CRM 取邮箱)")
    p_send.add_argument("--subject", required=True)
    p_send.add_argument("--body", default="", help="正文(与 --body-file 二选一)")
    p_send.add_argument("--body-file", default="", help="正文文件路径")
    p_send.add_argument("--attach", default="", help="附件路径,逗号分隔")
    p_send.set_defaults(func=cmd_send)

    p_wc = sub.add_parser("wechat", help="生成微信发送稿件(不真实发送)")
    p_wc.add_argument("--to", required=True, help="收件人(客户名)")
    p_wc.add_argument("--content", default="", help="正文(与 --content-file 二选一)")
    p_wc.add_argument("--content-file", default="", help="正文文件路径")
    p_wc.add_argument("--attach", default="", help="附件路径,逗号分隔")
    p_wc.set_defaults(func=cmd_wechat)

    p_log = sub.add_parser("log", help="查看邮件发送日志")
    p_log.add_argument("--last", type=int, default=10, help="显示最近 N 条")
    p_log.set_defaults(func=cmd_log)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
