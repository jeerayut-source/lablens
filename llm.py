"""llm.py — ตัวห่อ Gemini API (google-genai SDK)

ตั้งค่าผ่าน environment variable:
  GEMINI_API_KEY      คีย์ API (ใน Colab เก็บใน Secrets)
  LABLENS_MODEL       ชื่อโมเดล (ค่าเริ่มต้นด้านล่าง — เช็คชื่อรุ่นล่าสุดใน Google AI Studio)
  LABLENS_PRICE_IN    ราคา USD ต่อ 1 ล้าน input tokens  (เอาจากหน้า pricing ของ Gemini)
  LABLENS_PRICE_OUT   ราคา USD ต่อ 1 ล้าน output tokens
  LABLENS_USD_THB     อัตราแลกเปลี่ยน USD→THB
"""
from __future__ import annotations

import mimetypes
import os
import time
from pathlib import Path
from typing import Any, Type

from pydantic import BaseModel

DEFAULT_MODEL = os.environ.get("LABLENS_MODEL") or "gemini-3.5-flash-lite"


class MissingAPIKeyError(RuntimeError):
    """ยังไม่ได้ตั้ง GEMINI_API_KEY"""


def is_quota_error(e: Exception) -> bool:
    return getattr(e, "code", None) == 429 or "RESOURCE_EXHAUSTED" in str(e)


def file_to_bytes(path: str | Path) -> tuple[bytes, str]:
    path = Path(path)
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if path.suffix.lower() == ".jpg":
        mime = "image/jpeg"
    return path.read_bytes(), mime


def cost_thb(input_tokens: int, output_tokens: int) -> float | None:
    """คืนต้นทุนเป็นบาท หรือ None ถ้ายังไม่ได้ตั้งราคา"""
    try:
        p_in = float(os.environ["LABLENS_PRICE_IN"])
        p_out = float(os.environ["LABLENS_PRICE_OUT"])
        fx = float(os.environ["LABLENS_USD_THB"])
    except (KeyError, ValueError):
        return None
    return (input_tokens * p_in + output_tokens * p_out) / 1e6 * fx


class GeminiLLM:
    def __init__(self, api_key: str | None = None, model: str = DEFAULT_MODEL, max_retries: int = 4):
        from google import genai
        from google.genai import types

        self.types = types
        api_key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
        if not api_key:
            raise MissingAPIKeyError("ยังไม่ได้ตั้ง GEMINI_API_KEY")
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=90_000))  # มิลลิวินาที
        self.model = model
        self.max_retries = max_retries
        self.reset_usage()

    # ---------- การนับการใช้งาน ----------
    def reset_usage(self):
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def _track(self, resp):
        self.calls += 1
        um = getattr(resp, "usage_metadata", None)
        if um is not None:
            self.input_tokens += um.prompt_token_count or 0
            self.output_tokens += (um.candidates_token_count or 0) + (getattr(um, "thoughts_token_count", 0) or 0)

    def _generate(self, contents, config):
        delay = 2.0
        for attempt in range(self.max_retries):
            try:
                resp = self.client.models.generate_content(model=self.model, contents=contents, config=config)
                self._track(resp)
                return resp
            except Exception as e:  # 429 / 5xx → รอแล้วลองใหม่
                msg = str(e)
                retriable = any(code in msg for code in ("429", "500", "503", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))
                if not retriable or attempt == self.max_retries - 1:
                    raise
                time.sleep(delay)
                delay *= 2

    # ---------- ส่วนประกอบของข้อความ ----------
    def image_part(self, data: bytes, mime: str):
        return self.types.Part.from_bytes(data=data, mime_type=mime)

    def text_part(self, text: str):
        return self.types.Part.from_text(text=text)

    # ---------- เรียกแบบได้ JSON ตาม schema ----------
    def generate_json(self, parts: list, schema: Type[BaseModel], system: str) -> BaseModel:
        config = self.types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=schema,
        )  # ไม่ส่ง temperature: Gemini 3.5+ ไม่ใช้แล้ว และ Google แจ้งว่ารุ่นถัดไปจะคืน error
        resp = self._generate(parts, config)
        parsed = getattr(resp, "parsed", None)
        if isinstance(parsed, schema):
            return parsed
        return schema.model_validate_json(resp.text)

    # ---------- เรียกแบบได้ข้อความ ----------
    def generate_text(self, parts: list, system: str) -> str:
        config = self.types.GenerateContentConfig(system_instruction=system)
        resp = self._generate(parts, config)
        return (resp.text or "").strip()

    # ---------- สำหรับ agent (function calling แบบควบคุมเอง) ----------
    def function_declaration(self, name: str, description: str, properties: dict, required: list[str]):
        return self.types.FunctionDeclaration(
            name=name,
            description=description,
            parameters={"type": "OBJECT", "properties": properties, "required": required},
        )

    def tool_step(self, contents: list, declarations: list, system: str):
        """เรียกโมเดลหนึ่งรอบ คืน (รายการ function call [(name, args)], content ของโมเดล, ข้อความ)"""
        config = self.types.GenerateContentConfig(
            system_instruction=system,
            tools=[self.types.Tool(function_declarations=declarations)],
        )
        resp = self._generate(contents, config)
        calls = [(fc.name, dict(fc.args or {})) for fc in (resp.function_calls or [])]
        model_content = resp.candidates[0].content if resp.candidates else None
        text = ""
        try:
            text = resp.text or ""
        except Exception:
            pass
        return calls, model_content, text

    def user_content(self, parts: list):
        return self.types.Content(role="user", parts=parts)

    def function_response_part(self, name: str, result: Any):
        return self.types.Part.from_function_response(name=name, response={"result": result})
