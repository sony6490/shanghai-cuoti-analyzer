# -*- coding: utf-8 -*-
"""上海初中错题分析系统本地 Web 服务（基于 Python 标准库 ThreadingHTTPServer）。"""

from __future__ import annotations

import argparse
import html
import json
import mimetypes
import os
import re
import socket
import threading
import time
import urllib.parse
import uuid
import webbrowser
from email.parser import BytesParser
from email.policy import default as email_default_policy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from analyzer import (
    analyze_mistakes,
    classify_subject,
    enrich_structured_mistake,
    generate_targeted_practice,
    grade_practice_answers,
    review_mistakes_batch,
)
from curriculum import SHANGHAI_GRADES, get_grade_config, get_subject_names_for_grade
from database import (
    BASE_DIR,
    DATA_DIR,
    LLM_PRESETS,
    TRASH_RETENTION_DAYS,
    UPLOADS_DIR,
    create_document,
    create_practice_set,
    create_review_report,
    delete_document,
    delete_documents_batch,
    delete_mistake,
    delete_mistakes_batch,
    delete_review_report,
    ensure_dirs,
    get_document,
    get_mistake,
    get_mistakes_by_ids,
    get_practice_set,
    get_review_report,
    get_setting,
    get_stats,
    init_db,
    list_analysis_history,
    list_documents,
    list_history_timeline,
    list_mistakes,
    list_practice_sets,
    list_review_reports,
    list_trash,
    purge_expired_trash,
    purge_trash_items,
    record_analysis_snapshot,
    replace_mistakes_for_document,
    restore_trash_items,
    set_setting,
    submit_practice_set,
    update_document,
    update_mistake,
    upsert_structured_mistake,
)
from extractor import extract_content
from llm_client import (
    LLMNotConfiguredError,
    fetch_available_models,
    get_active_model_name,
    get_llm_config,
    is_llm_ready,
    test_connection,
)

STATIC_DIR = BASE_DIR / "static"
JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}{'*' * (len(key) - 8)}{key[-4:]}"


def _parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """使用标准库 email.parser 解析 multipart/form-data（兼容 Python 3.14）。"""
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default_policy).parsebytes(header_bytes + body)
    fields: dict[str, str] = {}
    files: list[dict[str, Any]] = []

    if not msg.is_multipart():
        return fields, files

    for part in msg.iter_parts():
        disp = part.get("Content-Disposition", "")
        if not disp:
            continue
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename is not None:
            files.append(
                {
                    "field": name or "file",
                    "filename": os.path.basename(filename),
                    "content": payload,
                    "content_type": part.get_content_type(),
                }
            )
        elif name:
            fields[name] = payload.decode("utf-8", errors="replace")
    return fields, files


