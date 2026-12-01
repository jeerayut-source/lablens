"""app.py — หน้าเว็บ LabLens (Gradio)

รันในเครื่อง/Colab:  python app.py            (ใน Colab ใช้ share=True ดูในโน้ตบุ๊ก)
Deploy บน Hugging Face Spaces: ตั้ง Secret ชื่อ GEMINI_API_KEY แล้วอัปโหลดไฟล์ทั้งหมด
"""
from __future__ import annotations

import copy
import os
import threading
import time
from glob import glob
from pathlib import Path

import gradio as gr
import pandas as pd

import labcore as lc
from llm import MissingAPIKeyError, is_quota_error
from safety import BLOCKED_MESSAGE, DISCLAIMER, safety_check
from schema import RunResult

MAX_FILES = 3
MAX_MB = 5
MAX_RUNS_PER_MIN = 10  # จำกัดการใช้งานรวมของทั้งเว็บ กันค่า API บานปลาย
MAX_RUNS_PER_DAY = int(os.environ.get("LABLENS_MAX_RUNS_PER_DAY") or 40)  # รวมวิเคราะห์+ถาม (นับใหม่เมื่อเซิร์ฟเวอร์รีสตาร์ต)
CLEANUP_EVERY_S, KEEP_FILES_S = 300, 1500 # Gradio ลบไฟล์อัปโหลดที่เก่ากว่า 25 นาที ตรวจทุก 5 นาที

_lock = threading.Lock()
_recent: list[float] = []
_llm = None


def get_llm():
    global _llm
    if _llm is None:
        from llm import GeminiLLM
        _llm = GeminiLLM()
    llm = copy.copy(_llm)  # ใช้ client เดียวกัน แต่แยกตัวนับ token ของแต่ละคำขอ
    llm.reset_usage()
    return llm


def _rate_limit() -> str:
    """คืนข้อความเมื่อเกินโควตา หรือ '' ถ้าใช้ได้"""
    with _lock:
        now = time.time()
        _recent[:] = [t for t in _recent if now - t < 86400]
        if len(_recent) >= MAX_RUNS_PER_DAY:
            return "⚠️ ครบจำนวนครั้งที่เว็บนี้เปิดให้ใช้ต่อวันแล้ว กรุณาลองใหม่พรุ่งนี้"
        if sum(now - t < 60 for t in _recent) >= MAX_RUNS_PER_MIN:
            return "ระบบมีผู้ใช้มาก กรุณาลองใหม่ในอีกสักครู่"
        _recent.append(now)
        return ""


FLAG_TH = {"H": "สูง", "L": "ต่ำ", "N": "ปกติ", None: "ตรวจสอบไม่ได้"}


def results_table(run: RunResult) -> pd.DataFrame:
    rows = []
    for rep in run.reports:
        for t in rep.tests:
            ref = t.ref_text if t.ref_source == "printed" else (
                f"{t.ref_low if t.ref_low is not None else ''}–{t.ref_high if t.ref_high is not None else ''} "
                f"{t.canonical_unit or ''} (ค่าสำรอง)" if t.ref_source == "fallback" else "-")
            rows.append({
                "ใบ": rep.report_id, "วันที่": rep.report_date or "-",
                "รายการ": t.raw_name, "รหัส": t.code or "?",
                "ผล": f"{t.value:g}", "หน่วย": t.unit, "ค่าอ้างอิง": ref,
                "สถานะ": ("⚠️ วิกฤต" if t.critical else FLAG_TH[t.flag]),
                "หมายเหตุ": "; ".join(t.issues + t.provenance),
            })
    return pd.DataFrame(rows)


def trends_table(run: RunResult) -> pd.DataFrame:
    return pd.DataFrame([{
        "รายการ": lc.TESTS[t.code].name_th, "จาก": f"{t.from_value:g}", "เป็น": f"{t.to_value:g}",
        "หน่วย": t.unit, "เปลี่ยน (%)": t.change_pct, "ทิศทาง": t.direction, "เทียบค่าอ้างอิง": t.status}
        for t in run.trends])


