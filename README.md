---
title: LabLens
emoji: 🩸
sdk: gradio
app_file: app.py
pinned: false
---

# LabLens: Agentic AI ช่วยอ่านและติดตามผลตรวจเลือด

> LabLens ช่วยอ่านผลตรวจเท่านั้น **ไม่ใช่การวินิจฉัยหรือคำแนะนำทางการแพทย์**

🔗 **Live demo:** (ใส่ลิงก์ Hugging Face Space) · 🎥 **วิดีโอ:** (ใส่ลิงก์ YouTube) · 📊 **ผล eval:** `results/summary_test.csv`

## ระบบทำอะไร

อัปโหลดผลตรวจเลือด (ภาพหรือ PDF ได้สูงสุด 3 ปี) แล้วระบบจะ
1. อ่านตารางผลด้วย VLM (Gemini) โดยไม่ดึงชื่อหรือ HN ของผู้ป่วย
2. ตัดสิน สูง/ปกติ/ต่ำ แปลงหน่วย และตรวจค่าวิกฤต **ด้วยโค้ด** (`labcore.py`) ไม่ให้ LLM คิดเลข
3. เรียก **agent** เฉพาะเมื่อมีปัญหา เช่น ชื่อการตรวจที่ไม่รู้จัก ค่าที่เป็นไปไม่ได้ หรือ eGFR ไม่ตรง
4. เทียบแนวโน้มหลายปี (แม้จะต่างหน่วยหรือต่างสถานพยาบาล)
5. เขียนคำอธิบายภาษาง่าย แล้วผ่าน **safety check** ก่อนแสดงผล

| เวอร์ชัน | วิธีการ |
| --- | --- |
| V1 | VLM เรียกครั้งเดียว ทำทุกอย่างเอง (baseline) |
| V2 | VLM อ่าน → โค้ดตัดสิน → VLM อธิบาย → safety check |
| V3 (LabLens) | V2 + agent แก้ปัญหาเฉพาะเคสที่ workflow จัดการไม่ได้ |

## โครงสร้างไฟล์

| ไฟล์ | หน้าที่ |
| --- | --- |
| `labcore.py` | ตรรกะตัวเลขทั้งหมด: ชื่อการตรวจ, แปลงหน่วย, eGFR (CKD-EPI 2021), flag, ค่าวิกฤต, แนวโน้ม |
| `schema.py` | โครงสร้างข้อมูล (Pydantic) |
| `llm.py` | ตัวห่อ Gemini API + นับ token |
| `pipeline.py` | V1, V2, การอธิบายและตอบคำถาม |
| `agent.py` | V3: agent + tools + guardrails |
| `safety.py` | ตรวจตัวเลขที่แต่งขึ้นและถ้อยคำต้องห้าม |
| `eval.py` | รันและวัดผลเทียบ ground truth, ทดสอบคำถามยั่วยุ |
| `app.py` | หน้าเว็บ Gradio |
| `ui.py` | ธีม, CSS และ HTML ของผลลัพธ์ |
| `generate_data.py` | สร้างผลแล็บสังเคราะห์ + ground truth (ดู `README_data.md`) |
| `tests/` | ทดสอบออฟไลน์ด้วย LLM ปลอม (ไม่เรียก API) |
| `LabLens_Colab.ipynb` | โน้ตบุ๊กสำหรับรันทุกอย่างใน Colab |

## เริ่มใช้งาน

```bash
pip install -r requirements.txt
python generate_data.py --out data --seed 42     # สร้างข้อมูล
python -m tests.test_offline                      # ทดสอบโค้ดโดยไม่เรียก API
export GEMINI_API_KEY=...                         # อย่า commit key
python eval.py run --version v3 --split dev       # รันจริง
python eval.py score --versions v1 v2 v3 --split dev
python app.py                                     # หน้าเว็บ
```

หรือเปิด `LabLens_Colab.ipynb` ใน Google Colab แล้วทำตามทีละ cell

## Deploy บน Render (ฟรี)

1. อัปโหลดโฟลเดอร์นี้ขึ้น GitHub โดยให้ `render.yaml` อยู่ชั้นบนสุดของ repo
2. Render → New → Blueprint → เลือก repo
3. วาง `GEMINI_API_KEY` ในหน้า Render (ตั้ง `LABLENS_USER`/`LABLENS_PASSWORD` ถ้าต้องการให้ล็อกอินก่อนใช้)
4. ถ้าไม่มีคนใช้ 15 นาทีเว็บจะหลับ การเปิดครั้งถัดไปใช้เวลาราว 1 นาที

## Deploy บน Hugging Face Spaces (ทางเลือก ต้องใช้ ZeroGPU หรือบัญชี PRO)

1. สร้าง Space ใหม่ เลือก SDK = Gradio
2. อัปโหลดไฟล์ทั้งหมดในโฟลเดอร์นี้ (รวม `data/images/` สำหรับปุ่ม "ใช้เอกสารตัวอย่าง")
3. Settings → Secrets: เพิ่ม `GEMINI_API_KEY` (และ `LABLENS_MODEL` ถ้าจะเปลี่ยนรุ่น)
4. ตั้ง spend limit ที่ Google AI Studio ก่อนเปิดลิงก์ให้คนอื่นใช้

## Guardrails

- ตัวเลขทุกตัวคำนวณด้วยโค้ด, ค่าวิกฤตแจ้งด้วยข้อความที่โค้ดสร้าง (ไม่ผ่าน LLM)
- Agent ใส่ตัวเลขเองไม่ได้ ต้องอ่านภาพซ้ำ (`reread_row`) แล้ว `apply_reread`, ใช้ tool ได้ไม่เกิน 8 ครั้ง
- คำอธิบายต้องผ่าน safety check (ตัวเลขต้องมีในตาราง, ห้ามวินิจฉัย/แนะนำยา) ไม่ผ่าน 2 ครั้งจะแสดงแค่ตาราง
- ข้อความในเอกสารถือเป็นข้อมูล ไม่ใช่คำสั่ง (ทดสอบด้วยใบที่ฝัง prompt injection)
- ไม่ดึงชื่อ/HN, ลบไฟล์ที่อัปโหลดอัตโนมัติภายในราว 30 นาที, จำกัดขนาดไฟล์และจำนวนครั้งต่อนาที
- ใช้เฉพาะเอกสารสังเคราะห์: ภาพทั้งใบถูกส่งไป Gemini แบบไม่เสียค่าบริการ ซึ่ง Google อาจนำไปพัฒนาระบบและมีคนอ่าน

## ข้อจำกัด

- ข้อมูลทดสอบเป็นข้อมูลสังเคราะห์ (ดู `README_data.md`)
- Safety check ใช้ pattern จึงจับได้เฉพาะรูปแบบที่กำหนด
- ค่าอ้างอิงสำรองและค่าวิกฤตอาจต่างจากห้องแล็บจริง
