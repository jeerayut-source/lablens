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

import ui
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


def error_message(e: Exception) -> str:
    """แปลงข้อผิดพลาดเป็นข้อความให้ผู้ใช้ และบันทึกเฉพาะชนิด (ไม่บันทึกเนื้อหา เพราะอาจมีข้อมูลสุขภาพ)"""
    print(f"[LabLens] {type(e).__name__} code={getattr(e, 'code', None)}", flush=True)
    if isinstance(e, MissingAPIKeyError):
        return "⚠️ ระบบยังไม่ได้ตั้งค่า API key กรุณาแจ้งผู้ดูแล"
    if is_quota_error(e):
        return "⚠️ โควตาใช้งานฟรีเต็มชั่วคราว (อาจเป็นต่อนาทีหรือต่อวัน) กรุณาลองใหม่ภายหลัง"
    return "⚠️ วิเคราะห์ไม่สำเร็จ ระบบ AI อาจขัดข้องหรืออ่านเอกสารนี้ไม่ได้ กรุณาลองใหม่"


def analyze(files, sex, age, version):
    def stop(msg):  # (status, explanation, reports, trends, table, trace, state)
        return ui.notice(msg), "", ui.EMPTY, "", pd.DataFrame(), [], None

    if not files:
        return stop("กรุณาอัปโหลดไฟล์ผลตรวจ หรือกด “ใช้เอกสารตัวอย่าง” ก่อน")
    if len(files) > MAX_FILES:
        return stop(f"อัปโหลดได้ไม่เกิน {MAX_FILES} ไฟล์")
    for f in files:
        if not os.path.exists(f):
            return stop("ไฟล์นี้ถูกลบออกจากระบบแล้ว กรุณาอัปโหลดใหม่")
        if os.path.getsize(f) > MAX_MB * 1024 * 1024:
            return stop(f"ไฟล์ใหญ่เกิน {MAX_MB} MB")
    limited = _rate_limit()
    if limited:
        return stop(limited)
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
        return stop(error_message(e))
    if not any(r.is_lab_report for r in run.reports):
        return stop("เอกสารนี้ไม่ใช่ผลตรวจทางห้องปฏิบัติการที่ระบบรองรับ")
    return (ui.status_html(run, ids, [Path(f).name for f in files]),
            f"### สรุปให้เข้าใจง่าย\n\n{run.explanation}" if run.explanation else "",
            ui.reports_html(run), ui.trends_html(run), results_table(run), run.agent_trace, run.model_dump())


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
    gr.HTML(ui.header(DISCLAIMER), padding=False)
    with gr.Row(equal_height=False):
        with gr.Column(scale=4, min_width=300, elem_classes="ll-side"):
            files = gr.File(file_count="multiple", type="filepath", height=190,
                            label=f"ใบผลเลือด (ภาพหรือ PDF ไม่เกิน {MAX_FILES} ใบ ใบละ {MAX_MB} MB)",
                            file_types=[".png", ".jpg", ".jpeg", ".pdf"])
            sample_btn = gr.Button("ใช้เอกสารตัวอย่าง")
            run_btn = gr.Button("วิเคราะห์", variant="primary", size="lg")
            with gr.Accordion("ตัวเลือกเพิ่มเติม", open=False):
                sex = gr.Dropdown(["ไม่ระบุ", "ชาย", "หญิง"], value="ไม่ระบุ", label="เพศ", info="ใช้เมื่อในใบไม่มี")
                age = gr.Number(label="อายุ (ปี)", info="ใช้เมื่อในใบไม่มี", precision=0, minimum=0, maximum=120)
                version = gr.Radio([("V1 AI ทำเองทั้งหมด", "v1"), ("V2 โค้ดตัดสิน", "v2"), ("V3 เต็มระบบ", "v3")],
                                   value="v3", label="เวอร์ชัน")
        with gr.Column(scale=8, min_width=320):
            status = gr.HTML(padding=False)
            explanation = gr.Markdown(elem_classes="ll-explain")
            reports = gr.HTML(ui.EMPTY, padding=False)
            trends = gr.HTML(padding=False)
            with gr.Column(visible=False, elem_classes="ll-qa") as qa:
                gr.HTML('<div class="ll"><h2>ถามเกี่ยวกับผลนี้</h2></div>', padding=False)
                with gr.Row(equal_height=True):
                    question = gr.Textbox(show_label=False, container=False, scale=5, max_length=500,
                                          placeholder="เช่น ค่าไหนสูงกว่าค่าอ้างอิงบ้าง")
                    ask_btn = gr.Button("ถาม", scale=1, min_width=90)
                gr.Examples([["ค่าไหนผิดปกติบ้าง"], ["ควรถามแพทย์เรื่องอะไรบ้าง"], ["LDL คืออะไร"]], question, label="ตัวอย่างคำถาม")
                answer = gr.Markdown()
            with gr.Accordion("รายละเอียดทางเทคนิค", open=False):
                table = gr.Dataframe(label="ตารางข้อมูลทั้งหมด", wrap=True)
                trace = gr.JSON(label="ขั้นตอนที่ agent ทำ")
    state = gr.State()

    sample_btn.click(sample_files, outputs=files)
    run_btn.click(analyze, [files, sex, age, version],
                  [status, explanation, reports, trends, table, trace, state]).then(
        lambda s: (gr.update(visible=bool(s)), "", ""), state, [qa, question, answer], api_visibility="private")
    gr.on([ask_btn.click, question.submit], ask, [question, state], answer, api_name="ask")
if __name__ == "__main__":
    port = os.environ.get("PORT")  # Render กำหนด PORT ให้และต้องฟังที่ 0.0.0.0
    user, pw = os.environ.get("LABLENS_USER"), os.environ.get("LABLENS_PASSWORD")  # ไม่ตั้ง = เปิดสาธารณะ
    demo.queue(default_concurrency_limit=2).launch(
        share=bool(os.environ.get("LABLENS_SHARE")), max_file_size=f"{MAX_MB}mb",
        auth=(user, pw) if user and pw else None, auth_message="LabLens งานในรายวิชา ใช้เฉพาะเอกสารสังเคราะห์", **ui.LAUNCH_STYLE,
        **({"server_name": "0.0.0.0", "server_port": int(port)} if port else {}))
