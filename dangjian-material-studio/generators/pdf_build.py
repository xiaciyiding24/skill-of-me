# -*- coding: utf-8 -*-
"""PDF 出图：LibreOffice headless → Word COM → HTML 打印指引，三级降级。

三条路都试过才知道该走哪条：
- soffice/libreoffice 命令行最稳，跨平台，但很多机器没装；
- Windows 上装了 Office 的话 Word COM 转换质量最好（字体、超链接都保得住）；
- 都没有就返回明确的浏览器打印步骤，不假装生成了 PDF。
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import quote

from core.util import OUTPUT_DIR, ensure_dirs, now_cn, slug, truncate

_SOFFICE_NAMES = ("soffice", "libreoffice", "soffice.exe")
_SOFFICE_PATHS = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    "/usr/bin/libreoffice", "/usr/bin/soffice",
)


def _prefer_exe(path):
    """Windows 上 LibreOffice 同时装了 soffice.exe 和 soffice.com，两个文件内容一样，
    但 .com 那个从 python 子进程拉起来会以 0xC0000409 崩掉（实测 exit=3221226505），
    .exe 正常。shutil.which 不区分大小写、按 PATHEXT 顺序命中，很容易挑到 .com，
    所以这里强制换成同目录的 .exe。"""
    if not path:
        return path
    p = Path(path)
    if os.name == "nt" and p.suffix.lower() not in (".exe", ""):
        cand = p.with_suffix(".exe")
        if cand.is_file():
            return str(cand)
    return str(p)


def _find_soffice():
    for n in _SOFFICE_NAMES:
        p = shutil.which(n)
        if p:
            return _prefer_exe(p)
    for p in _SOFFICE_PATHS:
        if Path(p).is_file():
            return str(Path(p))
    return None


def engines():
    """报告本机可用的转换引擎，供 CLI/MCP 直接回答"能不能出 PDF"。"""
    soffice = _find_soffice()
    browser = _find_browser()
    com = _com_status()
    rec = ("libreoffice" if soffice else
           (com if com else ("browser" if browser else "none")))
    return {"libreoffice": soffice or "",
            "office_com": com or "",
            "browser": browser or "",
            "office_pdf": bool(soffice or com),
            "html_pdf": bool(soffice or browser),
            "any_pdf": bool(soffice or com or browser),
            "recommended": "libreoffice" if soffice else (
                "office_com" if com else ("browser" if browser else "manual_print"))}


def _com_status():
    """返回 'word+powerpoint' / 'word' / '' ——COM 路能覆盖哪些文件。"""
    if sys.platform != "win32":
        return ""
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        return ""
    import winreg

    have = []
    for progid, label in (("Word.Application", "word"), ("PowerPoint.Application", "powerpoint")):
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid):
                have.append(label)
        except OSError:
            continue
    return "+".join(have)


def from_office(src, out_path=None, engine="auto", timeout=180):
    """把 .pptx/.docx 转成 PDF。返回 dict，failed 时带明确原因和下一步建议。"""
    src = Path(src)
    if not src.is_file():
        return {"ok": False, "error": f"源文件不存在：{src}"}
    ensure_dirs()
    out = (Path(out_path) if out_path else src.with_suffix(".pdf")).resolve()
    if engine in ("auto", "libreoffice"):
        r = _via_soffice(src, out, timeout)
        if r.get("ok"):
            return r
        if engine == "libreoffice":
            return r
        lo_err = r.get("error", "")
    else:
        lo_err = "已指定不走 LibreOffice"
    if engine in ("auto", "word") and sys.platform == "win32":
        r = _via_word(src, out)
        if r.get("ok"):
            return r
        return {"ok": False, "error": f"LibreOffice：{lo_err}；Office COM：{r.get('error')}",
                "hint": _print_hint(src)}
    return {"ok": False, "error": f"LibreOffice：{lo_err}", "hint": _print_hint(src)}


def _profile_url():
    """LibreOffice 一次性用户配置目录，返回 (file:// URL, 目录路径)。

    两个坑都是实测撞到的：
    1) 目录放在项目里（路径含空格和中文，如 D:\\claude 开发\\...）时 soffice 直接以
       0xC0000409 崩掉，对外只表现为"未产出 PDF"，很难联想到路径；
    2) 同一个进程里连续转两份文件时，复用同一份配置会被 LibreOffice 的单实例锁挡住，
       表现为不报错地一直等到超时。所以这里按 uuid 分配，转完由调用方删掉。
    """
    base = Path(tempfile.gettempdir()) / f"dj-lo-{uuid.uuid4().hex[:8]}"
    base.mkdir(parents=True, exist_ok=True)
    return "file:///" + quote(Path(base).as_posix()), base


def _via_soffice(src, out, timeout=180):
    soffice = _find_soffice()
    if not soffice:
        return {"ok": False, "error": "未找到 LibreOffice（soffice）"}
    url, prof = _profile_url()
    cmd = [soffice, "--headless", "--norestore", "--nologo",
           f"-env:UserInstallation={url}",
           "--convert-to", "pdf", "--outdir", str(out.parent), str(src)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"LibreOffice 转换超时（>{timeout}s）"}
    except OSError as e:
        return {"ok": False, "error": f"LibreOffice 启动失败：{type(e).__name__}: {e}"}
    finally:
        shutil.rmtree(str(prof), ignore_errors=True)
    produced = out.parent / (src.stem + ".pdf")
    if produced.is_file() and produced.stat().st_size > 2048:
        if produced != out:
            try:
                os.replace(str(produced), str(out))
            except OSError:
                out = produced
        return {"ok": True, "path": str(out), "engine": "libreoffice",
                "size_kb": round(out.stat().st_size / 1024, 1),
                "pages": _page_count(out)}
    return {"ok": False,
            "error": f"LibreOffice 未产出 PDF（exit={p.returncode}）"
                     f"{('：' + truncate(p.stderr or p.stdout, 120)) if (p.stderr or p.stdout) else ''}"}


def _via_word(src, out):
    """Office COM 转 PDF：Word 转文档、PowerPoint 转课件。

    装了 pywin32 的 Windows 机器上这条路比 LibreOffice 更保真（字体、超链接都留得住），
    而且本机 LibreOffice 被卸载后它是唯一还能出"办公件版式"PDF 的路。
    """
    try:
        import pythoncom
        import win32com.client as win32
    except ImportError:
        return {"ok": False, "error": "未安装 pywin32，无法调用 Office COM"}
    suffix = src.suffix.lower()
    is_ppt = suffix in (".pptx", ".ppt")
    if not is_ppt and suffix not in (".docx", ".doc"):
        return {"ok": False, "error": f"Office COM 不处理 {suffix} 文件"}
    app = None
    engine = "powerpoint_com" if is_ppt else "word_com"
    try:
        pythoncom.CoInitialize()
        if is_ppt:
            app = win32.DispatchEx("PowerPoint.Application")
            try:
                app.Visible = True  # PowerPoint 拒绝在 Visible=False 下打开演示文稿
            except Exception:
                pass
            pres = app.Presentations.Open(str(src.resolve()), ReadOnly=True,
                                          WithWindow=False)
            pres.SaveAs(str(out.resolve()), 32)  # 32 = ppSaveAsPDF
            pres.Close()
        else:
            app = win32.DispatchEx("Word.Application")
            app.Visible = False
            app.DisplayAlerts = 0
            doc = app.Documents.Open(str(src.resolve()), ReadOnly=True)
            doc.SaveAs2(str(out.resolve()), FileFormat=17)  # 17 = wdFormatPDF
            doc.Close(False)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {truncate(str(e), 120)}"}
    finally:
        if app is not None:
            try:
                app.Quit()
            except Exception:
                pass
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass
    if out.is_file() and out.stat().st_size > 2048:
        return {"ok": True, "path": str(out), "engine": engine,
                "size_kb": round(out.stat().st_size / 1024, 1), "pages": _page_count(out)}
    return {"ok": False, "error": f"{engine} 转换后未找到有效 PDF"}


def _page_count(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            PdfReader = None
    if PdfReader is not None:
        try:
            return len(PdfReader(str(path)).pages)
        except Exception:
            return None
    # 没装 pypdf 也要能报页数——"每页一张幻灯片"是本技能的一条验收标准，
    # 少了这个数就只能靠人眼数。/Type /Page 数法对未压缩对象流的 PDF 足够准。
    try:
        raw = Path(path).read_bytes()
        n = len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))
        if n:
            return n
        m = re.search(rb"/Count\s+(\d+)", raw)
        return int(m.group(1)) if m else None
    except OSError:
        return None


def _print_hint(src):
    return (f"本机没有可用的 PDF 转换引擎。请手动导出：\n"
            f"  1) 打开 {src}\n"
            f"  2) 文件 → 打印 → 打印机选 \"Microsoft Print to PDF\"（或另存为 PDF）\n"
            f"  3) PPT 请在打印设置里选\"整页幻灯片\"、横向\n"
            f"或者安装 LibreOffice 后重试，本模块会自动调用。")


def _find_browser():
    """找无头浏览器。本机没装 LibreOffice 时，浏览器打印是唯一还能自动出 PDF 的路。

    Edge 在 Windows 上是系统自带的，所以放在 Chrome 前面——大多数办公机都有。
    """
    cands = []
    if os.name == "nt":
        pf = (os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)",
              os.environ.get("ProgramFiles") or r"C:\Program Files",
              os.environ.get("LOCALAPPDATA") or "")
        cands += [Path(p) / sub for p in pf for sub in (
            r"Microsoft\Edge\Application\msedge.exe",
            r"Google\Chrome\Application\chrome.exe")]
        cands += [Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
                  Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")]
    else:
        cands += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                  Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
        for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            w = shutil.which(n)
            if w:
                return w
    for c in cands:
        try:
            if c.is_file():
                return str(c)
        except OSError:
            continue
    for n in ("msedge", "chrome"):
        w = shutil.which(n)
        if w:
            return w
    return None


def _via_browser(html_path, out, timeout=120):
    """无头浏览器把 HTML 打印成 PDF。

    user-data-dir 必须给一个独立临时目录：默认配置目录若已被打开的浏览器占用，
    headless 会静默不产出文件，只表现为"转换失败"。
    """
    browser = _find_browser()
    if not browser:
        return {"ok": False, "error": "未找到 Edge/Chrome"}
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # 必须给绝对路径：浏览器进程的工作目录不是我们的项目目录，
    # 传相对路径时它 exit=0 一声不响，PDF 落到了别处，看起来像"转换失败"。
    out = out.resolve()
    prof = Path(tempfile.gettempdir()) / f"dj-br-{uuid.uuid4().hex[:8]}"
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run",
           "--no-default-browser-check", f"--user-data-dir={prof}",
           "--no-pdf-header-footer", f"--print-to-pdf={out}",
           "--virtual-time-budget=15000", Path(html_path).resolve().as_uri()]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"浏览器打印超时（>{timeout}s）"}
    except OSError as e:
        return {"ok": False, "error": f"浏览器启动失败：{type(e).__name__}: {e}"}
    finally:
        shutil.rmtree(str(prof), ignore_errors=True)
    if out.is_file() and out.stat().st_size > 2048:
        return {"ok": True, "path": str(out), "engine": "browser",
                "size_kb": round(out.stat().st_size / 1024, 1), "pages": _page_count(out)}
    return {"ok": False,
            "error": f"浏览器未产出 PDF（exit={p.returncode}）"
                     f"{('：' + truncate(p.stderr or p.stdout, 100)) if (p.stderr or p.stdout) else ''}"}


def from_html(html_path, out_path=None):
    """HTML 课件转 PDF：LibreOffice → 无头浏览器 → 手工打印指引。"""
    html_path = Path(html_path)
    if not html_path.is_file():
        return {"ok": False, "error": f"HTML 不存在：{html_path}"}
    out = Path(out_path) if out_path else html_path.with_suffix(".pdf")
    soffice = _find_soffice()
    if soffice:
        r = _via_soffice(html_path, out)
        if r.get("ok"):
            r["note"] = "由 LibreOffice 转换。HTML 里的 CSS 分页未必完全对齐，建议再核对一遍版式。"
            return r
    r = _via_browser(html_path, out)
    if r.get("ok"):
        r["note"] = ("由本机 Edge/Chrome 无头打印生成，版式与浏览器一致（含 @page 横向设置）。"
                     "若分页不理想，请改 deck_html 的 CSS 后重新生成。")
        return r
    return {"ok": False, "error": f"LibreOffice：{'未安装' if not soffice else '转换失败'}；浏览器：{r.get('error')}",
            "hint": (f"用浏览器打开 {html_path} → Ctrl+P → 目标\"另存为 PDF\" → "
                     f"布局横向 → 边距无 → 勾选\"背景图形\" → 保存。"),
            "html": str(html_path)}


def build_pdf(outline=None, slides=None, name=None, prefer="pptx"):
    """一步到位：先出中间格式再转 PDF。prefer='docx' 走 Word 版式。"""
    from . import deck_html, docx_build, pptx_build
    ensure_dirs()
    stem = slug(name or (outline or {}).get("topic") or "material", 40)
    if prefer == "docx":
        r = docx_build.render(outline, name=stem)
        if r.get("engine") == "markdown-fallback":
            return {"ok": False, "error": "python-docx 未安装，Markdown 无法直接转 PDF",
                    "markdown": r["path"], "hint": _print_hint(Path(r["path"]))}
        mid = r["path"]
    else:
        if not pptx_build.pptx_available():
            # PPT 装不上就走 HTML，至少还能浏览器打印
            html_path, out_dir, _ = deck_html.render(slides or [], outline or {}, name=stem)
            res = from_html(html_path)
            res["html"] = html_path
            res["out_dir"] = out_dir
            res["ok"] = bool(res.get("ok"))
            return res
        r = pptx_build.render(slides or [], outline or {}, name=stem)
        mid = r["path"]
    res = from_office(mid)
    res["source"] = mid
    if not res.get("ok") and prefer == "pptx":
        # 本机没有 LibreOffice/Word 时（LibreOffice 被卸载、或只装了 WPS），
        # 课件还有 HTML 这条路——浏览器无头打印能把 PDF 真正做出来。
        try:
            html_path, out_dir, _ = deck_html.render(slides or [], outline or {},
                                                     name=stem)
            alt = from_html(html_path)
            if alt.get("ok"):
                alt["html"] = html_path
                alt["out_dir"] = out_dir
                alt["source"] = mid
                alt["note"] = (alt.get("note", "") +
                               f"｜办公件转换不可用（{truncate(res.get('error', ''), 60)}），改由课件 HTML 出 PDF。").strip("｜")
                return alt
            res["html"] = html_path
        except Exception as e:
            res["html_error"] = f"{type(e).__name__}: {truncate(str(e), 80)}"
    if not res.get("ok"):
        res["hint"] = res.get("hint") or _print_hint(Path(mid))
    return res
