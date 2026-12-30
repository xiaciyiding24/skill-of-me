# -*- coding: utf-8 -*-
"""语音交互入口：边聊边排盘。

零依赖分层设计（逐级降级，任何环境都可用）：
- TTS：pyttsx3（可选）→ PowerShell System.Speech（系统自带）→ 终端打印
- STT：speech_recognition+Google（可选，需网）→ input() 文本输入
- 所有信息均可「说」或「打字」完成；speak/listen 全部可注入，方便测试。

会话流：欢迎 → 性别 → 生辰（口语皆可，歧义反问）→ 出生地 → 排盘播报 →
推演档位 → 分域播报 → 风水（现居+坐向）→ 循环问答/退出。

用法：
  python bazi_voice.py                 # 语音/文字会话
  python bazi_voice.py --no-tts        # 静音模式（纯文字）
  python bazi_voice.py --demo          # 演示模式（不依赖麦克风，脚本化对话）
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bazi"))

import pillar as P          # noqa: E402
import analysis as A        # noqa: E402
import dayun as D           # noqa: E402
import fortune as F         # noqa: E402
import fengshui as FS       # noqa: E402
import lifestyle as LST     # noqa: E402
import plain as PL          # noqa: E402
import fuzzy as FZ          # noqa: E402

_PS_EXE = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"


# ============================================================
# 1. TTS / STT 引擎（可注入）
# ============================================================

class VoiceIO:
    """语音输入输出，逐级降级；speak_fn/listen_fn 可注入测试。"""

    def __init__(self, tts=True):
        self.tts_enabled = tts
        self.tts_engine = None       # 'pyttsx3' / 'powershell' / 'none'
        self._engine_obj = None
        self._recognizer = None
        if tts:
            self._init_tts()
        self._init_stt()

    def _init_tts(self):
        try:
            import pyttsx3  # noqa
            self.tts_engine = "pyttsx3"
            self._engine_obj = pyttsx3.init()
            for v in self._engine_obj.getProperty("voices"):
                nm = getattr(v, "name", "") or ""
                if any(k in nm for k in ("Huihui", "Yaoyao", "Kangkang",
                                         "zh", "Chinese")):
                    self._engine_obj.setProperty("voice", v.id)
                    break
            return
        except Exception:
            pass
        # PowerShell System.Speech 探测
        try:
            r = subprocess.run(
                [_PS_EXE, "-NoProfile", "-Command",
                 "Add-Type -AssemblyName System.Speech;"
                 "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                 "$s.SetOutputToDefaultAudioDevice();$s.Rate=0;"
                 "($s.GetInstalledVoices() | ForEach-Object {$_.VoiceInfo.Name}) -join ','"],
                capture_output=True, timeout=15)
            voices = r.stdout.decode("gbk", "ignore")
            self.tts_engine = "powershell"
            self._ps_voice = None
            for cand in ("Huihui", "Yaoyao", "Kangkang", "Hanhan"):
                if cand in voices:
                    self._ps_voice = cand
                    break
            return
        except Exception:
            pass
        self.tts_engine = "none"

    def _init_stt(self):
        try:
            import speech_recognition  # noqa
            self._recognizer = speech_recognition
        except Exception:
            self._recognizer = None

    # ---------- 输出 ----------
    def speak(self, text, also_print=True):
        clean = re.sub(r"[|#*>`_\[\]()【】]", " ", text)
        clean = re.sub(r"\s+", " ", clean).strip()
        if also_print:
            print(clean)
        if not self.tts_enabled or self.tts_engine == "none" or not clean:
            return
        try:
            if self.tts_engine == "pyttsx3":
                self._engine_obj.say(clean[:600])
                self._engine_obj.runAndWait()
            elif self.tts_engine == "powershell":
                esc = clean[:600].replace("'", "''")
                voice_cmd = ""
                if getattr(self, "_ps_voice", None):
                    voice_cmd = "$s.SelectVoice('{}');".format(self._ps_voice)
                subprocess.run(
                    [_PS_EXE, "-NoProfile", "-Command",
                     "Add-Type -AssemblyName System.Speech;"
                     "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                     f"$s.SetOutputToDefaultAudioDevice();{voice_cmd}"
                     f"$s.Rate=0;$s.Speak('{esc}')"],
                    capture_output=True, timeout=60)
        except Exception:
            pass

    # ---------- 输入 ----------
    def listen(self, prompt_text):
        """先尝试麦克风识别，失败回落打字。"""
        self.speak(prompt_text)
        if self._recognizer is not None:
            try:
                import speech_recognition as sr
                with sr.Microphone() as source:
                    print("（请说话…）")
                    audio = self._recognizer.listen(source, timeout=6,
                                                    phrase_time_limit=12)
                text = self._recognizer.recognize_google(audio, language="zh-CN")
                print(f"（听到：{text}）")
                return text
            except Exception:
                print("（未听清，请直接打字）")
        try:
            return input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return "退出"


# ============================================================
# 2. 对话式语义解析（复用排盘解析器 + 少量口语意图）
# ============================================================

_GENDER_WORDS = {"男": "male", "男性": "male", "男生": "male", "男孩": "male",
                 "先生": "male", "我是男的": "male", "我是男生": "male",
                 "女": "female", "女性": "female", "女生": "female",
                 "女孩": "female", "女士": "female", "我是女的": "female",
                 "我是女生": "female"}


def parse_gender(text):
    t = text.replace(" ", "")
    for k, v in _GENDER_WORDS.items():
        if k in t:
            return v
    # 中英混排时 \b 词边界会失效（“我是female”）；且 female 含 male 子串，须先判女
    if re.search(r"female", t, re.I):
        return "female"
    if re.search(r"male", t, re.I):
        return "male"
    return None


_RANGE_WORDS = [("当年", "year"), ("今年", "year"), ("一年", "year"),
                ("三年", "3y"), ("近三年", "3y"),
                ("十年", "10y"), ("二十年", "20y"),
                ("一生", "life"), ("一辈子", "life"), ("终身", "life"),
                ("全部", "all"), ("都要", "all"), ("全算", "all")]


def parse_range(text):
    for k, v in _RANGE_WORDS:
        if k in text:
            return v
    return None


def parse_yes_no(text):
    t = text.replace(" ", "")
    if re.search(r"不用|不要|没有|算了|跳过|否|不用了|no", t, re.I):
        return False
    if re.search(r"要|好|是|对|可以|想|看看|测|请|yes|ok", t, re.I):
        return True
    return None


# ============================================================
# 3. 会话编排
# ============================================================

class BaziSession:
    def __init__(self, vio):
        self.vio = vio

    # ---- 逐项收集 ----
    def ask_gender(self):
        while True:
            g = parse_gender(self.vio.listen("请问您是男是女？"))
            if g:
                return g
            self.vio.speak("没听清性别，请说『男』或『女』。")

    def ask_birth(self, gender):
        cal_hint = "公历还是农历都可以"
        while True:
            raw = self.vio.listen(
                f"请说出您的出生日期和时辰，{cal_hint}。"
                f"例如：1990年8月15日早上7点半，或农历1990年六月廿五子时。"
                f"记不清时辰也行，直接说不知道。")
            parsed = P.parse_birth_text(raw)
            if not parsed["missing"]:
                # 复述确认（不猜测，与用户核对）
                cal = "农历" if parsed["calendar"] == "lunar" else "公历"
                leap = "闰" if parsed["leap"] else ""
                shichen = ""
                if parsed["hour_text"]:
                    shichen = f"{parsed['hour_text']}"
                confirm = self.vio.listen(
                    f"跟您确认一下：{cal}{parsed['year']}年{leap}"
                    f"{parsed['month']}月{parsed['day']}日 {shichen}，对吗？对请说对，"
                    f"不对请重新说。")
                if parse_yes_no(confirm or ""):
                    return parsed
                self.vio.speak("好的，请重新说一遍。")
            elif parsed["missing"] == ["hour"]:
                # 模糊推演：时辰不清 → 问时段 + 大事反推
                self.vio.speak("日期记下了，时辰不确定没关系，我们可以模糊推演。")
                period = self.vio.listen(
                    "大概记得是什么时段吗？比如上午、下午、傍晚、半夜；"
                    "实在不知道就说不知道。")
                parsed["fuzzy_period"] = period or ""
                ev = self.vio.listen(
                    "再帮您校准时辰：您记得的人生大事，哪一年发生了什么？"
                    "比如2018年结婚、2020年生子、2022年破财。想不起来就说没有。")
                if ev and not any(k in ev for k in ("没有", "不知道", "不记得", "算了")):
                    parsed["fuzzy_events"] = ev
                cal = "农历" if parsed["calendar"] == "lunar" else "公历"
                leap = "闰" if parsed["leap"] else ""
                confirm = self.vio.listen(
                    f"跟您确认：{cal}{parsed['year']}年{leap}{parsed['month']}月"
                    f"{parsed['day']}日，时辰待定，对吗？")
                if parse_yes_no(confirm or "") is not False:
                    return parsed
                self.vio.speak("好的，请重新说一遍。")
            else:
                self.vio.speak(
                    f"生辰还缺 {('、'.join(parsed['missing']))}，"
                    f"请再说一遍完整日期，例如 1990年8月15日早上7点半。")

    def ask_city(self, what="出生", default="北京"):
        while True:
            raw = self.vio.listen(f"请问{what}地是哪座城市？")
            city = FS_find_city(raw)
            if city:
                self.vio.speak(f"{what}地：{city['name']}。")
                return city["name"]
            self.vio.speak(f"没查到这座城，请说常见城市名，或说{default}。")
            if raw and default in raw:
                return default

    # ---- 排盘播报 ----
    def announce_chart(self, chart, ann):
        gz = chart.gz_names
        s = ann["strength"]
        p = ann["pattern"]
        y = ann["yongshen"]
        qy, _runs = D.calc_dayun(chart)
        text = (f"排好了。您是{gz[2]}日主，{ann['day_master_wx']}命。"
                f"四柱：{gz[0]} {gz[1]} {gz[2]} {gz[3]}。"
                f"旺衰判定为{s['label']}，{p['name']}。"
                f"用神是{y['use']}，喜{'、'.join(y['favor'])}，"
                f"忌{'、'.join(y['unfavor'])}。"
                f"{qy['text']}，第一步大运已列入报告。")
        for w in chart.warnings[:2]:
            text += "注意：" + w.split("：")[0] + "。"
        text += PL.plain_overview(chart, ann)
        self.vio.speak(text)

    def announce_fuzzy(self, fz, chosen_label=None):
        """模糊推演结论播报。"""
        st = fz["stable"]
        text = f"时辰不确定，我把{fz['n']}种可能都排了一遍。"
        if st["definite"]:
            text += ("不管哪个时辰都成立的结论有：" +
                     "；".join(x.split("（")[0] for x in st["definite"]) + "。")
        if st["likely"]:
            text += ("大概率的结论：" +
                     "；".join(x.split("（")[0] for x in st["likely"]) + "。")
        if fz["recommended"]:
            r = fz["recommended"]
            text += (f"结合您说的大事反推，最可能是{r['label']}，"
                     f"置信度{fz['confidence']}，后面按这个时辰为您细推。")
        elif chosen_label:
            text += (f"大事反推没有明显胜出者，暂以{chosen_label}为参考，"
                     f"确认时辰后再细看分歧部分。")
        else:
            text += "先按中午时段给您推个大方向，确认时辰后再细看分歧部分。"
        self.vio.speak(text)

    def announce_range(self, chart, ann, rng):
        runs = D.calc_dayun(chart)[1]
        if rng in ("year", "all"):
            y = F.current_year_detail(chart, ann, runs)
            doms = F.DOMAINS[:-1]
            top = max(doms, key=lambda d: y["scores"][d])
            low = min(doms, key=lambda d: y["scores"][d])
            text = (f"{y['year']}年{y['gz']}年，总评{y['label']}，{y['stars']}颗星。"
                    f"最旺的是{F.DOMAIN_NAMES[top]}{y['scores'][top]}分，"
                    f"最需留意的是{F.DOMAIN_NAMES[low]}{y['scores'][low]}分。")
            for mk in y["markers"][:1]:
                text += mk + "。"
            self.vio.speak(text)
        if rng in ("3y", "10y", "20y", "all"):
            n = {"3y": "近三年", "10y": "未来十年", "20y": "未来二十年",
                 "all": "综合来看"}[rng]
            es = F.range_report(chart, ann, rng if rng != "all" else "20y")
            best = max(es, key=lambda e: e["total"])
            worst = min(es, key=lambda e: e["total"])
            worst_hint = (worst["markers"][0].split("：")[0]
                          if worst["markers"] else
                          F.DOMAIN_NAMES[min(F.DOMAINS[:-1],
                                             key=lambda d: worst["scores"][d])]
                          + "偏弱")
            self.vio.speak(
                f"{n}，最好的一年是{best['year']}年{best['gz']}，"
                f"{best['label']}，{best['theme']}；"
                f"最需谨慎的是{worst['year']}年{worst['gz']}，{worst_hint}。"
                f"逐年评分已写入报告。")
        if rng in ("life", "all"):
            life = F.life_report(chart, ann)
            best = max(life["stages"], key=lambda s: s["score"])
            hi = life["highs"][0] if life["highs"] else None
            text = (f"一生推演完成。共{len(life['stages'])}步大运，"
                    f"最旺的一步是{best['name']}运（{best['age_text']}），"
                    f"{best['label']}，{best['theme']}。")
            import datetime as _d
            now = _d.datetime.now().year
            near_hi = [h for h in life["highs"] if now <= h[0] <= now + 40]
            if near_hi:
                text += f"未来四十年的高光是{max(near_hi, key=lambda h: h[1]['total'])[0]}年。"
            elif life["highs"]:
                text += f"一生高光是{life['highs'][0][0]}年。"
            keys = F.key_years(chart, ann, "marriage")
            if keys:
                text += "婚恋应期：" + "、".join(str(k["year"]) for k in keys[:3]) + "。"
            self.vio.speak(text)

    def speak_plain(self, chart, ann):
        """大白话播报：命盘+今年。"""
        runs = D.calc_dayun(chart)[1]
        import datetime as _d
        ye = F.current_year_detail(chart, ann, runs, _d.datetime.now().year)
        self.vio.speak(PL.plain_overview(chart, ann) + PL.plain_year(ye))

    def speak_term(self, cmd):
        """术语解释：'用神是什么意思'。"""
        for t in PL.TERM_PLAIN:
            if t in cmd:
                self.vio.speak(f"{t}：{PL.TERM_PLAIN[t]}。还想听哪个词？")
                return True
        self.vio.speak("这个词我暂时解释不了，可以问：日主、用神、忌神、大运、"
                       "流年、十神、红鸾、太岁、命卦、飞星等。")
        return True

    # ---- 穿搭/属相/居住方位 ----
    def speak_lifestyle(self, chart, ann):
        cl = LST.clothing_report(chart, ann)
        ac = LST.accessory_report(chart, ann)
        zu = LST.zodiac_for_user(chart)
        rd = LST.residence_report(chart, ann, chart.city["name"])
        text = (f"穿搭饰品参考说给您听。穿衣宜{cl['main']['colors']}，"
                f"材质宜{cl['main']['materials']}。"
                f"饰品宜戴" + "、".join(
                    ac["wear"][0]["items"].split("、")[:2]) + "，戴左腕为宜。")
        if zu["top"]:
            text += ("生肖上最合您的是" +
                     "、".join(t["b"] for t in zu["top"][:3]) + "；")
        if zu["worst"]:
            text += f"最需要磨合的是{zu['worst'][0]['b']}。"
        rec = next(iter(rd["rec_cities"].values()), [])[:3]
        text += (f"发展定居利{'、'.join(rd['favor_dirs'][:2])}方"
                 + (f"，比如{'、'.join(rec)}" if rec else "") + "。")
        tb = LST.taboos(chart, ann)
        if tb["tai_sui"]:
            text += f"提醒：{tb['tai_sui'][0]['year']}年{tb['tai_sui'][0]['kind']}，宜守不宜进。"
        self.vio.speak(text)

    def speak_zodiac_check(self, chart, cmd):
        zs = [z for z in LST.ZODIAC if z in (cmd or "")]
        if not zs:
            self.vio.speak("请直接说属相，例如：我和属羊的合不合，或者属马属虎属狗一起怎么样。")
            return
        yz = chart.pillars[0].zhi
        for z in zs:
            pf = LST.pair_full(yz, LST.ZODIAC_TO_ZHI[z])
            self.vio.speak(f"您属{LST.ZODIAC[yz]}，与属{pf['b']}："
                           f"{'、'.join(pf['rels'])}，{pf['rating']}。")
        if len(zs) >= 2:
            g = LST.group_compat([LST.ZODIAC_TO_ZHI[z] for z in zs],
                                 with_user_zhi=yz)
            extra = (f"，{'、'.join(g['trios'])}贵人成局" if g["trios"]
                     else ("，但有冲对要多沟通" if g["clashes"] else ""))
            self.vio.speak(f"你们{len(zs) + 1}个属相同处：{g['rating']}{extra}。")

    def speak_residence(self, chart, ann, cmd):
        city = FS_find_city(cmd or "")
        if city is None:
            raw = self.vio.listen("想去哪座城市？说城市名即可，例如：上海。")
            city = FS_find_city(raw or "")
        if city is None:
            self.vio.speak("没查到这座城，稍后可在文字报告里看推荐城市。")
            return
        rd = LST.residence_report(chart, ann, chart.city["name"], city["name"])
        t = rd["target"]
        self.vio.speak(f"{t['name']}在{rd['base']}的{t['dir']}方，"
                       f"方位角{t['bearing']}度，{t['verdict']}。")

    # ---- 风水 ----
    def fengshui_flow(self, chart):
        raw = self.vio.listen(
            "需要看风水吗？需要请告诉我现居住城市和房屋坐向，"
            "例如：济南，坐北朝南。")
        if not parse_yes_no(raw or ""):
            # 尝试直接从回答里解析坐向
            if not FS_parse_sitting(raw or ""):
                return None
            raw_use = raw
        else:
            if FS_parse_sitting(raw or ""):
                raw_use = raw          # 首答已含坐向，直接使用
            else:
                raw_use = self.vio.listen(
                    "请说现居城市和房屋坐向，例如：济南，坐北朝南。")
        sit = FS_parse_sitting(raw_use or "")
        if not sit:
            self.vio.speak("坐向没听懂，可以稍后在文字版里补充，风水部分先跳过。")
            return None
        city_obj = FS_find_city(raw_use or "")
        city = city_obj["name"] if isinstance(city_obj, dict) else (
            city_obj or chart.city["name"])
        try:
            fr = FS.house_report(chart, raw_use, city)
        except ValueError:
            self.vio.speak("坐向解析失败，风水部分跳过。")
            return None
        mg = fr["ming_gua"]
        text = (f"风水看好了。您是{mg['name']}卦{mg['group']}，"
                f"现居为{fr['house_group']}，{fr['match']}。"
                f"当前{fr['period']}运。")
        if fr["xuankong"]:
            text += "玄空盘判：" + fr["xuankong"]["verdict"] + "。"
        good = fr["good_dirs"]
        bad = fr["bad_dirs"]
        if good:
            text += "宜用方位：" + "、".join(FS.GUA_DIR[g] for g in good[:3]) + "。"
        if bad:
            text += ("慎用方位：" + "、".join(FS.GUA_DIR[g] for g in bad[:2])
                     + "，习俗上宜静宜放柜压物。")
        self.vio.speak(text)
        return fr


def FS_find_city(text):
    if not text:
        return None
    from cities import find_city
    import re as _re
    m = _re.search(r"([\u4e00-\u9fa5]{2,7}市?|新加坡|纽约|伦敦|东京|巴黎)", text)
    return find_city(m.group(1)) if m else None


def FS_parse_sitting(text):
    return FS.parse_sitting(text or "")


# ============================================================
# 4. 主循环
# ============================================================

DEMO_SCRIPT = [
    ("男", None), ("1990年8月15日早上7点半", None), ("对", None),
    ("济南", None), ("全部都要", None), ("要，济南，坐北朝南", None),
    ("大白话", None), ("用神是什么意思", None), ("退出", None),
]

# 模糊推演演示：时辰记不清 → 时段 + 大事反推校时
DEMO_SCRIPT_FUZZY = [
    ("女", None), ("农历1995年八月二十，时辰不知道", None),
    ("大概是晚上", None), ("2019年结婚，2021年生子", None), ("对", None),
    ("成都", None), ("当年", None), ("不用了", None), ("大白话", None),
    ("退出", None),
]


def run(demo=False, tts=True, demo_script=None):
    vio = VoiceIO(tts=tts and not demo)
    script = demo_script if demo_script is not None else DEMO_SCRIPT
    if demo:
        # 演示模式：注入式 speak/listen（不依赖声音设备）
        idx = {"i": 0}

        def speak_demo(text, also_print=True):
            print(f"[助手] {text}")

        def listen_demo(prompt_text=None):
            if idx["i"] < len(script):
                item = script[idx["i"]]
                idx["i"] += 1
                print(f"[用户] {item[0]}")
                return item[0]
            return "退出"

        vio.speak = speak_demo
        vio.listen = listen_demo
    session = BaziSession(vio)
    vio.speak("您好，我是四柱文化研究助手。开始前请告诉我您的性别。")
    gender = session.ask_gender()
    birth = session.ask_birth(gender)
    city = session.ask_city("出生")
    # 模糊推演：时辰不确定时先反推校时
    fz = None
    hour, minute = birth["hour"], birth["minute"]
    if birth["missing"] == ["hour"]:
        fz = FZ.fuzzy_report(
            "来宾", gender, birth["year"], birth["month"], birth["day"],
            calendar=birth["calendar"], leap=birth["leap"], city_name=city,
            period_text=birth.get("fuzzy_period") or None,
            events_text=birth.get("fuzzy_events"))
        chosen = None
        if fz["recommended"]:
            chosen = fz["recommended"]["label"]
        elif fz["ranking"]:
            chosen = fz["ranking"][0]["label"]
        session.announce_fuzzy(fz, chosen)
        if chosen:
            cand = next(c for c in fz["candidates"] if c["label"] == chosen)
            hour, minute = cand["hour"], 0
    chart = P.build_chart("来宾", gender, birth["year"], birth["month"],
                          birth["day"], hour, minute,
                          calendar=birth["calendar"], leap=birth["leap"],
                          city_name=city)
    ann = A.analyze(chart)
    session.announce_chart(chart, ann)
    rng = None
    while rng is None:
        rng = parse_range(vio.listen(
            "想推演哪一档？当年、近三年、十年、二十年、一生，或全部都要？"))
        if rng is None:
            vio.speak("没听清档位。")
    session.announce_range(chart, ann, rng)
    session.speak_lifestyle(chart, ann)
    session.fengshui_flow(chart)
    while True:
        cmd = vio.listen("还可以说：大白话、某某词什么意思、穿搭饰品、"
                         "属相合不合（如：我和属羊的合不合）、"
                         "去某城市发展、换个年份细说、重新排盘、退出。")
        if not cmd or any(k in cmd for k in ("退出", "再见", "拜拜")):
            vio.speak("命理供参考，人生在自己。祝您顺遂，再见。")
            break
        if any(k in cmd for k in ("重新", "换个人", "排盘")):
            vio.speak("好的，请重新开始。本次会话结束，可重新运行进入新一轮。")
            break
        if any(k in cmd for k in ("大白话", "说人话", "听不懂", "通俗")):
            session.speak_plain(chart, ann)
        elif any(k in cmd for k in ("什么意思", "啥意思", "是什么")):
            session.speak_term(cmd)
        elif any(k in cmd for k in ("穿搭", "衣服", "饰品", "戴什么", "穿什么")):
            session.speak_lifestyle(chart, ann)
        elif any(k in cmd for k in ("属相", "属", "合不合", "配对")):
            session.speak_zodiac_check(chart, cmd)
        elif any(k in cmd for k in ("城市", "搬家", "定居", "去", "发展")):
            session.speak_residence(chart, ann, cmd)
        else:
            rng2 = parse_range(cmd)
            if rng2:
                session.announce_range(chart, ann, rng2)
            else:
                vio.speak("没听懂指令。可以说：大白话、穿搭、属相合不合、"
                          "去上海发展、当年、十年、一生、重新排盘、退出。")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-tts", action="store_true", help="静音（纯文字）")
    ap.add_argument("--demo", action="store_true", help="演示模式（无麦克风）")
    ap.add_argument("--demo-fuzzy", action="store_true",
                    help="模糊推演演示（时辰不清+大事反推校时）")
    args = ap.parse_args()
    if args.demo_fuzzy:
        run(demo=True, tts=False, demo_script=DEMO_SCRIPT_FUZZY)
    else:
        run(demo=args.demo, tts=not args.no_tts)