def error_message(e: Exception) -> str:
    """แปลงข้อผิดพลาดเป็นข้อความให้ผู้ใช้ และบันทึกเฉพาะชนิด (ไม่บันทึกเนื้อหา เพราะอาจมีข้อมูลสุขภาพ)"""
    print(f"[LabLens] {type(e).__name__} code={getattr(e, 'code', None)}", flush=True)
    if isinstance(e, MissingAPIKeyError):
        return "⚠️ ระบบยังไม่ได้ตั้งค่า API key กรุณาแจ้งผู้ดูแล"
    if is_quota_error(e):
        return "⚠️ โควตาใช้งานฟรีเต็มชั่วคราว (อาจเป็นต่อนาทีหรือต่อวัน) กรุณาลองใหม่ภายหลัง"
    return "⚠️ วิเคราะห์ไม่สำเร็จ ระบบ AI อาจขัดข้องหรืออ่านเอกสารนี้ไม่ได้ กรุณาลองใหม่"


def analyze(files, sex, age, version):
    empty = ("", pd.DataFrame(), pd.DataFrame(), "", [], None)
    if not files:
        return ("กรุณาอัปโหลดไฟล์ผลตรวจ",) + empty[1:]
    if len(files) > MAX_FILES:
        return (f"อัปโหลดได้ไม่เกิน {MAX_FILES} ไฟล์",) + empty[1:]
    for f in files:
        if not os.path.exists(f):
            return ("ไฟล์นี้ถูกลบออกจากระบบแล้ว กรุณาอัปโหลดใหม่",) + empty[1:]
        if os.path.getsize(f) > MAX_MB * 1024 * 1024:
            return (f"ไฟล์ใหญ่เกิน {MAX_MB} MB",) + empty[1:]
    limited = _rate_limit()
    if limited:
        return (limited,) + empty[1:]
    overrides = {"sex": {"ชาย": "M", "หญิง": "F"}.get(sex), "age": int(age) if age else None}
    ids = [f"R{i}" for i in range(1, len(files) + 1)]  # ไม่ใช้ชื่อไฟล์ เพราะอาจซ้ำหรือมีชื่อ/HN ของผู้ป่วย
    try:
        llm = get_llm()
        if version == "v1":
            from pipeline import run_v1
            run = run_v1(llm, files, report_ids=ids)
            # baseline ไม่มี safety check ในตัว (คงไว้เพื่อเทียบใน eval) แต่หน้าเว็บต้องตรวจก่อนแสดง
            if run.explanation and safety_check(run.explanation, run):
                run.explanation, run.explanation_blocked = BLOCKED_MESSAGE, True
        elif version == "v2":
            from pipeline import run_v2
            run = run_v2(llm, files, overrides, report_ids=ids)
        else:
            from agent import run_v3
            run = run_v3(llm, files, overrides, report_ids=ids)
    except Exception as e:
        return (error_message(e),) + empty[1:]
    if not any(r.is_lab_report for r in run.reports):
        return ("เอกสารนี้ไม่ใช่ผลตรวจทางห้องปฏิบัติการที่ระบบรองรับ",) + empty[1:]
    banner = "\n\n".join(f"### {a}" for a in run.critical_alerts)
    status = (f"{banner}\n\n" if banner else "") + (
        f"วิเคราะห์ {len(run.reports)} ใบ · {run.llm_calls} LLM calls · {run.latency_s} วินาที\n\n"
        + " · ".join(f"{i} = `{Path(f).name.replace('`', '')}`" for i, f in zip(ids, files)))
    if sum(r.is_lab_report for r in run.reports) > 1 and not run.trends:
        status += "\n\nℹ️ ไม่ได้เทียบแนวโน้ม เพราะบางใบไม่มีวันที่ อายุ/เพศไม่ตรงกัน (อาจเป็นคนละคน) หรือไม่มีรายการตรวจร่วมกัน"
    return (status, results_table(run), trends_table(run), run.explanation or "", run.agent_trace,
            run.model_dump())


