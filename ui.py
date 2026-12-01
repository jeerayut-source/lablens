"""ui.py — หน้าตาของเว็บ LabLens (ธีม, CSS, HTML ของผลลัพธ์)

ไม่มีตรรกะการแพทย์ในไฟล์นี้ แค่นำ RunResult ที่ตัดสินแล้วมาแสดง
ข้อความที่อ่านจากเอกสาร/ชื่อไฟล์เป็นข้อมูลที่เชื่อไม่ได้ ต้องผ่าน esc() ก่อนใส่ใน HTML เสมอ
"""
from __future__ import annotations

from html import escape
from typing import Optional

import gradio as gr

import labcore as lc
from pipeline import ISSUE_TEXT
from schema import ProcessedReport, RunResult, TestResult

PANELS = [("น้ำตาล", ("GLU", "HBA1C")), ("ไขมัน", ("CHOL", "HDL", "LDL", "TG")), ("ไต", ("BUN", "CREA", "EGFR")),
          ("ตับ", ("AST", "ALT")), ("กรดยูริกและเกลือแร่", ("URIC", "NA", "K"))]
STATUS = {"crit": ("วิกฤต", "!"), "H": ("สูง", "▲"), "L": ("ต่ำ", "▼"), "N": ("ปกติ", "●"), "unk": ("ตรวจสอบไม่ได้", "?")}

TEAL = gr.themes.Color("#eef7f8", "#d5ecee", "#aed9dd", "#7dbfc6", "#469fa9", "#1f828d", "#0f6a75", "#0c5660",
                       "#0b454d", "#0a383f", "#06252a", name="lablens")
THEME = gr.themes.Base(
    primary_hue=TEAL, secondary_hue=TEAL, neutral_hue="slate", radius_size="md", text_size="lg",
    font=[gr.themes.GoogleFont("IBM Plex Sans Thai Looped"), "Sarabun", "Leelawadee UI", "Tahoma", "sans-serif"],
    font_mono=["ui-monospace", "Consolas", "monospace"],
).set(
    body_background_fill="#f2f6f7", body_background_fill_dark="#0e171b",
    block_background_fill="#ffffff", block_background_fill_dark="#162227",
    block_border_color="#d8e2e5", block_border_color_dark="#2a3a42",
    button_primary_background_fill="*primary_600", button_primary_background_fill_hover="*primary_700",
    button_primary_background_fill_dark="*primary_600", button_primary_background_fill_hover_dark="*primary_500",
    button_primary_text_color="#ffffff", button_primary_text_color_dark="#ffffff",
    button_large_text_weight="600", block_label_text_weight="600", block_shadow="none",
)

