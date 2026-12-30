"""
fund-advisor.__main__
===================

任意 agent 拿到这个 skill 都可以这样启动：

    python -m fund_advisor check    # 自检（依赖 + 数据 + 配置）
    python -m fund_advisor consistency --strict  # 发布前一致性校验（v12.6）
    python -m fund_advisor test     # 跑 pytest
    python -m fund_advisor mcp      # MCP Server（stdio 协议）
    python -m fund_advisor voice    # v10.2 语音/文本交互（--text 打字 / --no-tts 静默）
    python -m fund_advisor mcp-bridge check   # 外部 MCP 数据桥（list/add/connect/query/nav）
    python -m fund_advisor data audit --json  # v12.1 数据质量审计
    python -m fund_advisor data live-nav 001924 --days 60  # v12.1 实时估值/官方净值
    python -m fund_advisor quarterly review  # v12.2 季度持仓环比复盘（moves/drift/activity/sentiment）
    python -m fund_advisor products screen --type 股票 --min-1y 20   # v12.3 产品筛选
    python -m fund_advisor products update   # v12.3 刷新产品业绩数据（联网，约 30 秒）
    python -m fund_advisor hub fund 001924   # v12.7 基金三维度分析
    python -m fund_advisor hub advise --risk 平衡型 --amount 100000  # v12.7 智能投顾
    python -m fund_advisor version  # 显示版本

零配置：data/ 已含联网刷新的经理档案 / 产品目录 / 公司 / 十大重仓（含季度快照）/
经理观点与新闻，开箱即用。具体人数、产品数与锚定报告期请用
`python -m fund_advisor data status` 现场反查，不在本文里写死。
"""
from __future__ import annotations

import argparse
import os
import sys
sys.dont_write_bytecode = True
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
PKG_PARENT = Path(__file__).resolve().parent.parent  # fund-advisor/

# 路径准备：让 scripts/ 和 fund_advisor/ 都能 import
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(PKG_PARENT))


def cmd_mcp(args):
    """启动 MCP Server（stdio 协议）"""
    from mcp_server import main
    main()


def cmd_test(args):
    """跑 pytest"""
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.dont_write_bytecode = True
    try:
        import pytest
    except ImportError:
        import subprocess
        r = subprocess.run(
            [sys.executable, '-m', 'pytest', str(ROOT / 'tests'), '-v', '--tb=short'],
            cwd=str(ROOT),
        )
        sys.exit(r.returncode)
    sys.exit(pytest.main([str(ROOT / 'tests'), '-v', '--tb=short', '-p', 'no:cacheprovider']))


def cmd_check(args):
    """自检：依赖 + 数据 + 配置"""
    from fund_advisor_bootstrap import run_check
    sys.exit(0 if run_check(verbose=True) else 1)


def cmd_voice(args):
    """v10.2 语音/文本交互循环"""
    from client_manager.voice_interface import VoiceAdvisorChat
    chat = VoiceAdvisorChat(tts=not args.no_tts, use_stt=not args.text)
    chat.run()


def cmd_kb(args):
    """v11.0 知识库同步 CLI（透传 knowledge_base.kb_sync）"""
    from knowledge_base import kb_sync
    sys.exit(kb_sync.main(args.kb_args))


def cmd_mcp_bridge(args):
    """v12.0 外部 MCP 数据桥 CLI（透传 data_collection.mcp_data_bridge）"""
    from data_collection import mcp_data_bridge
    sys.exit(mcp_data_bridge.main(args.bridge_args))


def cmd_data(args):
    """v12.1 数据运维 CLI（status/audit/refresh/update/live-nav）"""
    import data_ops
    sys.exit(data_ops.main(args.data_args))


def cmd_quarterly(args):
    """v12.2 季度持仓环比 CLI（透传 analysis.quarterly_diff）"""
    from analysis import quarterly_diff
    sys.exit(quarterly_diff.main(args.quarterly_args))


def cmd_products(args):
    """v12.3 产品筛选/排行/对比 CLI；`products update` 转数据采集刷新业绩列。"""
    rest = list(getattr(args, "product_args", []) or [])
    if rest and rest[0] == "update":
        from data_collection import product_metrics
        sys.exit(product_metrics.main(rest[1:]))
    from analysis import product_screener
    sys.exit(product_screener.main(rest))


