# -*- coding: utf-8 -*-
"""
语音交互模块（v10.2）— 零依赖语音/文本交互循环。

设计（与 stock-researcher/wechat-analyzer 同族）：
  - TTS 三级降级：pyttsx3 → Windows SAPI（PowerShell 5.1 System.Speech）→ 终端打印
  - STT 三级降级：vosk → Windows SAPI 听写 → 打字输入（--text 直接打字）
  - parse_voice_command：口语指令解析（持仓体检/调仓/优化/目标跟踪/预测/经理/检视/帮助/退出）
  - VoiceAdvisorChat：对话循环，executor 可注入（测试友好，默认执行器懒加载各分析模块）
  - summarize_for_speech：播报文本压缩（去表格/符号，适配 TTS）

入口：python -m fund_advisor voice [--text] [--no-tts]
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, Optional

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

__all__ = [
    "speak", "listen_once", "summarize_for_speech",
    "parse_voice_command", "VoiceAdvisorChat", "default_execute",
]

HELP_TEXT = (
    "我是基金投资语音顾问，可以说：\n"
    "· 查一下我的持仓 / 组合健康度怎么样（持仓体检）\n"
    "· 要不要调仓（调仓建议）\n"
    "· 帮我优化组合（组合优化）\n"
    "· 目标进度怎么样 / 离目标还差多少（目标跟踪）\n"
    "· 我的组合接下来会涨吗（涨跌预测）\n"
    "· 谁在管这只基金（基金经理）\n"
    "· 生成本周检视（投后检视）\n"
    "· 帮助 / 退出"
)


# ── TTS / STT ──────────────────────────────────────────────

def _tts_sapi(text: str) -> bool:
    """Windows PowerShell 5.1 调 System.Speech（零依赖）"""
    if sys.platform != "win32":
        return False
    safe = text.replace("'", "''")
    ps = ("Add-Type -AssemblyName System.Speech; "
          f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       check=False, timeout=60, capture_output=True)
        return True
    except Exception:
        return False


def speak(text: str, tts_enabled: bool = True) -> None:
    print(text)
    if not tts_enabled or not text.strip():
        return
    try:
        import pyttsx3  # 可选升级
        eng = pyttsx3.init()
        eng.say(text)
        eng.runAndWait()
        return
    except Exception:
        pass
    _tts_sapi(summarize_for_speech(text, max_chars=300))


def listen_once(timeout: int = 6) -> Optional[str]:
    """听写一句。vosk → SAPI 均不可用时返回 None（由调用方降级打字）"""
    try:
        import vosk  # noqa: F401
        # vosk 需模型文件，未配置视为不可用
        raise ImportError("vosk 模型未配置")
    except Exception:
        pass
    if sys.platform == "win32":
        ps = ("Add-Type -AssemblyName System.Speech; "
              "$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
              "$r.SetInputToDefaultAudioDevice(); "
              "$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
              f"$res = $r.Recognize((New-TimeSpan -Seconds {int(timeout)})); "
              "if ($res) { $res.Text }")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                               check=False, timeout=timeout + 15,
                               capture_output=True, text=True, encoding="utf-8")
            out = (r.stdout or "").strip()
            if out:
                return out
        except Exception:
            pass
    return None


def summarize_for_speech(text: str, max_chars: int = 400) -> str:
    """TTS 友好压缩：去表格线/emoji/多余空白"""
    t = re.sub(r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF]", "", text)
    t = re.sub(r"[|┌┬┐├┼┤└┴┘─━]+", "，", t)
    t = re.sub(r"[#>*`]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"[，。；、]{2,}", "，", t)
    if len(t) > max_chars:
        t = t[:max_chars] + "，后面内容已省略。"
    return t


# ── 口语指令解析 ──────────────────────────────────────────────

def parse_voice_command(text: str) -> Dict:
    """口语指令 → 意图字典 {intent, echo, ...}。

    意图（优先级从上到下）：exit / help / portfolio_check / rebalance /
    optimize / goal / predict / manager / review / unknown
    """
    s = (text or "").strip()
    low = s.lower()
    if not s:
        return {"intent": "unknown", "echo": "没听清，请再说一次，或说“帮助”。"}
    if re.search(r"(退出|再见|拜拜|结束|quit|exit)", low):
        return {"intent": "exit", "echo": "好的，再见！"}
    if re.search(r"(帮助|怎么用|能干什么|功能|help|\?)", low):
        return {"intent": "help", "echo": HELP_TEXT}
    if re.search(r"(调仓|再平衡|换仓|要不要动|该不该卖|该不该买)", s):
        return {"intent": "rebalance", "echo": "好的，我看看当前组合的调仓信号。"}
    if re.search(r"(优化|重新配置|配置优化|权重优化)", s):
        return {"intent": "optimize", "echo": "好的，我来跑一次组合优化。"}
    if re.search(r"(目标|进度|离目标|差多少|里程碑)", s):
        return {"intent": "goal", "echo": "好的，我查一下投资目标进度。"}
    if re.search(r"(持仓|体检|健康|诊断|检查一下|看看我的)", s):
        return {"intent": "portfolio_check", "echo": "好的，正在做持仓体检。"}
    if re.search(r"(预测|会涨|会跌|接下来|走势|涨跌)", s):
        return {"intent": "predict", "echo": "好的，我预测一下组合走势。"}
    if re.search(r"(经理|谁在管|管理人)", s):
        return {"intent": "manager", "echo": "好的，我查一下基金经理信息。"}
    if re.search(r"(检视|周报|月报|报告)", s):
        return {"intent": "review", "echo": "好的，我生成本期投后检视。"}
    return {"intent": "unknown",
            "echo": "这个我没听懂。说“帮助”可以看看我会什么。"}


# ── 默认执行器 ──────────────────────────────────────────────

def _load_client_holdings(client_id: str = "default"):
    """读取客户持仓；数据缺失返回 []（诚实降级）"""
    try:
        from fund_advisor_paths import DATA_DIR, normalize_holdings
        p = Path(DATA_DIR) / "holdings_database.json"
        if not p.exists():
            return []
        import json
        data = json.loads(p.read_text(encoding="utf-8"))
        items = normalize_holdings(data)
        if client_id:
            mine = [h for h in items
                    if str(h.get("client_id", h.get("user_id", "default"))) == client_id]
            if mine:
                return mine
        return items
    except Exception:
        return []


def default_execute(cmd: Dict, client_id: str = "default") -> str:
    """默认意图执行器：懒加载各分析模块，数据缺失诚实降级"""
    intent = cmd.get("intent", "unknown")
    holdings = _load_client_holdings(client_id)

    if intent == "help":
        return cmd["echo"]
    if intent == "exit":
        return cmd["echo"]

    if intent == "portfolio_check":
        if not holdings:
            return ("当前没有导入持仓数据。可以先说“导入持仓”，"
                    "或运行 python scripts/update_data.py full 重建数据。")
        try:
            from client_manager.position_tracker import quick_position_analysis
            res = quick_position_analysis(holdings)
            return f"持仓体检完成：共 {len(holdings)} 笔。要点：{str(res)[:300]}"
        except Exception as e:
            return f"持仓体检失败：{type(e).__name__}: {e}"

    if intent == "rebalance":
        try:
            from portfolio_rebalancer import PortfolioRebalancer, \
                format_rebalance_report
            rep = PortfolioRebalancer().generate_rebalance_report(client_id)
            if not rep or rep.get("error"):
                return "暂无基线持仓，无法给出调仓建议。请先确认持仓基线（confirm_baseline）。"
            return format_rebalance_report(rep)
        except Exception as e:
            return f"调仓分析失败：{type(e).__name__}: {e}"

    if intent == "optimize":
        get_nav_series = None
        try:
            from data_collection.nav_cache import get_nav_series  # type: ignore
        except Exception:
            try:
                from nav_cache import get_nav_series  # type: ignore
            except Exception:
                get_nav_series = None
        codes = sorted({str(h.get("fund_code", "")) for h in holdings
                        if h.get("fund_code")})[:5]
        if not codes or get_nav_series is None:
            return ("组合优化需要净值历史。请先导入持仓并缓存净值"
                    "（nav_cache.warm_cache），或改用 --text 模式查询帮助。")
        try:
            series = []
            ok_codes = []
            for c in codes:
                nav = get_nav_series(c)
                if nav and len(nav) >= 10:
                    rets = [nav[i] / nav[i - 1] - 1 for i in range(1, len(nav))]
                    series.append(rets)
                    ok_codes.append(c)
            if len(series) < 2:
                return "净值样本不足，无法优化。请先缓存更多净值数据。"
            try:
                from analysis.portfolio_enhancer import quick_optimize, format_optimize_report
            except Exception:
                from portfolio_enhancer import quick_optimize, format_optimize_report
            # v10.3: 净值序列为日频收益，年化因子须用 252（默认 12 是月度口径，
            # 会把年化收益/波动低估一个数量级）
            return format_optimize_report(
                quick_optimize(series, method="mvo", ann_periods=252), ok_codes)
        except Exception as e:
            return f"组合优化失败：{type(e).__name__}: {e}"

    if intent == "goal":
        try:
            from fund_advisor_paths import DATA_DIR
            from goal_tracker import GoalTracker, format_goal_report
            tracker = GoalTracker(persist_path=Path(DATA_DIR) / "goals.json")
            goals = tracker.list_goals()
            if not goals:
                return ("还没有设定投资目标。可以在 data/goals.json 添加，"
                        "例如目标金额 100 万、截止 2030-12-31。")
            rep = tracker.report(goals[0]["name"])
            return format_goal_report(rep)
        except Exception as e:
            return f"目标跟踪查询失败：{type(e).__name__}: {e}"

    if intent == "predict":
        if not holdings:
            return "当前没有持仓数据，无法预测。请先导入持仓。"
        try:
            from fund_predictor import FundPredictor
            pred = FundPredictor().predict_portfolio(holdings)
            return f"组合预测：{str(pred)[:300]}（仅供学习参考）"
        except Exception as e:
            return f"预测失败：{type(e).__name__}: {e}"

    if intent == "manager":
        try:
            from client_manager.manager_persona import build_persona  # type: ignore
            return "基金经理查询：请提供经理姓名（本版本语音入口建议走 MCP query_manager 工具）。"
        except Exception:
            return "基金经理查询建议使用 MCP 工具 query_manager。"

    if intent == "review":
        try:
            from review_engine import weekly_review  # type: ignore
            return "投后检视：数据就绪时走 MCP generate_review_report 工具，本期先查“持仓体检”。"
        except Exception:
            return "投后检视建议使用 MCP 工具 generate_review_report。"

    return cmd.get("echo", "没听懂，说“帮助”看看我会什么。")


# ── 对话循环 ──────────────────────────────────────────────

class VoiceAdvisorChat:
    """语音/文本对话循环。

    executor: Callable[[cmd_dict], str]，默认 default_execute（测试可注入）。
    """

    def __init__(self, tts: bool = True, use_stt: bool = True,
                 executor: Optional[Callable[[Dict], str]] = None,
                 client_id: str = "default"):
        self.tts = tts
        self.use_stt = use_stt
        self.client_id = client_id
        self._executor = executor

    def _execute(self, cmd: Dict) -> str:
        if self._executor is not None:
            return self._executor(cmd)
        return default_execute(cmd, client_id=self.client_id)

    def run(self, max_turns: int = 100) -> None:
        speak("你好，我是基金投资语音顾问。说“帮助”查看指令，说“退出”结束。",
              tts_enabled=self.tts)
        for _ in range(max_turns):
            text = None
            if self.use_stt:
                text = listen_once()
            if text is None:
                try:
                    text = input("\n🎤 请说（打字亦可）> ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
            if not text:
                continue
            cmd = parse_voice_command(text)
            if cmd["intent"] == "exit":
                speak(cmd["echo"], tts_enabled=self.tts)
                break
            reply = self._execute(cmd)
            speak(reply, tts_enabled=self.tts)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    chat = VoiceAdvisorChat(
        tts="--no-tts" not in args,
        use_stt="--text" not in args,
    )
    chat.run()


if __name__ == "__main__":
    main()