CSS = """
:root{--ll-ink:#14262d;--ll-muted:#52666f;--ll-line:#d8e2e5;--ll-card:#fff;--ll-track:#e3eaec;--ll-zone:#a9d5c0;
 --ll-crit:#b3261e;--ll-crit-bg:#b3261e;--ll-h:#9a4a06;--ll-h-bg:#fdeedd;--ll-l:#1d5a96;--ll-l-bg:#e3effa;
 --ll-n:#236647;--ll-n-bg:#e4f3eb;--ll-u:#52666f;--ll-u-bg:#e9eef0;--ll-warn-bg:#fff4d6;--ll-warn:#5f4300;--ll-brand:#0f6a75}
.dark{--ll-ink:#e6eef0;--ll-muted:#9fb3bb;--ll-line:#2a3a42;--ll-card:#162227;--ll-track:#2a3a42;--ll-zone:#2f6b52;
 --ll-crit:#ff9a92;--ll-crit-bg:#9f211a;--ll-h:#f7b675;--ll-h-bg:#3b2813;--ll-l:#8fc3f5;--ll-l-bg:#15304a;
 --ll-n:#86d3ac;--ll-n-bg:#153527;--ll-u:#a9bac1;--ll-u-bg:#26343b;--ll-warn-bg:#38300f;--ll-warn:#f3dc93;--ll-brand:#7dbfc6}
.gradio-container{max-width:1240px!important;margin:0 auto!important;overflow:clip!important}
.gradio-container .html-container{padding-left:0!important;padding-right:0!important}
.ll{color:var(--ll-ink);line-height:1.6}
.ll *{box-sizing:border-box}
.ll-head{display:flex;flex-direction:column;gap:6px;padding:12px 0 4px}
.ll-brand{display:flex;align-items:center;gap:10px;font-weight:700;color:var(--ll-brand);font-size:18px}
.ll-head h1{font-size:clamp(26px,4.2vw,38px);line-height:1.35;margin:0;font-weight:700;color:var(--ll-ink);text-wrap:balance}
.ll-head p{margin:0;color:var(--ll-muted)}
.ll-warn{background:var(--ll-warn-bg);color:var(--ll-warn);border-radius:10px;padding:12px 16px;margin-top:8px}
.ll-warn p{margin:0;color:inherit;max-width:none}
.ll-alert{background:var(--ll-crit-bg);color:#fff;border-radius:10px;padding:14px 18px;margin-bottom:10px}
.ll-alert strong{display:block;font-size:19px;color:#fff}
.ll-alert ul{margin:4px 0 0;padding-left:20px}.ll-alert li{color:#fff}
.ll-note{border-radius:10px;padding:12px 16px;margin-bottom:10px;background:var(--ll-warn-bg);color:var(--ll-warn)}
.ll-chips{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.ll-chip{display:inline-flex;gap:6px;align-items:center;border-radius:999px;padding:2px 12px;font-weight:600;font-size:15px;white-space:nowrap}
.ll-crit{background:var(--ll-crit-bg);color:#fff}.ll-H{background:var(--ll-h-bg);color:var(--ll-h)}
.ll-L{background:var(--ll-l-bg);color:var(--ll-l)}.ll-N{background:var(--ll-n-bg);color:var(--ll-n)}
.ll-unk{background:var(--ll-u-bg);color:var(--ll-u)}
.ll-meta{color:var(--ll-muted);font-size:14px;margin:8px 0 0;overflow-wrap:anywhere}
.ll-empty{border:1.5px dashed var(--ll-line);border-radius:12px;padding:36px 24px;text-align:center;color:var(--ll-muted)}
.ll-empty b{display:block;color:var(--ll-ink);font-size:20px;margin-bottom:4px}
.ll-empty svg{display:block;margin:0 auto 14px;max-width:100%}
.ll h2{font-size:21px;margin:22px 0 10px;color:var(--ll-ink);font-weight:700}
.ll details{background:var(--ll-card);border:1px solid var(--ll-line);border-radius:12px;margin-bottom:12px}
.ll summary{cursor:pointer;padding:14px 18px;display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;font-weight:700;list-style:none}
.ll summary::-webkit-details-marker{display:none}
.ll summary::before{content:"▸";color:var(--ll-muted)}.ll details[open]>summary::before{content:"▾"}
.ll summary:focus-visible{outline:3px solid var(--ll-brand);outline-offset:2px;border-radius:12px}
.ll-panel{padding:0 18px 12px}
.ll-panel h3{font-size:15px;color:var(--ll-muted);margin:10px 0 0;font-weight:600}
.ll-row{display:grid;grid-template-columns:minmax(130px,1.3fr) minmax(104px,.8fr) minmax(120px,1.2fr) 124px;gap:4px 16px;align-items:center;padding:10px 0;border-top:1px solid var(--ll-line)}
.ll-panel h3+.ll-row{border-top:0}
.ll-name b{display:block;font-weight:600;overflow-wrap:anywhere}.ll-name span,.ll-ref{color:var(--ll-muted);font-size:13.5px;overflow-wrap:anywhere}
.ll-val{font-variant-numeric:tabular-nums}.ll-val b{font-size:20px}.ll-val span{color:var(--ll-muted);font-size:13.5px;margin-left:4px}
.ll-bar{position:relative;height:8px;border-radius:4px;background:var(--ll-track);margin:7px 0 5px}
.ll-bar i{position:absolute;top:0;bottom:0;border-radius:4px;background:var(--ll-zone)}
.ll-bar u{position:absolute;top:-5px;width:6px;height:18px;margin-left:-3px;border-radius:3px;background:var(--ll-ink);box-shadow:0 0 0 2px var(--ll-card)}
.ll-st{text-align:right}
.ll-rmk{grid-column:1/-1;color:var(--ll-muted);font-size:13.5px;overflow-wrap:anywhere}
.ll-trend{background:var(--ll-card);border:1px solid var(--ll-line);border-radius:12px;padding:2px 18px}
.ll-tr{display:grid;grid-template-columns:minmax(130px,1.3fr) 96px minmax(150px,1.2fr) 110px;gap:4px 16px;align-items:center;padding:10px 0;border-top:1px solid var(--ll-line)}
.ll-tr:first-child{border-top:0}.ll-tr b{font-weight:600}.ll-tr svg{display:block}
.ll-num{font-variant-numeric:tabular-nums}.ll-num span{color:var(--ll-muted);font-size:13.5px}
.ll-explain:has(h3){background:var(--ll-card)!important;border:1px solid var(--ll-line)!important;border-radius:12px!important;padding:6px 20px 14px!important}
.ll-explain .ll-explain{border:0!important;padding:0!important;background:none!important}
.ll-explain p,.ll-explain li{max-width:72ch;line-height:1.75}
.ll-qa{gap:10px!important}
.ll .ll-chip span{color:inherit}.ll-alert li::marker{color:#fff}
@media(min-width:900px){.ll-side{position:sticky;top:16px;align-self:flex-start}}
@media(max-width:720px){
 .ll-row{grid-template-columns:1fr auto}.ll-val{grid-column:1;order:3}.ll-st{order:2}.ll-name{order:1}.ll-range{grid-column:1/-1;order:4}.ll-rmk{order:5}
 .ll-tr{grid-template-columns:1fr auto}.ll-tr svg{justify-self:end}.ll-tr .ll-st{text-align:right}
 .ll-panel,.ll-trend{padding-left:14px;padding-right:14px}}
@media(prefers-reduced-motion:reduce){*{animation-duration:.01ms!important;transition-duration:.01ms!important}}
"""