def _build_demo_records() -> dict[str, Any]:
    """导入两条上海初一典型错题（数学、英语）供立即体验知识库、讲解与练习功能。"""
    doc1 = create_document(
        original_filename="上海初一数学_期中易错题_平行线与整式.txt",
        file_ext=".txt",
        file_size=320,
        stored_path="",
        render_images=[],
        extracted_text=(
            "1. 已知直线 AB ∥ CD，直线 EF 分别交 AB、CD 于点 E、F，EG 平分 ∠AEF。"
            "若 ∠1 = 50°，求 ∠2 的度数。\n"
            "2. 计算：(2a - 3b)²"
        ),
        grade_id="grade_7",
        detected_subject="数学",
        subject_confidence=0.98,
        subject_reason="包含“平行线”“∠AEF”“(2a - 3b)²”等上海七年级数学典型核心内容",
        confirmed_subject="数学",
        notes="示例演示错题",
    )
    m1 = replace_mistakes_for_document(
        document_id=doc1["id"],
        grade_id="grade_7",
        subject="数学",
        items=[
            {
                "question_text": "计算：(2a - 3b)²",
                "student_answer": "4a² - 9b²",
                "correct_answer": "4a² - 12ab + 9b²",
                "error_type": "公式定理误用",
                "error_analysis": "误将【完全平方公式】当成了【平方差公式】，漏掉了中间交叉项 -2×(2a)×(3b) = -12ab，这是初一上学期整式乘除最高频的典型错误。",
                "knowledge_points": ["整式的乘除", "完全平方公式"],
                "knowledge_explanation": "上海初一数学中，完全平方公式为 (x ± y)² = x² ± 2xy + y²，口诀是“首平方、尾平方，首尾两倍放中央，符号看中间”。当括号内是减号时，末项 (+y)² 依然是正号，只有交叉项 -2xy 带负号。",
                "key_reminder": "两数和差的平方有三项，千万别漏掉中间的 2ab！",
                "difficulty": "基础",
            }
        ],
    )
    p1 = create_practice_set(
        mistake_id=m1[0]["id"],
        grade_id="grade_7",
        subject="数学",
        target_weakness="完全平方公式展开漏交叉项及符号判断",
        difficulty="阶梯巩固（基础+变式）",
        questions=[
            {
                "index": 1,
                "type": "选择题",
                "stem": "下列各式中，与 (3x - 2y)² 相等的是（ ）",
                "options": [
                    "A. 9x² - 4y²",
                    "B. 9x² - 6xy + 4y²",
                    "C. 9x² - 12xy + 4y²",
                    "D. 9x² + 12xy - 4y²",
                ],
                "answer": "C",
                "solution": "根据完全平方公式：(3x - 2y)² = (3x)² - 2·3x·2y + (2y)² = 9x² - 12xy + 4y²。",
                "trap_tip": "A 漏了交叉项，B 忘了乘以 2，D 弄错了尾项符号。",
            },
            {
                "index": 2,
                "type": "填空题",
                "stem": "若 x² + kx + 16 是一个完全平方式，则常数 k 的值为 ________。",
                "options": [],
                "answer": "±8",
                "solution": "16 = 4²，完全平方式可能是 (x + 4)² 或 (x - 4)²，因此中间项 kx = ±2·x·4 = ±8x，故 k = ±8。",
                "trap_tip": "注意完全平方式包含“和的平方”与“差的平方”两种情况，不要漏掉 -8！",
            },
        ],
    )

    doc2 = create_document(
        original_filename="上海初一英语_Unit3语法易错.txt",
        file_ext=".txt",
        file_size=240,
        stored_path="",
        render_images=[],
        extracted_text="Tom's father has been to Beijing twice, so he knows a lot about it. (改为否定句)",
        grade_id="grade_7",
        detected_subject="英语",
        subject_confidence=0.97,
        subject_reason="包含英文句型转换与现在完成时 has been to 语法点",
        confirmed_subject="英语",
        notes="示例演示错题",
    )
    replace_mistakes_for_document(
        document_id=doc2["id"],
        grade_id="grade_7",
        subject="英语",
        items=[
            {
                "question_text": "用所给词的适当形式填空：My brother ________ (go) to Shanghai Science Museum twice since last year.",
                "student_answer": "has gone",
                "correct_answer": "has been",
                "error_type": "概念混淆",
                "error_analysis": "混淆了 has gone to（去了某地还没回来）和 has been to（去过某地已经回来，常与 twice/never/ever 连用）。句中出现 twice（两次），说明是去过的经历。",
                "knowledge_points": ["现在完成时", "have been to 与 have gone to 辨析"],
                "knowledge_explanation": "上海初一英语（牛津上海版）重点辨析：1）have/has been to + 地点：表示“曾去过某地”，人已回来，常与 once, twice, never, ever 连用；2）have/has gone to + 地点：表示“去某地了”，人还在途中或目的地；3）have/has been in + 地点 + 一段时间：表示“在某地待了多久”。",
                "key_reminder": "看见次数（once/twice）或 ever/never，果断选 been to！",
                "difficulty": "基础",
            }
        ],
    )
    return {"documents": 2, "mistakes": 2, "practices": 1, "sample_practice_id": p1["id"]}


class CuotiHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # 保持控制台输出简洁清晰
        pass

    def _send_cors_headers(self) -> None:
        origin = self.headers.get("Origin") or "*"
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        if self.headers.get("Access-Control-Request-Private-Network") == "true":
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, content: bytes, content_type: str, status: int = 200, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        if filename:
            quoted = urllib.parse.quote(filename)
            self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quoted}")
        self.end_headers()
        self.wfile.write(content)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Allow", "GET, POST, PATCH, DELETE, OPTIONS")
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            return self._serve_static(STATIC_DIR / "index.html")
        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            return self._serve_safe_file(STATIC_DIR, rel)
        if path.startswith("/files/"):
            rel = urllib.parse.unquote(path[len("/files/") :])
            return self._serve_safe_file(DATA_DIR, rel)

        if path == "/api/health":
            current_grade = get_setting("current_grade", "grade_7")
            grade_cfg = get_grade_config(current_grade)
            return self._send_json(
                {
                    "ok": True,
                    "service": "shanghai-cuoti-kb",
                    "current_grade": current_grade,
                    "current_grade_name": grade_cfg.get("name", current_grade),
                    "llm_ready": is_llm_ready(),
                    "stats": get_stats(current_grade),
                }
            )

        if path == "/api/bootstrap":
            current_grade = get_setting("current_grade", "grade_7")
            llm_cfg = get_llm_config()
            safe_cfg = {
                "provider": llm_cfg["provider"],
                "base_url": llm_cfg["base_url"],
                "text_model": llm_cfg["text_model"],
                "fast_model": llm_cfg["fast_model"],
                "vision_model": llm_cfg["vision_model"],
                "use_vision": llm_cfg["use_vision"],
                "has_api_key": bool(llm_cfg["api_key"]),
                "api_key_masked": _mask_key(llm_cfg["api_key"]),
                "llm_ready": is_llm_ready(llm_cfg),
            }
            return self._send_json(
                {
                    "grades": SHANGHAI_GRADES,
                    "current_grade": current_grade,
                    "llm_presets": LLM_PRESETS,
                    "llm_config": safe_cfg,
                    "stats": get_stats(current_grade),
                    "all_stats": get_stats("all"),
                }
            )

        if path == "/api/stats":
            grade_id = qs.get("grade_id", [get_setting("current_grade", "grade_7")])[0]
            return self._send_json({"stats": get_stats(grade_id)})

        if path == "/api/history/timeline":
            grade_id = qs.get("grade_id", [None])[0]
            subject = qs.get("subject", [None])[0]
            date_range = qs.get("date_range", [None])[0]
            start_date = qs.get("start_date", [None])[0]
            end_date = qs.get("end_date", [None])[0]
            keyword = qs.get("keyword", [None])[0]
            limit = int(qs.get("limit", ["50"])[0] or 50)
            return self._send_json(
                {
                    "timeline": list_history_timeline(
                        grade_id=grade_id,
                        subject=subject,
                        date_range=date_range,
                        start_date=start_date,
                        end_date=end_date,
                        keyword=keyword,
                        limit=limit,
                    )
                }
            )

        if path == "/api/trash":
            return self._send_json(list_trash(TRASH_RETENTION_DAYS))

        if path == "/api/history/reviews":
            limit = int(qs.get("limit", ["20"])[0] or 20)
            return self._send_json({"reviews": list_review_reports(limit=limit)})

        if re.match(r"^/api/history/reviews/[^/]+$", path):
            review_id = path.split("/")[4]
            rv = get_review_report(review_id)
            if not rv:
                return self._send_json({"error": "Review 报告不存在"}, 404)
            covered_mistakes = get_mistakes_by_ids(rv.get("mistake_ids") or [])
            return self._send_json({"review": rv, "mistakes": covered_mistakes})

        if path == "/api/documents":
            grade_id = qs.get("grade_id", [None])[0]
            subject = qs.get("subject", [None])[0]
            date_range = qs.get("date_range", [None])[0]
            start_date = qs.get("start_date", [None])[0]
            end_date = qs.get("end_date", [None])[0]
            return self._send_json(
                {
                    "documents": list_documents(
                        grade_id=grade_id,
                        subject=subject,
                        date_range=date_range,
                        start_date=start_date,
                        end_date=end_date,
                    )
                }
            )

        if path.startswith("/api/documents/"):
            doc_id = path.split("/")[3]
            doc = get_document(doc_id)
            if not doc:
                return self._send_json({"error": "资料不存在"}, 404)
            doc_mistakes = list_mistakes(document_id=doc_id)
            return self._send_json({"document": doc, "mistakes": doc_mistakes})

        if path == "/api/mistakes":
            grade_id = qs.get("grade_id", [None])[0]
            subject = qs.get("subject", [None])[0]
            status = qs.get("mastery_status", [None])[0]
            keyword = qs.get("keyword", [None])[0]
            sub_category = qs.get("sub_category", [None])[0]
            source = qs.get("source", [None])[0]
            date_range = qs.get("date_range", [None])[0]
            start_date = qs.get("start_date", [None])[0]
            end_date = qs.get("end_date", [None])[0]
            document_id = qs.get("document_id", [None])[0]
            return self._send_json(
                {
                    "mistakes": list_mistakes(
                        grade_id=grade_id,
                        subject=subject,
                        mastery_status=status,
                        keyword=keyword,
                        sub_category=sub_category,
                        source=source,
                        date_range=date_range,
                        start_date=start_date,
                        end_date=end_date,
                        document_id=document_id,
                    )
                }
            )

        if path.startswith("/api/mistakes/"):
            mistake_id = path.split("/")[3]
            mistake = get_mistake(mistake_id)
            if not mistake:
                return self._send_json({"error": "错题不存在"}, 404)
            practices = list_practice_sets(mistake_id=mistake_id)
            history = list_analysis_history(mistake_id)
            return self._send_json({"mistake": mistake, "practices": practices, "history": history})

        if path.startswith("/api/jobs/"):
            job_id = path.split("/")[3]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                snapshot = dict(job) if job else None
            if not snapshot:
                return self._send_json({"error": "任务不存在或已过期"}, 404)
            snapshot["elapsed_sec"] = round(
                (snapshot.get("finished_at") or time.monotonic()) - snapshot["started_at"], 1
            )
            return self._send_json(snapshot)

        if path == "/api/practices":
            mistake_id = qs.get("mistake_id", [None])[0]
            grade_id = qs.get("grade_id", [None])[0]
            return self._send_json({"practices": list_practice_sets(mistake_id=mistake_id, grade_id=grade_id)})

        if path == "/api/export/mistakes":
            grade_id = qs.get("grade_id", [get_setting("current_grade", "grade_7")])[0]
            subject = qs.get("subject", ["全部"])[0]
            date_range = qs.get("date_range", [None])[0]
            start_date = qs.get("start_date", [None])[0]
            end_date = qs.get("end_date", [None])[0]
            return self._export_printable_html(
                grade_id,
                subject,
                date_range=date_range,
                start_date=start_date,
                end_date=end_date,
            )

        return self._send_json({"error": "接口不存在"}, 404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/settings/grade":
                data = self._read_json_body()
                grade_id = str(data.get("grade_id", "grade_7"))
                valid_ids = {g["id"] for g in SHANGHAI_GRADES}
                if grade_id not in valid_ids:
                    return self._send_json({"error": "无效的年级编号"}, 400)
                set_setting("current_grade", grade_id)
                grade_cfg = get_grade_config(grade_id)
                return self._send_json(
                    {
                        "current_grade": grade_id,
                        "grade": grade_cfg,
                        "stats": get_stats(grade_id),
                    }
                )

            if path == "/api/settings/llm":
                data = self._read_json_body()
                existing = get_llm_config()
                new_key = str(data.get("api_key", "")).strip()
                if not new_key and data.get("keep_existing_key", True):
                    new_key = existing.get("api_key", "")
                cfg = {
                    "provider": str(data.get("provider", existing["provider"])).strip(),
                    "base_url": str(data.get("base_url", existing["base_url"])).strip().rstrip("/"),
                    "api_key": new_key,
                    "text_model": str(data.get("text_model", existing["text_model"])).strip(),
                    "fast_model": str(data.get("fast_model", existing.get("fast_model", ""))).strip(),
                    "vision_model": str(data.get("vision_model", existing["vision_model"])).strip(),
                    "use_vision": bool(data.get("use_vision", existing["use_vision"])),
                }
                set_setting("llm_config", cfg)
                return self._send_json(
                    {
                        "ok": True,
                        "llm_config": {
                            **{k: v for k, v in cfg.items() if k != "api_key"},
                            "has_api_key": bool(cfg["api_key"]),
                            "api_key_masked": _mask_key(cfg["api_key"]),
                            "llm_ready": is_llm_ready(cfg),
                        },
                    }
                )

            if path == "/api/settings/llm/test":
                data = self._read_json_body()
                existing = get_llm_config()
                test_cfg = {
                    "provider": data.get("provider", existing["provider"]),
                    "base_url": data.get("base_url", existing["base_url"]),
                    "api_key": str(data.get("api_key", "")).strip() or existing["api_key"],
                    "text_model": data.get("text_model", existing["text_model"]),
                    "vision_model": data.get("vision_model", existing["vision_model"]),
                }
                return self._send_json(test_connection(test_cfg))

            if path == "/api/settings/llm/models":
                data = self._read_json_body()
                existing = get_llm_config()
                query_cfg = {
                    "provider": data.get("provider", existing["provider"]),
                    "base_url": data.get("base_url", existing["base_url"]),
                    "api_key": str(data.get("api_key", "")).strip() or existing["api_key"],
                }
                return self._send_json(fetch_available_models(query_cfg))

            if path == "/api/demo/seed":
                res = _build_demo_records()
                return self._send_json({"ok": True, **res})

            if path == "/api/documents/upload":
                return self._handle_upload()

            if path == "/api/documents/batch-delete":
                data = self._read_json_body()
                doc_ids = data.get("document_ids") or []
                permanent = bool(data.get("permanent", False))
                deleted = delete_documents_batch(doc_ids, permanent=permanent)
                return self._send_json({"ok": True, "deleted": deleted, "permanent": permanent})

            if path == "/api/mistakes/batch-delete":
                data = self._read_json_body()
                mistake_ids = data.get("mistake_ids") or []
                permanent = bool(data.get("permanent", False))
                deleted = delete_mistakes_batch(mistake_ids, permanent=permanent)
                return self._send_json({"ok": True, "deleted": deleted, "permanent": permanent})

            if path == "/api/trash/restore":
                data = self._read_json_body()
                item_type = str(data.get("type", "")).strip()
                ids = data.get("ids") or []
                restored = restore_trash_items(item_type, ids)
                return self._send_json({"ok": True, "restored": restored})

            if path == "/api/trash/purge":
                data = self._read_json_body()
                item_type = str(data.get("type", "")).strip()
                ids = data.get("ids") or []
                res = purge_trash_items(item_type, ids)
                return self._send_json({"ok": True, "purged": res})

            if path == "/api/mistakes/import-structured":
                data = self._read_json_body()
                grade_id = str(data.get("grade_id") or get_setting("current_grade", "grade_7")).strip()
                valid_ids = {g["id"] for g in SHANGHAI_GRADES}
                if grade_id not in valid_ids:
                    grade_id = get_setting("current_grade", "grade_7")
                subject = str(data.get("subject") or "语文").strip()
                sub_category = str(data.get("sub_category") or "").strip()
                question_text = str(data.get("question_text") or "").strip()
                if not question_text:
                    return self._send_json({"error": "question_text 不能为空"}, 400)

                student_answer = str(data.get("student_answer") or "").strip()
                correct_answer = str(data.get("correct_answer") or "").strip()
                raw_expl = str(data.get("raw_explanation") or data.get("knowledge_explanation") or "").strip()
                raw_analysis = str(data.get("error_analysis") or "").strip()
                if not raw_analysis:
                    if student_answer and correct_answer:
                        raw_analysis = f"作答为「{student_answer}」，正确答案为「{correct_answer}」。{raw_expl}".strip()
                    else:
                        raw_analysis = raw_expl or "由伴随采集插件记录，建议结合考点复习并点击「AI 深度精讲」。"

                kps = data.get("knowledge_points")
                if isinstance(kps, str):
                    kps = [kps]
                if not kps:
                    kps = [sub_category] if sub_category else [subject]

                error_type = str(data.get("error_type") or ("薄弱知识卡" if "生字" in sub_category or "诗词" in sub_category or "文言" in sub_category else "概念混淆")).strip()
                key_reminder = str(data.get("key_reminder") or "").strip()
                difficulty = str(data.get("difficulty") or "中等").strip()
                knowledge_explanation = raw_expl

                enriched = False
                if bool(data.get("auto_enrich")) and is_llm_ready():
                    try:
                        ai_res = enrich_structured_mistake(
                            {
                                "grade_id": grade_id,
                                "subject": subject,
                                "sub_category": sub_category,
                                "question_text": question_text,
                                "student_answer": student_answer,
                                "correct_answer": correct_answer,
                                "error_analysis": raw_analysis,
                                "knowledge_explanation": raw_expl,
                            }
                        )
                        error_type = ai_res["error_type"] or error_type
                        raw_analysis = ai_res["error_analysis"] or raw_analysis
                        kps = ai_res["knowledge_points"] or kps
                        knowledge_explanation = ai_res["knowledge_explanation"] or knowledge_explanation
                        key_reminder = ai_res["key_reminder"] or key_reminder
                        difficulty = ai_res["difficulty"] or difficulty
                        enriched = True
                    except Exception:
                        pass

                mistake, created = upsert_structured_mistake(
                    grade_id=grade_id,
                    subject=subject,
                    question_text=question_text,
                    student_answer=student_answer,
                    correct_answer=correct_answer,
                    error_type=error_type,
                    error_analysis=raw_analysis,
                    knowledge_points=kps,
                    knowledge_explanation=knowledge_explanation,
                    key_reminder=key_reminder,
                    difficulty=difficulty,
                    source=str(data.get("source") or "zhwhxx").strip(),
                    sub_category=sub_category,
                    external_key=str(data.get("external_key") or "").strip(),
                    source_url=str(data.get("source_url") or "").strip(),
                    archive_title=str(data.get("archive_title") or "").strip(),
                )
                return self._send_json(
                    {
                        "ok": True,
                        "created": created,
                        "enriched": enriched,
                        "mistake": mistake,
                        "stats": get_stats(grade_id),
                    }
                )

            if re.match(r"^/api/mistakes/[^/]+/enrich$", path):
                mistake_id = path.split("/")[3]
                mistake = get_mistake(mistake_id)
                if not mistake:
                    return self._send_json({"error": "错题不存在"}, 404)
                if not list_analysis_history(mistake_id):
                    record_analysis_snapshot(mistake_id, action="initial", note="精讲前原版记录")
                try:
                    ai_res = enrich_structured_mistake(mistake)
                except LLMNotConfiguredError as exc:
                    return self._send_json({"error": str(exc), "code": "LLM_NOT_CONFIGURED"}, 400)
                updated = update_mistake(
                    mistake_id,
                    error_type=ai_res["error_type"],
                    error_analysis=ai_res["error_analysis"],
                    knowledge_points=ai_res["knowledge_points"],
                    knowledge_explanation=ai_res["knowledge_explanation"],
                    key_reminder=ai_res["key_reminder"],
                    difficulty=ai_res["difficulty"],
                )
                record_analysis_snapshot(mistake_id, action="enrich", note="AI 重新深度精讲")
                return self._send_json({"ok": True, "mistake": updated})

            if re.match(r"^/api/documents/[^/]+/confirm-subject$", path):
                doc_id = path.split("/")[3]
                data = self._read_json_body()
                doc = get_document(doc_id)
                if not doc:
                    return self._send_json({"error": "资料不存在"}, 404)
                grade_id = str(data.get("grade_id", doc["grade_id"]))
                subject = str(data.get("subject", doc["confirmed_subject"])).strip()
                notes = str(data.get("notes", doc.get("notes", "")))
                updated = update_document(
                    doc_id,
                    grade_id=grade_id,
                    confirmed_subject=subject,
                    notes=notes,
                    status="classified",
                )
                return self._send_json({"document": updated})

            if re.match(r"^/api/documents/[^/]+/analyze$", path):
                doc_id = path.split("/")[3]
                data = self._read_json_body()
                doc = get_document(doc_id)
                if not doc:
                    return self._send_json({"error": "资料不存在"}, 404)
                grade_id = str(data.get("grade_id", doc["grade_id"]))
                subject = str(data.get("subject", doc["confirmed_subject"] or doc["detected_subject"])).strip()
                if not subject:
                    subject = get_subject_names_for_grade(grade_id)[0]
                user_note = str(data.get("notes", doc.get("notes", ""))).strip()
                if user_note != doc.get("notes", ""):
                    update_document(doc_id, notes=user_note)

                try:
                    items = analyze_mistakes(
                        text=doc.get("extracted_text", ""),
                        filename=doc["original_filename"],
                        grade_id=grade_id,
                        subject=subject,
                        image_rel_paths=doc.get("render_images") or [],
                        user_note=user_note,
                    )
                except LLMNotConfiguredError as exc:
                    return self._send_json({"error": str(exc), "code": "LLM_NOT_CONFIGURED"}, 400)

                mistakes = replace_mistakes_for_document(
                    document_id=doc_id,
                    grade_id=grade_id,
                    subject=subject,
                    items=items,
                )
                updated_doc = get_document(doc_id)
                return self._send_json(
                    {
                        "document": updated_doc,
                        "mistakes": mistakes,
                        "stats": get_stats(grade_id),
                    }
                )

            if re.match(r"^/api/mistakes/[^/]+/practice$", path):
                mistake_id = path.split("/")[3]
                mistake = get_mistake(mistake_id)
                if not mistake:
                    return self._send_json({"error": "错题不存在"}, 404)
                data = self._read_json_body()
                count = max(1, min(5, int(data.get("count", 3))))
                difficulty = str(data.get("difficulty", "阶梯巩固（基础+变式）"))
                is_async = bool(data.get("async"))
                if not is_llm_ready():
                    return self._send_json(
                        {
                            "error": "尚未配置大模型 API Key（请在右上角【模型设置】中填写）。",
                            "code": "LLM_NOT_CONFIGURED",
                        },
                        400,
                    )

                if is_async:
                    job_id = f"job_{uuid.uuid4().hex[:10]}"
                    model_used = get_active_model_name(prefer_fast=True, has_images=False)
                    with JOBS_LOCK:
                        JOBS[job_id] = {
                            "job_id": job_id,
                            "status": "running",
                            "model": model_used,
                            "mistake_id": mistake_id,
                            "started_at": time.monotonic(),
                            "finished_at": None,
                            "practice": None,
                            "error": "",
                        }

                    def _run_job() -> None:
                        try:
                            gen = generate_targeted_practice(mistake, count=count, target_difficulty=difficulty)
                            pset = create_practice_set(
                                mistake_id=mistake_id,
                                grade_id=mistake["grade_id"],
                                subject=mistake["subject"],
                                target_weakness=gen["target_weakness"],
                                difficulty=difficulty,
                                questions=gen["questions"],
                            )
                            with JOBS_LOCK:
                                JOBS[job_id]["status"] = "done"
                                JOBS[job_id]["practice"] = pset
                                JOBS[job_id]["finished_at"] = time.monotonic()
                        except Exception as exc:
                            with JOBS_LOCK:
                                JOBS[job_id]["status"] = "error"
                                JOBS[job_id]["error"] = str(exc)
                                JOBS[job_id]["finished_at"] = time.monotonic()

                    threading.Thread(target=_run_job, daemon=True).start()
                    return self._send_json({"job_id": job_id, "status": "running", "model": model_used}, 202)

                try:
                    gen = generate_targeted_practice(mistake, count=count, target_difficulty=difficulty)
                except LLMNotConfiguredError as exc:
                    return self._send_json({"error": str(exc), "code": "LLM_NOT_CONFIGURED"}, 400)

                pset = create_practice_set(
                    mistake_id=mistake_id,
                    grade_id=mistake["grade_id"],
                    subject=mistake["subject"],
                    target_weakness=gen["target_weakness"],
                    difficulty=difficulty,
                    questions=gen["questions"],
                )
                return self._send_json({"practice": pset})

            if path == "/api/history/review":
                data = self._read_json_body()
                mistake_ids = data.get("mistake_ids") or []
                user_question = str(data.get("user_question", "")).strip()
                mistakes = get_mistakes_by_ids(mistake_ids)
                if not mistakes:
                    return self._send_json({"error": "请先勾选至少 1 条历史错题记录。"}, 400)
                if not is_llm_ready():
                    return self._send_json(
                        {"error": "尚未配置大模型 API Key（请在右上角【模型设置】中填写）。", "code": "LLM_NOT_CONFIGURED"},
                        400,
                    )

                grade_label = str(data.get("grade_id") or (mistakes[0].get("grade_id") if mistakes else "all"))
                subj_set = {m.get("subject", "") for m in mistakes if m.get("subject")}
                subj_label = next(iter(subj_set)) if len(subj_set) == 1 else "跨学科综合"
                fast_mode = bool(data.get("fast_mode", False))
                deep_thinking = bool(data.get("deep_thinking", False))

                if bool(data.get("async")):
                    job_id = f"job_{uuid.uuid4().hex[:10]}"
                    model_used = get_active_model_name(prefer_fast=bool(fast_mode and not deep_thinking), has_images=False)
                    with JOBS_LOCK:
                        JOBS[job_id] = {
                            "job_id": job_id,
                            "type": "review",
                            "status": "running",
                            "model": model_used,
                            "started_at": time.monotonic(),
                            "finished_at": None,
                            "review": None,
                            "error": "",
                        }

                    def _run_review() -> None:
                        try:
                            rep = review_mistakes_batch(
                                mistakes,
                                user_question=user_question,
                                fast_mode=fast_mode,
                                deep_thinking=deep_thinking,
                            )
                            saved = create_review_report(
                                grade_id=grade_label,
                                subject=subj_label,
                                mistake_ids=[m["id"] for m in mistakes],
                                user_question=user_question or "总结共性失分点与复习建议",
                                report=rep,
                            )
                            with JOBS_LOCK:
                                JOBS[job_id]["status"] = "done"
                                JOBS[job_id]["review"] = saved
                                JOBS[job_id]["finished_at"] = time.monotonic()
                        except Exception as exc:
                            with JOBS_LOCK:
                                JOBS[job_id]["status"] = "error"
                                JOBS[job_id]["error"] = str(exc)
                                JOBS[job_id]["finished_at"] = time.monotonic()

                    threading.Thread(target=_run_review, daemon=True).start()
                    return self._send_json({"job_id": job_id, "status": "running", "model": model_used}, 202)

                rep = review_mistakes_batch(
                    mistakes,
                    user_question=user_question,
                    fast_mode=fast_mode,
                    deep_thinking=deep_thinking,
                )
                saved = create_review_report(
                    grade_id=grade_label,
                    subject=subj_label,
                    mistake_ids=[m["id"] for m in mistakes],
                    user_question=user_question or "总结共性失分点与复习建议",
                    report=rep,
                )
                return self._send_json({"review": saved})

            if re.match(r"^/api/practices/[^/]+/submit$", path):
                practice_id = path.split("/")[3]
                pset = get_practice_set(practice_id)
                if not pset:
                    return self._send_json({"error": "练习卷不存在"}, 404)
                data = self._read_json_body()
                user_answers = data.get("answers") or {}
                graded = grade_practice_answers(pset, user_answers)
                saved = submit_practice_set(
                    practice_id=practice_id,
                    user_answers=user_answers,
                    score=graded["score"],
                    feedback={"results": graded["results"]},
                )
                return self._send_json({"practice": saved, "grading": graded})

            return self._send_json({"error": "接口不存在"}, 404)
        except ValueError as exc:
            return self._send_json({"error": str(exc)}, 400)
        except Exception as exc:
            return self._send_json({"error": f"服务器处理失败: {exc}"}, 500)

    def do_PATCH(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if re.match(r"^/api/mistakes/[^/]+$", path):
            mistake_id = path.split("/")[3]
            data = self._read_json_body()
            updated = update_mistake(mistake_id, **data)
            if not updated:
                return self._send_json({"error": "错题不存在"}, 404)
            return self._send_json({"mistake": updated})
        return self._send_json({"error": "接口不存在"}, 404)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        permanent = qs.get("permanent", ["0"])[0] in ("1", "true", "True")
        if re.match(r"^/api/mistakes/[^/]+$", path):
            mistake_id = path.split("/")[3]
            ok = delete_mistake(mistake_id, permanent=permanent)
            return self._send_json({"ok": ok, "permanent": permanent}, 200 if ok else 404)
        if re.match(r"^/api/documents/[^/]+$", path):
            doc_id = path.split("/")[3]
            ok = delete_document(doc_id, permanent=permanent)
            return self._send_json({"ok": ok, "permanent": permanent}, 200 if ok else 404)
        if re.match(r"^/api/history/reviews/[^/]+$", path):
            review_id = path.split("/")[4]
            ok = delete_review_report(review_id, permanent=permanent)
            return self._send_json({"ok": ok, "permanent": permanent}, 200 if ok else 404)
        return self._send_json({"error": "接口不存在"}, 404)

    def _handle_upload(self) -> None:
        ctype = self.headers.get("Content-Type", "")
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return self._send_json({"error": "请求体为空"}, 400)
        if length > 50 * 1024 * 1024:
            return self._send_json({"error": "单个文件不能超过 50MB"}, 413)

        body = self.rfile.read(length)
        if "multipart/form-data" not in ctype:
            return self._send_json({"error": "请使用 multipart/form-data 上传文件"}, 400)

        fields, files = _parse_multipart(ctype, body)
        if not files:
            return self._send_json({"error": "未找到上传的文件"}, 400)

        grade_id = fields.get("grade_id") or get_setting("current_grade", "grade_7")
        notes = fields.get("notes", "")
        manual_subject = fields.get("subject", "").strip()

        results: list[dict[str, Any]] = []
        ensure_dirs()

        for file_item in files:
            orig_name = file_item["filename"] or "未命名文件"
            ext = Path(orig_name).suffix.lower() or ".bin"
            doc_key = uuid.uuid4().hex[:10]
            stored_name = f"{doc_key}{ext}"
            stored_path = UPLOADS_DIR / stored_name
            stored_path.write_bytes(file_item["content"])

            extracted = extract_content(stored_path, doc_key=doc_key)
            if manual_subject:
                subj_res = {
                    "subject": manual_subject,
                    "confidence": 1.0,
                    "reason": "由用户手动指定科目",
                    "candidates": [manual_subject],
                    "method": "manual",
                }
            else:
                subj_res = classify_subject(
                    text=extracted["text"],
                    filename=orig_name,
                    grade_id=grade_id,
                    image_rel_paths=extracted["render_images"],
                )

            doc_record = create_document(
                original_filename=orig_name,
                file_ext=ext,
                file_size=len(file_item["content"]),
                stored_path=f"uploads/{stored_name}",
                render_images=extracted["render_images"],
                extracted_text=extracted["text"],
                grade_id=grade_id,
                detected_subject=subj_res["subject"],
                subject_confidence=float(subj_res.get("confidence", 0.0)),
                subject_reason=str(subj_res.get("reason", "")),
                confirmed_subject=subj_res["subject"],
                notes=notes,
            )
            results.append(
                {
                    "document": doc_record,
                    "classification": subj_res,
                    "warnings": extracted.get("warnings", []),
                }
            )

        return self._send_json(
            {
                "items": results,
                "stats": get_stats(grade_id),
            }
        )

    def _serve_static(self, file_path: Path) -> None:
        if not file_path.exists() or not file_path.is_file():
            return self._send_json({"error": "静态文件不存在"}, 404)
        ctype, _ = mimetypes.guess_type(str(file_path))
        self._send_bytes(file_path.read_bytes(), f"{ctype or 'application/octet-stream'}; charset=utf-8" if str(file_path).endswith((".html", ".css", ".js")) else (ctype or "application/octet-stream"))

    def _serve_safe_file(self, root: Path, rel_path: str) -> None:
        clean_rel = rel_path.lstrip("/").replace("\\", "/")
        target = (root / clean_rel).resolve()
        root_resolved = root.resolve()
        if root_resolved not in target.parents and target != root_resolved:
            return self._send_json({"error": "非法路径"}, 403)
        if not target.exists() or not target.is_file():
            return self._send_json({"error": "文件不存在"}, 404)
        ctype, _ = mimetypes.guess_type(str(target))
        if str(target).endswith((".html", ".css", ".js")):
            ctype = f"{ctype}; charset=utf-8"
        self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")

    def _export_printable_html(
        self,
        grade_id: str,
        subject: str,
        date_range: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> None:
        grade_cfg = get_grade_config(grade_id)
        mistakes = list_mistakes(
            grade_id=grade_id,
            subject=subject,
            date_range=date_range,
            start_date=start_date,
            end_date=end_date,
        )
        cards_html: list[str] = []
        for idx, m in enumerate(mistakes, start=1):
            kps = "、".join(m.get("knowledge_points") or [])
            cards_html.append(
                f"""
                <section class="card">
                  <div class="meta">第 {idx} 题 · {html.escape(m['subject'])} · {html.escape(m['error_type'])} · 状态：{html.escape(m['mastery_status'])}</div>
                  <h3>题干</h3>
                  <pre class="stem">{html.escape(m['question_text'])}</pre>
                  <div class="grid">
                    <div><strong>我的错解：</strong>{html.escape(m['student_answer'])}</div>
                    <div><strong>标准答案：</strong>{html.escape(m['correct_answer'])}</div>
                  </div>
                  <p><strong>错因诊断：</strong>{html.escape(m['error_analysis'])}</p>
                  <p><strong>对应知识点（{html.escape(kps)}）：</strong>{html.escape(m['knowledge_explanation'])}</p>
                  <p class="tip"><strong>防错口诀：</strong>{html.escape(m['key_reminder'])}</p>
                </section>
                """
            )
        doc_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>{html.escape(grade_cfg['name'])} - {html.escape(subject)} 错题巩固打印单</title>
<style>
  body {{ font-family: "Microsoft YaHei", "PingFang SC", sans-serif; color: #1e293b; max-width: 900px; margin: 24px auto; padding: 0 20px; line-height: 1.6; }}
  h1 {{ font-size: 22px; border-bottom: 2px solid #2563eb; padding-bottom: 8px; }}
  .toolbar {{ margin-bottom: 16px; }}
  .card {{ border: 1px solid #cbd5e1; border-radius: 10px; padding: 16px; margin-bottom: 16px; page-break-inside: avoid; }}
  .meta {{ font-size: 12px; color: #475569; margin-bottom: 8px; }}
  .stem {{ white-space: pre-wrap; font-family: inherit; background: #f8fafc; padding: 10px; border-radius: 6px; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 8px 0; }}
  .tip {{ background: #fffbeb; padding: 8px 12px; border-left: 3px solid #d97706; }}
  @media print {{ .toolbar {{ display: none; }} }}
</style>
</head>
<body>
  <div class="toolbar"><button onclick="window.print()">打印 / 另存为 PDF</button></div>
  <h1>{html.escape('上海“3+3”新高考高中' if grade_cfg.get('stage') == '高中' else '上海五四制初中')} {html.escape(grade_cfg['name'])} · {html.escape(subject)} 错题巩固单（共 {len(mistakes)} 题）</h1>
  {''.join(cards_html) if cards_html else '<p>当前筛选条件下暂无错题。</p>'}
</body>
</html>"""
        self._send_bytes(
            doc_html.encode("utf-8"),
            "text/html; charset=utf-8",
            filename=f"{grade_cfg['short_name']}_{subject}_错题巩固单.html",
        )


def _find_available_port(preferred: int = 8765) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return preferred


def main() -> None:
    parser = argparse.ArgumentParser(description="上海初高中错题分析系统")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址")
    parser.add_argument("--port", type=int, default=0, help="监听端口，0 为自动选择 8765 起可用端口")
    parser.add_argument("--no-browser", action="store_true", help="启动时不自动打开浏览器")
    args = parser.parse_args()

    init_db()

    def _trash_gc_loop() -> None:
        while True:
            time.sleep(1800)
            try:
                purge_expired_trash(TRASH_RETENTION_DAYS)
            except Exception:
                pass

    threading.Thread(target=_trash_gc_loop, daemon=True).start()
    port = args.port or _find_available_port(8765)
    server = ThreadingHTTPServer((args.host, port), CuotiHandler)
    url = f"http://{args.host}:{port}/"
    print(f"==========================================")
    print(f" 上海初高中错题分析系统 已启动")
    print(f" 访问地址: {url}")
    print(f" 按 Ctrl+C 退出服务")
    print(f"==========================================")

    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务...")
        server.shutdown()


if __name__ == "__main__":
    main()
