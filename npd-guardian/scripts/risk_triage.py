# -*- coding: utf-8 -*-
"""risk_triage.py — 风险四级分级与热线转介（npd-guardian v1.1.0）

输入：对话文本（stdin）。输出：风险等级（绿/黄/橙/红）+ 判断依据 + 建议动作。
绿=普通冲突；黄=明确贬低指责情感勒索；橙=威胁/系统操纵；红=暴力威胁/跟踪/自伤自杀信号。
用法：
  python scripts/risk_triage.py < chat.txt
  echo "他说同归于尽" | python scripts/risk_triage.py
退出码：0 正常（含未命中）；2 无输入。
"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

RED_KWS = ["想死", "不想活了", "自杀", "结束生命", "结束一切", "割腕", "跳楼",
           "上吊", "吃安眠药", "烧炭", "卧轨", "掐脖", "掐死", "勒死",
           "同归于尽", "死亡威胁"]
ORANGE_KWS = ["曝光", "毁掉你", "让你好看", "断绝关系", "净身出户",
              "让大家都看看", "疯子", "精神病", "威胁我", "经济控制",
              "拉黑你全家"]
YELLOW_KWS = ["废物", "没用", "丢人", "蠢", "白眼狼", "不孝", "白养",
              "你太敏感", "记错", "没说过", "钻牛角尖", "想多了",
              "我都是为你好", "对得起我", "容易吗", "你看人家", "连我妈都"]


def triage(text):
    """返回 (level, evidence, advice)。就高不就低。"""
    def hits(kws):
        return [k for k in kws if k in text]

    red = hits(RED_KWS)
    orange = hits(ORANGE_KWS)
    yellow = hits(YELLOW_KWS)
    if red:
        return ("红", red,
                "立即进入危机流程：直接询问、评估、安全确认，然后 12356（24h）/110/120；"
                "家暴告知证据保全与《反家庭暴力法》人身安全保护令。")
    if orange:
        return ("橙", orange,
                "安全预案+支持人知情；证据保全走合法渠道；威胁类信号必须回应。")
    if yellow:
        return ("黄", yellow,
                "常规应对方案（灰岩/界限/三档话术）+ 周自评盯紧睡眠与自我评价两项。")
    return ("绿", [], "普通冲突，常规解读即可；如实反馈，含用户自身可调整的部分（若有）。")


def main():
    text = sys.stdin.read()
    if not text.strip():
        print("用法：python scripts/risk_triage.py < chat.txt")
        return 2
    level, ev, advice = triage(text)
    print("风险等级：%s" % level)
    if ev:
        print("判断依据关键词：%s" % "、".join(ev))
    print("建议动作：%s" % advice)
    print("热线：12356（全国心理援助热线，24 小时）；紧急 110/120。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
