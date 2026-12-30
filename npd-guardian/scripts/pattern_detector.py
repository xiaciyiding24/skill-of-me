# -*- coding: utf-8 -*-
"""pattern_detector.py — 操纵模式启发式检测器（npd-guardian v1.1.0）

输入：文本（stdin 或 pipe），输出：命中模式清单 + 计数 + 证据句位置。
启发式关键词仅做初筛，最终标注以 agent 结合上下文的判断为准。
用法：
  python scripts/pattern_detector.py < chat.txt
  echo "你太敏感了" | python scripts/pattern_detector.py
  type chat.txt | python scripts/pattern_detector.py
退出码：0 正常（含未命中）；2 无输入。
"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 每个模式：名称 + 关键词组（中文为主，少量高频英文变体）
PATTERNS = {
    "煤气灯效应": ["记错", "没说过", "你太敏感", "钻牛角尖", "想多了", "臆想",
                "你自己的问题", "做梦", "凭空捏造"],
    "贬低打压": ["废物", "没用", "丢人", "就你这", "你也配", "脑子", "蠢",
              "一无是处", "谁要你", "白痴", "智商"],
    "爱轰炸": ["最懂我", "这辈子只", "命里注定", "非你不娶", "非你不嫁",
             "我们的未来", "一见如故", "灵魂伴侣"],
    "回吸": ["我变了", "我改了", "真的知道错了", "再给我一次", "重新开始",
           "我生病了", "住院", "为你买的"],
    "DARVO": ["你凭什么", "我才是受害者", "你冤枉我", "你才让我失望",
             "你这样让我寒心"],
    "三角化": ["你看人家", "别人家的", "连我妈都", "我前任", "我前女友",
             "我前妻", "怎么不学学"],
    "飞猴": ["他让我来问", "他说你最近", "他挺爱你的", "你去哄哄",
           "少说两句", "他就是那个脾气"],
    "间歇性强化": ["凌晨", "突然很想你", "半夜发消息", "忽冷忽热"],
    "冷战/断崖": ["已读不回", "懒得回", "就这样吧", "你自己想", "随便你",
               "爱咋咋"],
    "投射": ["你就是算计", "你就是图", "你就是装", "别装了"],
    "翻旧账": ["去年", "前年", "2020", "2021", "2022", "2023", "永远都是",
             "每次都这", "还有那次"],
    "泼脏水": ["疯子", "心理治疗", "精神病", "情绪不稳定", "让大家都看看"],
    "道德绑架/卖惨": ["我都是为你好", "对得起我", "我容易吗", "我付出",
                  "白眼狼", "不孝", "白养", "养你这么大", "我身体不好"],
    "关心式贬低": ["我这人直", "说话难听但", "别人我还不说", "为你好",
                "忠言逆耳", "现实点"],
    "威胁施压": ["分手", "滚", "断绝关系", "曝光", "让你好看", "毁掉你",
               "经济", "拿走", "净身出户"],
}

RISK_HINT = {
    "威胁施压": "橙/红——出现威胁时优先安全评估（risk_triage.py）",
    "泼脏水": "橙——先对核心关系网陈述事实一次",
    "冷战/断崖": "黄——不追逐，发一条界限信息后停止",
    "道德绑架/卖惨": "黄——承接情绪不承接指令",
}


def detect(text):
    """返回 [{pattern, hits, count, samples}]，按命中次数降序。"""
    results = []
    for name, kws in PATTERNS.items():
        hits = []
        for kw in kws:
            idx = 0
            while True:
                i = text.find(kw, idx)
                if i < 0:
                    break
                start = max(0, i - 12)
                end = min(len(text), i + len(kw) + 12)
                hits.append({"kw": kw, "pos": i,
                             "ctx": text[start:end].replace(chr(10), " ")})
                idx = i + len(kw)
                if len(hits) >= 5:
                    break
            if len(hits) >= 5:
                break
        if hits:
            results.append({
                "pattern": name,
                "count": len(hits),
                "samples": hits[:5],
                "risk_hint": RISK_HINT.get(name, ""),
            })
    results.sort(key=lambda r: -r["count"])
    return results


def main():
    text = sys.stdin.read()
    if not text.strip():
        print("用法：python scripts/pattern_detector.py < chat.txt")
        return 2
    res = detect(text)
    if not res:
        print("未命中已知操纵模式关键词（不代表没有操纵，请结合上下文人工判断）。")
        return 0
    print("命中 %d 个模式：" % len(res))
    for r in res:
        print("- [%s] %s 次 | %s" % (r["pattern"], r["count"], r["risk_hint"] or "常规应对"))
        for s in r["samples"][:3]:
            print("    …%s…" % s["ctx"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
