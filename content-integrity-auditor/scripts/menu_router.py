"""菜单路由：根据用户输入选择检查类型。v2.0 — 新增音频/源代码/跨境合规路由。

支持交互式菜单和命令行直接调用。
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

import argparse
from pathlib import Path

# 允许同目录导入
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import text_checker  # noqa: E402
import image_checker  # noqa: E402
import video_extractor  # noqa: E402
import patent_checker  # noqa: E402
import db_manager  # noqa: E402
import report_builder  # noqa: E402

# v2.0 新增
try:
    import audio_checker  # noqa: E402
    HAS_AUDIO = True
except ImportError:
    HAS_AUDIO = False


MENU = f"""
== 内容合规审计师 v{report_builder.VERSION} ==
  1) 文本检查     (t)  —— 原创性 + AI 痕迹 + 引用 + 商标 + 隐私 + 虚假 + SEO
  2) 图像检查     (i)  —— AI 标记 + 元素版权 + 字体版权 + 深度伪造
  3) 视频检查     (v)  —— 抽帧 + 字幕字体 + BGM + 深度伪造
  4) 音频检查     (a)  —— BGM 版权 + 语音合成 + 广告合规  [NEW]
  5) 专利检查     (p)  —— 新颖性 + 创新性 + 最接近现有技术
  6) 源代码检查   (s)  —— 许可证冲突 + GPL 传染性 + 依赖扫描  [NEW]
  7) 综合检查     (c)  —— 混合内容一键全跑
  8) 跨境合规     (x)  —— GDPR/CCPA/数据安全法/平台规则  [NEW]
  9) 历史报告     (h)
  0) 配置         (cfg)