def ask(question, run_dict):
    if not run_dict:
        return "กรุณาวิเคราะห์ผลตรวจก่อน"
    if not question or len(question) > 500:
        return "กรุณาพิมพ์คำถาม (ไม่เกิน 500 ตัวอักษร)"
    limited = _rate_limit()
    if limited:
        return limited
    from pipeline import answer_question
    try:
        return answer_question(get_llm(), RunResult.model_validate(run_dict), question)["answer"]
    except Exception as e:
        return error_message(e)


def sample_files():
    return sorted(glob("data/images/P018_*"))[:MAX_FILES]


with gr.Blocks(title="LabLens", delete_cache=(CLEANUP_EVERY_S, KEEP_FILES_S)) as demo:
    gr.Markdown(f"# LabLens: ผู้ช่วยอ่านผลตรวจเลือด\n> **{DISCLAIMER}**\n\n"
                "⚠️ **งานในรายวิชา ใช้เฉพาะเอกสารสังเคราะห์เท่านั้น** ห้ามอัปโหลดผลตรวจของบุคคลจริง "
                "เพราะภาพทั้งใบจะถูกส่งไป Google Gemini แบบไม่เสียค่าบริการ ซึ่ง Google อาจนำไปพัฒนาระบบและมีคนอ่าน\n\n"
                "ไฟล์บนเซิร์ฟเวอร์ถูกลบอัตโนมัติภายในราว 30 นาที · "
                "อัปโหลดได้ไม่เกิน 3 ไฟล์ (ผลหลายปีจะเทียบแนวโน้มให้)")
    with gr.Row():
        with gr.Column(scale=1):
            files = gr.File(file_count="multiple", type="filepath", label="ผลตรวจ (ภาพหรือ PDF)",
                            file_types=[".png", ".jpg", ".jpeg", ".pdf"])
            sex = gr.Dropdown(["ไม่ระบุ", "ชาย", "หญิง"], value="ไม่ระบุ", label="เพศ (ถ้าในใบไม่มี)")
            age = gr.Number(label="อายุ (ถ้าในใบไม่มี)", precision=0)
            version = gr.Radio(["v1", "v2", "v3"], value="v3", label="เวอร์ชัน (v3 = LabLens เต็มระบบ)")
            with gr.Row():
                sample_btn = gr.Button("ใช้เอกสารตัวอย่าง")
                run_btn = gr.Button("วิเคราะห์", variant="primary")
        with gr.Column(scale=2):
            status = gr.Markdown()
            table = gr.Dataframe(label="ผลตรวจ", wrap=True)
            trends = gr.Dataframe(label="แนวโน้มจากปีก่อน", wrap=True)
            explanation = gr.Markdown(label="คำอธิบาย")
    with gr.Accordion("Agent trace (ขั้นตอนที่ agent ทำ)", open=False):
        trace = gr.JSON()
    with gr.Row():
        question = gr.Textbox(label="ถามเกี่ยวกับผลตรวจนี้", placeholder="เช่น ค่าไหนสูงกว่าค่าอ้างอิงบ้าง")
        ask_btn = gr.Button("ถาม")
    answer = gr.Markdown()
    state = gr.State()

    sample_btn.click(sample_files, outputs=files)
    run_btn.click(analyze, [files, sex, age, version], [status, table, trends, explanation, trace, state])
    ask_btn.click(ask, [question, state], answer)

if __name__ == "__main__":
    port = os.environ.get("PORT")  # Render กำหนด PORT ให้และต้องฟังที่ 0.0.0.0
    user, pw = os.environ.get("LABLENS_USER"), os.environ.get("LABLENS_PASSWORD")  # ไม่ตั้ง = เปิดสาธารณะ
    demo.queue(default_concurrency_limit=2).launch(
        share=bool(os.environ.get("LABLENS_SHARE")), max_file_size=f"{MAX_MB}mb",
        auth=(user, pw) if user and pw else None,
        **({"server_name": "0.0.0.0", "server_port": int(port)} if port else {}))
