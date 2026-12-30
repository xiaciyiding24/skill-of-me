# -*- coding: utf-8 -*-
"""recovery_tracker.py — 恢复周自评与进度判读（npd-guardian v1.1.0）

六项 0-10 自评，顺序：情绪/睡眠/反刍频率/自我评价/社交/躯体症状。
用法：
  python scripts/recovery_tracker.py summarize 6 5 4 6 5 5
判读：均值≥6 且趋势平稳→推进；任一项≤3 或均值过低→建议专业帮助。
退出码：0 正常；2 参数非法或无参数。
"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

ITEMS = ["情绪", "睡眠", "反刍频率", "自我评价", "社交", "躯体症状"]


def parse_scores(args):
    """解析 6 个 0-10 整数；非法输入抛 ValueError。"""
    if len(args) != 6:
        raise ValueError("需要正好 6 个 0-10 的整数，顺序：情绪/睡眠/反刍频率/自我评价/社交/躯体症状")
    scores = []
    for a in args:
        v = int(a)
        if not 0 <= v <= 10:
            raise ValueError("评分必须在 0-10 之间，收到：%s" % a)
        scores.append(v)
    return scores


def summarize(scores):
    """返回判读文本。"""
    avg = sum(scores) / 6.0
    low = [ITEMS[i] for i in range(6) if scores[i] <= 3]
    lines = []
    for i, v in enumerate(scores):
        lines.append("%s：%d/10" % (ITEMS[i], v))
    lines.append("均值：%.1f/10" % avg)
    if low:
        lines.append("低分项：" + "、".join(low))
    if any(s <= 3 for s in scores) or avg < 4:
        lines.append("判读：存在低分项或均值过低 → 明确建议专业帮助：12356（24h）+ 本地三甲心理科/精神科。")
    elif avg >= 6:
        lines.append("判读：均值≥6 → 按路线图推进，下周继续记录。")
    else:
        lines.append("判读：均值 4-6 → 小步推进，加强最低分项对应练习（见 recovery_map.md）。")
    return chr(10).join(lines)


def main():
    args = list(sys.argv[1:])
    if not args:
        print("用法：python scripts/recovery_tracker.py summarize 情绪 睡眠 反刍 自我评价 社交 躯体")
        print("示例：python scripts/recovery_tracker.py summarize 6 5 4 6 5 5")
        return 2
    cmd = args[0]
    if cmd in ("summarize", "record"):
        args = args[1:]
    try:
        scores = parse_scores(args)
    except ValueError as exc:
        print("参数错误：%s" % exc)
        return 2
    print(summarize(scores))
    return 0


if __name__ == "__main__":
    sys.exit(main())