LAUNCH_STYLE = {"theme": THEME, "css": CSS, "footer_links": ["settings"]}

_MARK = ('<svg width="44" height="18" viewBox="0 0 44 18" aria-hidden="true"><rect x="0" y="5" width="44" height="8" rx="4" '
         'fill="var(--ll-track)"/><rect x="12" y="5" width="20" height="8" rx="4" fill="var(--ll-zone)"/>'
         '<rect x="24" y="0" width="6" height="18" rx="3" fill="var(--ll-brand)"/></svg>')


def esc(x) -> str:
    return escape(str(x), quote=True)


def header(disclaimer: str) -> str:
    return (f'<div class="ll"><header class="ll-head"><div class="ll-brand">{_MARK}LabLens</div>'
            '<h1>อ่านผลเลือดให้เข้าใจง่าย และดูว่าเปลี่ยนไปอย่างไร</h1>'
            f'<p>{esc(disclaimer)}</p></header>'
            '<div class="ll-warn" role="note"><p><strong>งานในรายวิชา ใช้เฉพาะเอกสารสังเคราะห์</strong> '
            'ห้ามอัปโหลดผลตรวจของบุคคลจริง เพราะภาพทั้งใบจะถูกส่งไป Google Gemini แบบไม่เสียค่าบริการ '
            'ซึ่ง Google อาจนำไปพัฒนาระบบและมีคนอ่าน ไฟล์บนเซิร์ฟเวอร์ถูกลบอัตโนมัติภายในราว 30 นาที</p></div></div>')


EMPTY = ('<div class="ll"><div class="ll-empty"><svg width="260" height="26" viewBox="0 0 260 26" aria-hidden="true">'
         '<rect y="9" width="260" height="8" rx="4" fill="var(--ll-track)"/><rect x="80" y="9" width="100" height="8" rx="4" '
         'fill="var(--ll-zone)"/><rect x="127" y="2" width="7" height="22" rx="3.5" fill="var(--ll-brand)"/></svg>'
         '<b>ผลตรวจจะแสดงตรงนี้</b>อัปโหลดใบผลเลือด หรือกด “ใช้เอกสารตัวอย่าง” แล้วกด “วิเคราะห์”<br>'
         'แถบสีเขียวคือช่วงอ้างอิง ขีดเข้มคือค่าที่ตรวจได้</div></div>')