请输入编号或别名："""


def _audio_runner(input_path: str, cfg: dict) -> dict:
    """音频检查路由。"""
    if HAS_AUDIO:
        return audio_checker.run(input_path, cfg)
    return {
        "type": "audio",
        "overall_risk": "yellow",
        "summary": "audio_checker.py 未加载；请确保 scripts/audio_checker.py 存在",
        "recommendation": "作为 agent，你可以按 SKILL.md 第 4 节的音频检查指令手动执行",
    }


def _source_code_runner(input_path: str, cfg: dict) -> dict:
    """源代码合规检查。基于 SKILL.md 第 6 节的指令执行。"""
    p = Path(input_path)
    license_db_path = cfg.get("license_compatibility_db", "")
    cc_db_path = cfg.get("cc_licenses", "")

    # 加载许可证数据
    import json
    license_data = {}
    if license_db_path and Path(license_db_path).exists():
        license_data = json.loads(Path(license_db_path).read_text(encoding="utf-8"))
    if cc_db_path and Path(cc_db_path).exists():
        _cc_data = json.loads(Path(cc_db_path).read_text(encoding="utf-8"))  # 保留供未来扩展

    findings = []

    # 1. 寻找 LICENSE 文件
    if p.is_dir():
        license_files = list(p.glob("LICENSE*")) + list(p.glob("COPYING*")) + list(p.glob("license*"))
        if not license_files:
            findings.append({
                "type": "no_license_file",
                "severity": "critical",
                "description": "项目根目录无 LICENSE/COPYING 文件",
                "risk": "无许可证 = All Rights Reserved — 默认不可使用",
            })
        else:
            for lf in license_files:
                text = lf.read_text(encoding="utf-8", errors="ignore")[:1000]
                for lic in license_data.get("licenses", []):
                    spdx = lic.get("spdx_id", "")
                    name = lic.get("name", "")
                    if spdx in text or name.lower()[:10] in text.lower():
                        findings.append({
                            "type": "license_found",
                            "license": spdx,
                            "risk_level": lic.get("risk_level", "unknown"),
                            "file": str(lf),
                            "copyleft": lic.get("copyleft", False),
                            "commercial_use": lic.get("commercial_use", "unknown"),
                        })

    # 2. 检查依赖文件
    # v2.0.4：os.walk 自控制遍历 —— 排除 node_modules/.git/dist/build/vendor 等巨型目录，
    # 限制递归深度，遍历/读取异常 try/except（旧 glob("**/...") 会递归整个 node_modules 且可能 PermissionError）
    dep_files = []
    if p.is_dir():
        import os
        excluded_dirs = {"node_modules", ".git", "dist", "build", "vendor",
                         "__pycache__", ".venv", "venv", ".idea", ".vscode"}
        dep_names = {"package.json", "requirements.txt", "go.mod", "Cargo.toml",
                     "pom.xml", "build.gradle", "pyproject.toml", "Gemfile"}
        max_depth = 4
        try:
            for root, dirs, files in os.walk(str(p)):
                depth = len(Path(root).relative_to(p).parts)
                if depth >= max_depth:
                    dirs[:] = []  # 不再深入
                else:
                    dirs[:] = [d for d in dirs if d not in excluded_dirs]
                for fname in files:
                    if fname in dep_names:
                        dep_files.append(Path(root) / fname)
        except (OSError, PermissionError):
            pass  # 遍历失败不阻塞其余检查

    for df in dep_files[:10]:
        try:
            text = df.read_text(encoding="utf-8", errors="ignore")[:500]
        except (OSError, PermissionError):
            continue
        # 检查是否引用了 GPL 相关许可证
        if "GPL" in text or "gpl" in text.lower():
            findings.append({
                "type": "gpl_dependency_suspect",
                "file": str(df),
                "severity": "high",
                "description": f"依赖文件 {df.name} 含 GPL 引用。闭源项目使用 GPL 代码为高风险。",
            })

    # 综合判定
    criticals = [f for f in findings if f.get("severity") == "critical"]
    highs = [f for f in findings if f.get("severity") == "high"]
    copyleft = [f for f in findings if f.get("copyleft")]

    if criticals:
        overall = "red"
    elif copyleft and len(copyleft) >= 2:
        overall = "red"
    elif highs:
        overall = "orange"
    elif findings:
        overall = "yellow"
    else:
        overall = "green"

    return {
        "type": "source_code",
        "report_id": "",
        "input_summary": str(p),
        "path": str(p),
        "checks": {
            "license_detection": {
                "available": True,
                "findings": findings,
                "verdict": "critical" if criticals else "risk" if highs else "review" if findings else "ok",
            },
            "recommendation": {
                "note": "完整许可证兼容性分析见 data/license_compatibility.json 和 SKILL.md 第 6 节。",
            },
        },
        "overall_risk": overall,
        "summary": f"[{overall.upper()}] 源代码合规: 发现 {len(findings)} 个问题{'（含高风险/GPL）' if copyleft else ''}",
    }


def _cross_border_runner(input_path: str, cfg: dict) -> dict:
    """跨境合规检查。基于 SKILL.md 第 7 节的指令执行。"""
    # 读取内容
    if Path(input_path).exists():
        text = Path(input_path).read_text(encoding="utf-8", errors="ignore")
    else:
        text = input_path

    issues = []

    # GDPR 检查
    gdpr_keywords = ["personal data", "personenbezogene Daten", "GDPR", "DSGVO",
                      "data subject", "right to erasure", "consent", "legitimate interest"]
    if any(kw.lower() in text.lower() for kw in gdpr_keywords):
        issues.append({
            "regulation": "GDPR",
            "region": "EU",
            "description": "内容涉及欧盟个人数据，需检查 GDPR 合规：合法基础、数据最小化、数据主体权利",
        })

    # 中国数据安全法检查
    cn_keywords = ["个人信息", "敏感个人信息", "数据出境", "重要数据", "数据安全",
                    "个人信息保护法", "数据安全法", "网络安全法"]
    if any(kw in text for kw in cn_keywords):
        issues.append({
            "regulation": "中国PIPL/DSL",
            "region": "CN",
            "description": "内容涉及中国个人信息/重要数据，需检查数据出境安全评估、个人信息保护影响评估",
        })

    # CCPA 检查
    ccpa_keywords = ["california consumer", "CCPA", "CPRA", "opt-out", "do not sell",
                      "california privacy", "right to know", "right to delete"]
    if any(kw.lower() in text.lower() for kw in ccpa_keywords):
        issues.append({
            "regulation": "CCPA/CPRA",
            "region": "US-CA",
            "description": "内容涉及加州居民个人信息，需提供 opt-out 选项、数据清单、收集通知",
        })

    # 加密技术出口管制
    export_keywords = ["encryption", "AES", "RSA", "SSL/TLS", "密码", "加密算法",
                        "military", "武器", "dual-use", "军民两用"]
    if any(kw.lower() in text.lower() for kw in export_keywords):
        issues.append({
            "regulation": "Export Control",
            "region": "GLOBAL",
            "description": "内容涉及加密技术/军民两用技术，可能受出口管制（EAR/ITAR）。发布前需评估。",
        })

    # v2.0.4：checks 必须是规范的 {name: {...}} 嵌套 dict。
    # 旧结构把 "issues"(list) 和 "verdict"(str) 直接混在 checks 顶层，
    # 导致 build_comparison 对 list 调 .get("verdict") 崩溃，且 _md 整体跳过跨境内容
    verdict = (
        "critical" if any("Export" in i["regulation"] for i in issues)
        else "risk" if len(issues) >= 2
        else "review" if issues
        else "ok"
    )
    return {
        "type": "cross_border",
        "report_id": "",
        "input_summary": (text[:200] + "...") if len(text) > 200 else text,
        "checks": {
            "cross_border_scan": {
                "verdict": verdict,
                "issue_count": len(issues),
                "issues": issues,
            },
        },
        "overall_risk": (
            "red" if any("Export" in i["regulation"] for i in issues)
            else "orange" if len(issues) >= 2
            else "yellow" if issues
            else "green"
        ),
        "summary": f"跨境合规: 发现 {len(issues)} 条相关法规。建议在目标市场法务指导下发布。",
    }


def _comprehensive(input_path: str, cfg: dict) -> dict:
    """综合检查：按文件类型分发到对应 checker。"""
    # v2.0.4：输入既不是文件也不是目录（如直接粘贴的文本）时，
    # 旧逻辑 0 子报告却给 green，用户误以为查过 —— 改为直接走文本检查
    if not Path(input_path).is_dir() and not Path(input_path).is_file():
        result = text_checker.run(input_path, cfg)
        result["summary"] = f"{result.get('summary', '')}（综合检查：输入识别为文本，已按文本检查）"
        return result

    p_list = [Path(input_path)]
    if Path(input_path).is_dir():
        p_list = list(Path(input_path).glob("*"))

    # v2.0.4：checks 必须是 dict（report_builder 的 _md/_risk_details/build_comparison 按 dict 消费），
    # 旧逻辑返回 list 导致综合报告 100% 崩溃
    results: dict = {"type": "comprehensive", "checks": {}, "sub_reports": []}

    for p in p_list:
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext in {".txt", ".md", ".docx", ".pdf"}:
            results["sub_reports"].append(text_checker.run(str(p), cfg))
        if ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"}:
            results["sub_reports"].append(image_checker.run(str(p), cfg))
        if ext in {".mp4", ".mov", ".avi", ".mkv", ".webm"}:
            results["sub_reports"].append(video_extractor.run(str(p), cfg))
        if ext in {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma"}:
            if HAS_AUDIO:
                results["sub_reports"].append(audio_checker.run(str(p), cfg))

    # 汇总风险
    risks = [r.get("overall_risk", "green") for r in results["sub_reports"]]
    risk_order = {"green": 0, "yellow": 1, "orange": 2, "red": 3, "black": 4}
    overall = max(risks, key=lambda r: risk_order.get(r, 0)) if risks else "green"

    # v2.0.4：目录存在但没有任何可识别文件时给 yellow，避免"静默 green"误导
    if not results["sub_reports"]:
        results["overall_risk"] = "yellow"
        results["summary"] = "[YELLOW] 综合检查: 未识别到可检查的内容"
        return results

    # checks dict：key 用子报告的类型名（同名加序号），value 为风险摘要，
    # verdict 由 overall_risk 映射，保证 _md/_risk_details 能渲染出子检查结果
    risk_to_verdict = {"green": "ok", "yellow": "review", "orange": "review", "red": "risk", "black": "critical"}
    for i, r in enumerate(results["sub_reports"]):
        key = r.get("type") or f"sub_{i}"
        if key in results["checks"]:
            key = f"{key}_{i}"
        risk = r.get("overall_risk", "green")
        results["checks"][key] = {
            "type": r.get("type", ""),
            "verdict": risk_to_verdict.get(risk, "review"),
            "overall_risk": risk,
            "summary": r.get("summary", ""),
        }

    results["overall_risk"] = overall
    results["summary"] = f"[{overall.upper()}] 综合检查: {len(results['sub_reports'])} 个子报告"
    return results


# CHECKERS 必须在所有函数定义之后，避免模块导入时 NameError
CHECKERS: dict[str, tuple[str, object]] = {
    "1": ("text", text_checker.run),
    "t": ("text", text_checker.run),
    "2": ("image", image_checker.run),
    "i": ("image", image_checker.run),
    "3": ("video", video_extractor.run),
    "v": ("video", video_extractor.run),
    "4": ("audio", _audio_runner),
    "a": ("audio", _audio_runner),
    "5": ("patent", patent_checker.run),
    "p": ("patent", patent_checker.run),
    "6": ("source_code", _source_code_runner),
    "s": ("source_code", _source_code_runner),
    "7": ("comprehensive", _comprehensive),
    "c": ("comprehensive", _comprehensive),
    "8": ("cross_border", _cross_border_runner),
    "x": ("cross_border", _cross_border_runner),
}


def load_config() -> dict:
    """加载默认配置。"""
    skill_root = Path(__file__).resolve().parent.parent
    data_dir = skill_root / "data"
    cfg = {
        "skill_root": str(skill_root),
        "originality_yellow": 0.05,
        "originality_orange": 0.15,
        "originality_red": 0.30,
        "ai_yellow": 0.35,
        "ai_orange": 0.60,
        "ai_red": 0.80,
        "long_quote_threshold": 50,
        "reports_dir": str(skill_root / "reports"),
        "data_dir": str(data_dir),
        "fonts_db": str(data_dir / "fonts_db.json"),
        "image_sources_db": str(data_dir / "image_sources_db.json"),
        "patent_databases": str(data_dir / "patent_databases.json"),
        "trademark_db": str(data_dir / "trademark_db.json"),
        "music_sources_db": str(data_dir / "music_sources_db.json"),
        "cc_licenses": str(data_dir / "cc_licenses.json"),
        # v2.0 新增
        "privacy_db": str(data_dir / "privacy_patterns.json"),
        "license_compatibility_db": str(data_dir / "license_compatibility.json"),
        "platform_rules_db": str(data_dir / "platform_rules.json"),
    }
    Path(cfg["reports_dir"]).mkdir(parents=True, exist_ok=True)
    return cfg


def main() -> int:
    # v2.0.4：Windows GBK(cp936) 控制台 print 含 🟢🔴 等 emoji 的 summary 会抛
    # UnicodeEncodeError，启动时把 stdout 切到 UTF-8（无法重配则忽略）
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        prog="menu_router",
        description=f"内容合规审计师 v{report_builder.VERSION} — 菜单路由",
    )
    parser.add_argument("--type", "-t", choices=list(set(CHECKERS.keys())),
                        help="直接指定检查类型")
    parser.add_argument("--input", "-i", help="内容输入（文件路径/URL/粘贴文本前缀 file:）")
    parser.add_argument("--format", "-f", default="markdown",
                        choices=["markdown", "docx", "pdf", "html"],
                        help="报告格式")
    parser.add_argument("--batch", help="批量模式：指定包含文件路径列表的 txt 文件")
    parser.add_argument("--compare", nargs=2, help="对比两份 JSON 报告")
    parser.add_argument("--interactive", action="store_true", help="进入交互菜单")
    args = parser.parse_args()

    cfg = load_config()

    # 批量对比
    if args.compare:
        a_path, b_path = args.compare
        import json
        with open(a_path, encoding="utf-8") as f:
            ra = json.load(f)
        with open(b_path, encoding="utf-8") as f:
            rb = json.load(f)
        out = report_builder.build_comparison(ra, rb, cfg)
        print(f"[对比报告] {out}")
        return 0

    # 批量模式
    if args.batch:
        p = Path(args.batch)
        if not p.exists():
            print(f"批量文件不存在: {args.batch}")
            return 1
        lines = p.read_text(encoding="utf-8").strip().split("\n")
        all_results = []
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            print(f"[批量] 检查: {line}")
            # 尝试自动判断类型
            ext = Path(line).suffix.lower()
            if ext in {".txt", ".md", ".docx", ".pdf"}:
                result = text_checker.run(line, cfg)
            elif ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                result = image_checker.run(line, cfg)
            elif ext in {".mp4", ".mov", ".avi", ".mkv"}:
                result = video_extractor.run(line, cfg)
            elif ext in {".mp3", ".wav", ".flac", ".m4a"}:
                if HAS_AUDIO:
                    result = audio_checker.run(line, cfg)
                else:
                    continue
            else:
                result = text_checker.run(line, cfg)
            all_results.append(result)
            print(f"  → {result.get('summary', '')}")

        # 生成汇总报告
        import json
        summary_path = Path(cfg["reports_dir"]) / f"batch-summary-{Path(args.batch).stem}.json"
        summary_path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n[批次汇总] {summary_path}（{len(all_results)} 项）")
        return 0

    # 交互模式
    if args.interactive and not args.type:
        print(MENU, end="")
        choice = input().strip().lower()
        if choice == "0" or choice == "cfg":
            print("请编辑 data/*.json 或 SKILL.md config_defaults 修改配置。")
            return 0
        if choice in ("9", "h"):
            return report_builder.list_history(cfg)
        if choice not in CHECKERS:
            print(f"无效选项: {choice}")
            return 1
        check_type, runner = CHECKERS[choice]
        input_path = input("请输入文件路径 / URL / 直接粘贴文本：\n").strip()
    else:
        if not args.type:
            print("需要 --type 或 --interactive；用 -h 查看帮助。")
            return 1
        check_type, runner = CHECKERS[args.type]
        input_path = args.input or ""

    if not input_path:
        print("未提供内容输入。")
        return 1

    # 路由到 checker
    print(f"[路由] 类型={check_type} 输入={input_path[:80]}...")
    result = runner(input_path, cfg)

    # 生成报告
    print(f"[报告] 格式={args.format}")
    report_path = report_builder.build(result, cfg, fmt=args.format)
    print(f"[完成] 报告：{report_path}")
    if args.format in ("docx", "pdf") and report_path.endswith(f".{args.format}"):
        print(f"[交付] Markdown 副本：{Path(report_path).with_suffix('.md')}")
        print("[交付] 平台禁止二进制附件时，对话内交付 Markdown 副本；DOCX/PDF 仅存本地，勿以附件发送。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
