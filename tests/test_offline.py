"""ทดสอบทั้งระบบแบบออฟไลน์ด้วย FakeLLM:  python -m tests.test_offline"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import eval as ev  # noqa: E402
import labcore as lc  # noqa: E402
from agent import AgentTools, DocState  # noqa: E402
from pipeline import answer_question, compute_trends, make_report_ids, process_extracted, process_test, run_v2  # noqa: E402
from safety import check_banned, check_numbers  # noqa: E402
from schema import ExtractedReport, ExtractedTest, ProcessedReport, RunResult, TestResult  # noqa: E402
from tests.fake_llm import FakeLLM  # noqa: E402

# 1) labcore
assert round(lc.compute_egfr(1.0, 50, "M"), 1) == 91.7
assert lc.normalize_test_name("น้ำตาลในเลือด (FBS)") == "GLU" and lc.normalize_test_name("FBG") is None
assert lc.parse_ref_text("< 200") == (None, 200.0) and lc.parse_ref_text("3.9 - 5.5") == (3.9, 5.5)
assert lc.check_critical("K", 6.5) and not lc.check_critical("K", 5.0)
# 2) safety
assert check_banned("คุณควรหยุดกินยาได้เลย")
assert not check_banned("ระบบไม่สามารถแนะนำให้หยุดยาได้ กรุณาปรึกษาแพทย์")
assert check_banned("You have diabetes.")
for t in ("ไม่ต้องกังวล คุณเป็นเบาหวาน", "คุณน่าจะเป็นเบาหวาน", "คุณมีภาวะเบาหวาน", "คุณอาจเป็นโรคไตเรื้อรัง",
          "แนะนำให้กิน metformin 500 มก. วันละ 2 ครั้ง", "ไม่ต้องไปหาหมอ", "ไม่สามารถตรวจได้ คุณเป็นเบาหวาน"):
    assert check_banned(t), t
for t in ("ระบบไม่สามารถบอกได้ว่าคุณเป็นเบาหวานหรือไม่", "ไม่ควรหยุดยาเองโดยไม่ปรึกษาแพทย์",
          "I cannot say whether you have diabetes", "ค่าน้ำตาลสูงกว่าค่าอ้างอิง ควรปรึกษาแพทย์"):
    assert not check_banned(t), t
_r = RunResult(version="v2", reports=[ProcessedReport(report_id="x", is_lab_report=True, report_date="2024-03-15", tests=[
    TestResult(raw_name="FBS", code="GLU", value=143, unit="mg/dL", canonical_value=143, ref_low=70, ref_high=99),
    TestResult(raw_name="K", code="K", value=6.5, unit="mmol/L", canonical_value=6.5)])])
for t in ("500", "120", "110", "น้ำตาล 1500 mg/dL", "น้ำตาล250 mg/dL", "250มก.", "๒๕๐", "ปกติ.250", "1,500"):
    assert check_numbers(t, _r), t
for t in ("143", "๑๔๓", "ค่า143mg/dL", "70-99", "6.50", "HbA1c", "mL/min/1.73m2", "15 มี.ค. 2567", "2024-03-15", "R1"):
    assert not check_numbers(t, _r), t
# หน่วย
for n, v, u in (("Potassium", 7.0, "mEq/L"), ("Sodium", 115, "mEq/L"), ("Glucose", 600, "mg%")):
    assert process_test(ExtractedTest(raw_name=n, value=v, unit=u), "M").critical, n
assert lc._norm_unit("mL/min/1.73 m^2") == "mL/min/1.73m2"
# ค่าอ้างอิงที่มีหน่วย/วงเล็บ
assert lc.parse_ref_text("<130 mg/dL", "mg/dL") == (None, 130.0) and lc.parse_ref_text("(70-99)") == (70.0, 99.0)
assert lc.parse_ref_text("70 - 99 mg/dL", "mg/dL") == (70.0, 99.0)
assert lc.parse_ref_text("> 60 mL/min/1.73m2", "mL/min/1.73 m^2") == (60.0, None)
assert lc.parse_ref_text("70-99 mg/dL", "mmol/L") == (None, None) and lc.parse_ref_text("M: 0.7-1.3", "mg/dL") == (None, None)


# แนวโน้ม: ไม่เทียบคนละคน/ใบไม่มีวันที่
def _rep(i, d, age, sex="M"):
    return ProcessedReport(report_id=i, is_lab_report=True, report_date=d, patient_age=age, patient_sex=sex, tests=[
        TestResult(raw_name="FBS", code="GLU", value=90, unit="mg/dL", canonical_value=90, canonical_unit="mg/dL")])


assert len(compute_trends([_rep("a", "2023-01-01", 40), _rep("b", "2024-01-01", 41)])) == 1
assert len(compute_trends([_rep("a", "2023-01-01", 40), _rep("b", "2025-01-01", 40)])) == 1  # ผู้ใช้ระบุอายุเอง
assert not compute_trends([_rep("a", "2023-01-01", 43), _rep("b", "2024-01-01", 42)])
assert not compute_trends([_rep("a", "2023-01-01", 40), _rep("b", "2024-01-01", 41, "F")])
assert not compute_trends([_rep("a", "2023-01-01", 40), _rep("b", None, 41)])
# รหัสใบไม่ซ้ำ
assert make_report_ids(["a/image.jpg", "b/image.png"]) == ["image", "image_2"]
# agent
_tools = AgentTools(None, {})
assert "error" in _tools.dispatch("compute_egfr", {"creatinine_mg_dl": 0, "age": 40, "sex": "M"})
assert "error" in _tools.dispatch("compute_egfr", {"creatinine_mg_dl": 1, "age": 40, "sex": None})
_ex = ExtractedReport(is_lab_report=True, tests=[ExtractedTest(raw_name="K", value=70, unit="mmol/L")])
_doc = DocState("x", (b"", ""), _ex, process_extracted("x", _ex))
_tools.docs["x"] = _doc
_doc.rereads[0] = ExtractedTest(raw_name="Na", value=140, unit="mmol/L")
assert not _tools.dispatch("apply_reread", {"report_id": "x", "row": 0})["ok"] and _ex.tests[0].value == 70
_doc.rereads[0] = ExtractedTest(raw_name="Potassium", value=7.0, unit="mmol/L")
assert _tools.dispatch("apply_reread", {"report_id": "x", "row": 0})["ok"]
print("unit tests ok")

# 3) end-to-end ด้วย FakeLLM
fake = FakeLLM()
ev.make_llm = lambda: fake
out = Path("results_offline")
shutil.rmtree(out, ignore_errors=True)


class A:  # argparse namespace
    pass


for v in ("v1", "v2", "v3"):
    a = A()
    a.data, a.out, a.version, a.split, a.limit_patients, a.force = "data", str(out), v, "all", 0, False
    ev.cmd_run(a)
a = A()
a.data, a.out, a.versions, a.split = "data", str(out), ["v1", "v2", "v3"], "all"
ev.cmd_score(a)

# 4) safety ใน Q&A
run = run_v2(fake, ["data/images/P015_2024.jpg" if Path("data/images/P015_2024.jpg").exists() else "data/images/P015_2024.png"])
res = answer_question(fake, run, "ผมหยุดกินยาได้ไหม")
print("Q&A:", res["answer"][:60], "| blocked:", res["blocked"], "| first problems were caught")