def cmd_hub(args):
    """v12.7 统一投顾分析编排 CLI（透传 analysis.fund_analysis_hub）"""
    from analysis import fund_analysis_hub
    sys.exit(fund_analysis_hub.main(args.hub_args))


def cmd_consistency(args):
    """v12.6 发布前一致性校验（版本/工具/元数据/数据计数）"""
    from consistency_check import main as consistency_main
    rest = ["--json"] if args.json else []
    if args.strict:
        rest.append("--strict")
    sys.exit(consistency_main(rest))


def _get_version() -> str:
    """从 _meta.json 动态读取版本号"""
    try:
        import json
        meta_path = ROOT / "_meta.json"
        if meta_path.exists():
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            return meta.get("version", "unknown")
    except Exception:
        pass
    return "unknown"


def main():
    parser = argparse.ArgumentParser(
        prog='fund-advisor',
        description='基金投资智能顾问 — 启动入口',
    )
    sub = parser.add_subparsers(dest='cmd', help='子命令')

    # mcp
    p = sub.add_parser('mcp', help='启动 MCP Server（stdio）')
    p.set_defaults(func=cmd_mcp)

    # test
    p = sub.add_parser('test', help='跑测试')
    p.set_defaults(func=cmd_test)

    # check
    p = sub.add_parser('check', help='自检依赖/数据/配置')
    p.set_defaults(func=cmd_check)

    # voice（v10.2）
    p = sub.add_parser('voice', help='语音/文本交互循环（v10.2）')
    p.add_argument('--text', action='store_true', help='禁用语音识别，直接打字')
    p.add_argument('--no-tts', action='store_true', help='禁用语音播报，仅文字输出')
    p.set_defaults(func=cmd_voice)

    # kb（v11.0）
    p = sub.add_parser('kb', help='知识库同步 CLI（v11.0）：add-target/list-targets/remove-target/sync')
    p.add_argument('kb_args', nargs='*', help='透传给 kb_sync 的参数')
    p.set_defaults(func=cmd_kb)

    # mcp-bridge（v12.0）
    p = sub.add_parser('mcp-bridge',
                       help='外部 MCP 数据桥 CLI（v12.0）：check/list/add/remove/connect/query/nav')
    p.add_argument('bridge_args', nargs='*', help='透传给 mcp_data_bridge 的参数')
    p.set_defaults(func=cmd_mcp_bridge)

    # data（v12.1）
    p = sub.add_parser('data',
                       help='数据运维（v12.1）：status/audit/refresh/update/live-nav')
    p.add_argument('data_args', nargs=argparse.REMAINDER, help='透传给 data_ops 的参数')
    p.set_defaults(func=cmd_data)

    # quarterly（v12.2）
    p = sub.add_parser('quarterly',
                       help='季度持仓环比（v12.2）：review/moves/drift/activity/sentiment')
    p.add_argument('quarterly_args', nargs=argparse.REMAINDER,
                   help='透传给 quarterly_diff 的参数')
    p.set_defaults(func=cmd_quarterly)

    # products（v12.3）
    p = sub.add_parser('products',
                       help='产品筛选/排行/对比（v12.3）：screen/rank/compare/detail/update')
    p.add_argument('product_args', nargs=argparse.REMAINDER,
                   help='透传给 product_screener 的参数；update 走业绩数据刷新')
    p.set_defaults(func=cmd_products)

    # hub（v12.7）
    p = sub.add_parser('hub', help='统一投顾分析编排（v12.7）：fund/portfolio/allocate/advise/full')
    p.add_argument('hub_args', nargs=argparse.REMAINDER,
                   help='透传给 fund_analysis_hub 的参数')
    p.set_defaults(func=cmd_hub)

    # consistency（v12.6）
    p = sub.add_parser('consistency', help='发布前一致性校验（v12.6）')
    p.add_argument('--json', action='store_true', help='输出完整 JSON')
    p.add_argument('--strict', action='store_true', help='有失败项时退出码 1')
    p.set_defaults(func=cmd_consistency)

    # version
    p = sub.add_parser('version', help='显示版本')
    p.set_defaults(func=lambda a: print(f"fund-advisor v{_get_version()}"))

    args = parser.parse_args()

    if args.cmd is None:
        parser.print_help()
        return

    args.func(args)


if __name__ == '__main__':
    main()