def notice(text: str) -> str:
    return f'<div class="ll"><div class="ll-note" role="status">{esc(text)}</div></div>' if text else ""


def _key(t: TestResult) -> str:
    return "crit" if t.critical else (t.flag or "unk")


def _chip(k: str, n: Optional[int] = None) -> str:
    label, icon = STATUS[k]
    return f'<span class="ll-chip ll-{k}"><span aria-hidden="true">{icon}</span>{label}{"" if n is None else f" {n}"}</span>'


def _counts(tests: list[TestResult]) -> str:
    keys = [_key(t) for t in tests]
    return "".join(_chip(k, keys.count(k)) for k in STATUS if k in keys)


def status_html(run: RunResult, ids: list[str], names: list[str]) -> str:
    crit = [a.lstrip("⚠️ ").strip() for a in run.critical_alerts if a.startswith("⚠️")]
    other = [a.lstrip("❓ ").strip() for a in run.critical_alerts if not a.startswith("⚠️")]
    out = ""
    if crit:
        out += ('<div class="ll-alert" role="alert"><strong>พบค่าวิกฤต</strong><ul>'
                + "".join(f"<li>{esc(a)}</li>" for a in crit) + "</ul></div>")
    out += "".join(f'<div class="ll-note">{esc(a)}</div>' for a in other)
    if sum(r.is_lab_report for r in run.reports) > 1 and not run.trends:
        out += ('<div class="ll-note">ไม่ได้เทียบแนวโน้ม เพราะบางใบไม่มีวันที่ อายุ/เพศไม่ตรงกัน (อาจเป็นคนละคน) '
                'หรือไม่มีรายการตรวจร่วมกัน</div>')
    out += f'<div class="ll-chips">{_counts([t for r in run.reports for t in r.tests])}</div>'
    files = " · ".join(f"{esc(i)} = {esc(n)}" for i, n in zip(ids, names))
    out += f'<p class="ll-meta">{files}<br>{run.version.upper()} · เรียก AI {run.llm_calls} ครั้ง · {run.latency_s} วินาที</p>'
    return f'<div class="ll">{out}</div>'


def _bar(t: TestResult) -> str:
    """แถบช่วงอ้างอิง: ค่าที่พิมพ์ใช้หน่วยในใบ, ค่าสำรองใช้หน่วยมาตรฐาน"""
    lo, hi = t.ref_low, t.ref_high
    v = t.value if t.ref_source == "printed" else t.canonical_value
    if v is None or (lo is None and hi is None):
        return ""
    if lo is not None and hi is not None:
        w = (hi - lo) or abs(hi) or 1
        a, b, z0, z1 = lo - .6 * w, hi + .6 * w, lo, hi
    elif hi is not None:
        a, b, z0, z1 = 0, (hi * 1.7 or 1), 0, hi
    else:
        a, b, z0, z1 = 0, (lo * 2 or 1), lo, lo * 2 or 1

    def pct(x):
        return max(2.0, min(98.0, (x - a) / (b - a) * 100)) if b != a else 50.0
    left, right = (0 if z0 <= a else pct(z0)), (100 if z1 >= b else pct(z1))
    return f'<div class="ll-bar" aria-hidden="true"><i style="left:{left:.1f}%;width:{right - left:.1f}%"></i><u style="left:{pct(v):.1f}%"></u></div>'


def _ref(t: TestResult) -> str:
    if t.ref_source == "printed":
        return f"อ้างอิง {esc(t.ref_text)}"
    if t.ref_source == "fallback":
        lo, hi, u = t.ref_low, t.ref_high, esc(t.canonical_unit or "")
        rng = f"{lo:g}–{hi:g}" if lo is not None and hi is not None else (f"ไม่เกิน {hi:g}" if hi is not None else f"ตั้งแต่ {lo:g}")
        return f"อ้างอิง {rng} {u} (ค่าสำรอง)"
    return "ไม่มีค่าอ้างอิง"


def _row(t: TestResult) -> str:
    th = lc.TESTS[t.code].name_th if t.code else t.raw_name
    sub = f"<span>{esc(t.raw_name)}</span>" if t.code and t.raw_name != th else ""
    rmk = "; ".join([ISSUE_TEXT.get(i, i) for i in t.issues] + t.provenance)
    rmk = f'<div class="ll-rmk">{esc(rmk)}</div>' if rmk else ""
    return (f'<div class="ll-row"><div class="ll-name"><b>{esc(th)}</b>{sub}</div>'
            f'<div class="ll-val"><b>{t.value:g}</b><span>{esc(t.unit)}</span></div>'
            f'<div class="ll-range">{_bar(t)}<div class="ll-ref">{_ref(t)}</div></div>'
            f'<div class="ll-st">{_chip(_key(t))}</div>{rmk}</div>')


def _report(r: ProcessedReport, is_open: bool) -> str:
    body, used = "", set()
    for title, codes in PANELS:
        rows = [t for c in codes for t in r.tests if t.code == c]
        used |= {id(t) for t in rows}
        if rows:
            body += f"<h3>{title}</h3>" + "".join(map(_row, rows))
    rest = [t for t in r.tests if id(t) not in used]
    if rest:
        body += "<h3>รายการที่ระบบไม่รู้จัก</h3>" + "".join(map(_row, rest))
    if not r.is_lab_report:
        body = '<p class="ll-meta">ไม่ใช่ผลตรวจที่ระบบรองรับ</p>'
    return (f'<details{" open" if is_open else ""}><summary>ใบ {esc(r.report_id)} · {esc(r.report_date or "ไม่มีวันที่")}'
            f'<span class="ll-chips">{_counts(r.tests)}</span></summary><div class="ll-panel">{body}</div></details>')


def reports_html(run: RunResult) -> str:
    """ใบล่าสุดเปิดไว้ ใบเก่าพับไว้ (ค่าวิกฤตของทุกใบแสดงด้านบนเสมอ)"""
    reps = sorted(run.reports, key=lambda r: r.report_date or "", reverse=True)
    return '<div class="ll"><h2>ผลตรวจแต่ละใบ</h2>' + "".join(_report(r, i == 0) for i, r in enumerate(reps)) + "</div>"


def _spark(vals: list[float]) -> str:
    # ทุกเส้นใช้สเกลเป็น % ของค่าเฉลี่ย (เต็มความสูง = 40% ขึ้นไป) ให้ความชันเทียบกันได้ ไม่ขยายการเปลี่ยนแปลงเล็กน้อย
    lo, hi = min(vals), max(vals)
    mid, span = (lo + hi) / 2, max(hi - lo, abs(sum(vals) / len(vals)) * .4) or 1
    pts = [(6 + i * 84 / (len(vals) - 1), 14 - (v - mid) / span * 18) for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    x, y = pts[-1]
    return (f'<svg width="96" height="28" viewBox="0 0 96 28" aria-hidden="true"><polyline points="{line}" fill="none" '
            f'stroke="var(--ll-muted)" stroke-width="2"/><circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="var(--ll-brand)"/></svg>')


def trends_html(run: RunResult) -> str:
    chains: list[list] = []
    for t in run.trends:
        c = next((c for c in chains if c[-1].code == t.code and c[-1].to_report == t.from_report), None)
        c.append(t) if c else chains.append([t])
    if not chains:
        return ""
    rows = ""
    for c in chains:
        last, vals = c[-1], [c[0].from_value] + [t.to_value for t in c]
        kind = {"ดีขึ้น": "N", "แย่ลง": "H"}.get(last.status, "unk")
        rows += (f'<div class="ll-tr"><b>{esc(lc.TESTS[last.code].name_th)}</b>{_spark(vals)}'
                 f'<div class="ll-num">{" → ".join(f"{v:g}" for v in vals)} <span>{esc(last.unit)} ({last.change_pct:+g}%)</span></div>'
                 f'<div class="ll-st"><span class="ll-chip ll-{kind}">{esc(last.status)}</span></div></div>')
    return ('<div class="ll"><h2>เทียบกับครั้งก่อน</h2><div class="ll-trend">' + rows +
            '</div><p class="ll-meta">“ดีขึ้น/แย่ลง” วัดจากระยะห่างจากช่วงอ้างอิงสำรองของระบบ เปอร์เซ็นต์คือการเปลี่ยนแปลงครั้งล่าสุด</p></div>')
