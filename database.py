# -*- coding: utf-8 -*-
"""本地 SQLite 错题知识库持久化模块。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
RENDERS_DIR = DATA_DIR / "renders"
DB_PATH = DATA_DIR / "cuoti_kb.db"

LLM_PRESETS: dict[str, dict[str, Any]] = {
    "bailian_token_plan": {
        "label": "阿里云百炼 Token Plan（订阅套餐 sk-sp-）",
        "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        "text_model": "qwen3.8-max",
        "vision_model": "qwen4-max",
        "suggested_models": ["qwen3.8-max", "qwen4-max", "qwen3.7-plus", "qwen3.8-flash", "deepseek-v4-pro", "glm-5.4", "auto"],
        "hint": "请填写百炼 Token Plan 专属 Key（sk-sp- 开头）。注意：每个模型框内只填 1 个模型名（不要用 / 拼接多个）。",
    },
    "bailian_coding_plan": {
        "label": "阿里云百炼 Coding Plan（编程套餐 sk-sp-）",
        "base_url": "https://coding.dashscope.aliyuncs.com/v1",
        "text_model": "qwen3.7-plus",
        "vision_model": "qwen3.7-plus",
        "suggested_models": ["qwen3.7-plus", "qwen3.6-plus", "qwen3.5-plus", "kimi-k2.5", "glm-5", "MiniMax-M2.5"],
        "hint": "请填写百炼 Coding Plan 专属 Key（sk-sp- 开头），不可与通用按量付费 Key 混用；qwen3.7-plus / qwen3.6-plus 原生支持看图。",
    },
    "qwen": {
        "label": "通义千问 Qwen（阿里云百炼·按量付费）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "text_model": "qwen-plus",
        "vision_model": "qwen-vl-max",
        "suggested_models": ["qwen-plus", "qwen-max", "qwen-turbo", "qwen-vl-max", "qwen-vl-plus"],
        "hint": "适用于百炼通用按量付费 API Key（sk- 开头，非 sk-sp-）；支持 qwen-vl-max 多模态看图。",
    },
    "deepseek": {
        "label": "DeepSeek（深度求索）",
        "base_url": "https://api.deepseek.com/v1",
        "text_model": "deepseek-chat",
        "vision_model": "",
        "suggested_models": ["deepseek-chat", "deepseek-reasoner"],
        "hint": "文本推理性价比极高；图片会先经本地 RapidOCR 识别后交由 DeepSeek 深度分析。",
    },
    "zhipu": {
        "label": "智谱 GLM（BigModel）",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "text_model": "glm-4-plus",
        "vision_model": "glm-4v-plus",
        "suggested_models": ["glm-4-plus", "glm-4-flash", "glm-4v-plus"],
        "hint": "支持文本与 glm-4v-plus 多模态看图解题。",
    },
    "kimi": {
        "label": "Kimi（月之暗面 Moonshot）",
        "base_url": "https://api.moonshot.cn/v1",
        "text_model": "moonshot-v1-8k",
        "vision_model": "moonshot-v1-8k-vision-preview",
        "suggested_models": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-8k-vision-preview"],
        "hint": "长文本与试卷整页识别能力强。",
    },
    "ollama": {
        "label": "本地 Ollama（离线免费）",
        "base_url": "http://localhost:11434/v1",
        "text_model": "qwen2.5:7b",
        "vision_model": "qwen2.5vl:7b",
        "suggested_models": ["qwen2.5:7b", "qwen2.5:14b", "qwen2.5vl:7b"],
        "hint": "无需联网与 API Key，需本机已启动 Ollama 并拉取对应模型。",
    },
    "custom": {
        "label": "自定义 OpenAI 兼容接口",
        "base_url": "",
        "text_model": "",
        "vision_model": "",
        "suggested_models": [],
        "hint": "填写任意兼容 /chat/completions 的服务地址与模型名。",
    },
}


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)


def get_conn() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                original_filename TEXT NOT NULL,
                file_ext TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                stored_path TEXT NOT NULL,
                render_images_json TEXT NOT NULL DEFAULT '[]',
                extracted_text TEXT NOT NULL DEFAULT '',
                grade_id TEXT NOT NULL,
                detected_subject TEXT NOT NULL DEFAULT '',
                subject_confidence REAL NOT NULL DEFAULT 0.0,
                subject_reason TEXT NOT NULL DEFAULT '',
                confirmed_subject TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'uploaded',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS mistakes (
                id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                grade_id TEXT NOT NULL,
                subject TEXT NOT NULL,
                question_index INTEGER NOT NULL DEFAULT 1,
                question_text TEXT NOT NULL,
                student_answer TEXT NOT NULL DEFAULT '',
                correct_answer TEXT NOT NULL DEFAULT '',
                error_type TEXT NOT NULL DEFAULT '',
                error_analysis TEXT NOT NULL DEFAULT '',
                knowledge_points_json TEXT NOT NULL DEFAULT '[]',
                knowledge_explanation TEXT NOT NULL DEFAULT '',
                key_reminder TEXT NOT NULL DEFAULT '',
                difficulty TEXT NOT NULL DEFAULT '中等',
                mastery_status TEXT NOT NULL DEFAULT '待巩固',
                practice_count INTEGER NOT NULL DEFAULT 0,
                correct_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS practice_sets (
                id TEXT PRIMARY KEY,
                mistake_id TEXT NOT NULL,
                grade_id TEXT NOT NULL,
                subject TEXT NOT NULL,
                target_weakness TEXT NOT NULL DEFAULT '',
                difficulty TEXT NOT NULL DEFAULT '基础巩固',
                questions_json TEXT NOT NULL DEFAULT '[]',
                user_answers_json TEXT NOT NULL DEFAULT '{}',
                score INTEGER,
                total_count INTEGER NOT NULL DEFAULT 0,
                feedback_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                submitted_at TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (mistake_id) REFERENCES mistakes(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_docs_grade_subj ON documents(grade_id, confirmed_subject);
            CREATE INDEX IF NOT EXISTS idx_mistakes_grade_subj ON mistakes(grade_id, subject);
            CREATE INDEX IF NOT EXISTS idx_practice_mistake ON practice_sets(mistake_id);
            """
        )
        defaults = {
            "current_grade": "grade_7",
            "llm_config": json.dumps(
                {
                    "provider": "qwen",
                    "base_url": LLM_PRESETS["qwen"]["base_url"],
                    "api_key": "",
                    "text_model": LLM_PRESETS["qwen"]["text_model"],
                    "vision_model": LLM_PRESETS["qwen"]["vision_model"],
                    "use_vision": True,
                },
                ensure_ascii=False,
            ),
            "custom_subjects": json.dumps({}, ensure_ascii=False),
        }
        ts = now_str()
        for k, v in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (k, v, ts),
            )
        conn.commit()
    finally:
        conn.close()


def get_setting(key: str, default: Any = None) -> Any:
    conn = get_conn()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        val = row["value"]
        if key in {"llm_config", "custom_subjects"}:
            try:
                return json.loads(val)
            except json.JSONDecodeError:
                return default
        return val
    finally:
        conn.close()


def set_setting(key: str, value: Any) -> None:
    conn = get_conn()
    try:
        raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, raw, now_str()),
        )
        conn.commit()
    finally:
        conn.close()


def create_document(
    original_filename: str,
    file_ext: str,
    file_size: int,
    stored_path: str,
    render_images: list[str],
    extracted_text: str,
    grade_id: str,
    detected_subject: str = "",
    subject_confidence: float = 0.0,
    subject_reason: str = "",
    confirmed_subject: str = "",
    notes: str = "",
) -> dict[str, Any]:
    doc_id = new_id("doc")
    ts = now_str()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO documents (
                id, original_filename, file_ext, file_size, stored_path,
                render_images_json, extracted_text, grade_id,
                detected_subject, subject_confidence, subject_reason,
                confirmed_subject, status, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                doc_id,
                original_filename,
                file_ext,
                file_size,
                stored_path,
                json.dumps(render_images, ensure_ascii=False),
                extracted_text,
                grade_id,
                detected_subject,
                subject_confidence,
                subject_reason,
                confirmed_subject or detected_subject,
                "classified" if detected_subject else "uploaded",
                notes,
                ts,
                ts,
            ),
        )
        conn.commit()
        return get_document(doc_id) or {}
    finally:
        conn.close()


def _row_to_doc(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["render_images"] = json.loads(d.pop("render_images_json", "[]") or "[]")
    return d


def get_document(doc_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return _row_to_doc(row) if row else None
    finally:
        conn.close()


def update_document(doc_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {
        "grade_id",
        "detected_subject",
        "subject_confidence",
        "subject_reason",
        "confirmed_subject",
        "status",
        "notes",
        "extracted_text",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_document(doc_id)
    updates["updated_at"] = now_str()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [doc_id]
    conn = get_conn()
    try:
        conn.execute(f"UPDATE documents SET {set_clause} WHERE id = ?", values)
        conn.commit()
        return get_document(doc_id)
    finally:
        conn.close()


def list_documents(grade_id: str | None = None, subject: str | None = None) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if grade_id and grade_id != "all":
            clauses.append("grade_id = ?")
            params.append(grade_id)
        if subject and subject != "全部":
            clauses.append("confirmed_subject = ?")
            params.append(subject)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM documents {where} ORDER BY created_at DESC",
            params,
        ).fetchall()
        return [_row_to_doc(r) for r in rows]
    finally:
        conn.close()


def replace_mistakes_for_document(
    document_id: str,
    grade_id: str,
    subject: str,
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    conn = get_conn()
    ts = now_str()
    created_ids: list[str] = []
    try:
        conn.execute("DELETE FROM mistakes WHERE document_id = ?", (document_id,))
        for idx, item in enumerate(items, start=1):
            mid = new_id("mst")
            created_ids.append(mid)
            kps = item.get("knowledge_points") or []
            if isinstance(kps, str):
                kps = [kps]
            conn.execute(
                """
                INSERT INTO mistakes (
                    id, document_id, grade_id, subject, question_index,
                    question_text, student_answer, correct_answer,
                    error_type, error_analysis, knowledge_points_json,
                    knowledge_explanation, key_reminder, difficulty,
                    mastery_status, practice_count, correct_count,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                """,
                (
                    mid,
                    document_id,
                    grade_id,
                    subject,
                    idx,
                    str(item.get("question_text", "")).strip(),
                    str(item.get("student_answer", "")).strip(),
                    str(item.get("correct_answer", "")).strip(),
                    str(item.get("error_type", "概念与思路偏差")).strip(),
                    str(item.get("error_analysis", "")).strip(),
                    json.dumps(kps, ensure_ascii=False),
                    str(item.get("knowledge_explanation", "")).strip(),
                    str(item.get("key_reminder", "")).strip(),
                    str(item.get("difficulty", "中等")).strip(),
                    "待巩固",
                    ts,
                    ts,
                ),
            )
        conn.execute(
            "UPDATE documents SET status = 'analyzed', grade_id = ?, confirmed_subject = ?, updated_at = ? WHERE id = ?",
            (grade_id, subject, ts, document_id),
        )
        conn.commit()
    finally:
        conn.close()
    return [m for m in (get_mistake(mid) for mid in created_ids) if m]


def _row_to_mistake(row: sqlite3.Row) -> dict[str, Any]:
    m = dict(row)
    m["knowledge_points"] = json.loads(m.pop("knowledge_points_json", "[]") or "[]")
    return m


def get_mistake(mistake_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT m.*, d.original_filename, d.file_ext, d.stored_path, d.render_images_json
            FROM mistakes m
            LEFT JOIN documents d ON m.document_id = d.id
            WHERE m.id = ?
            """,
            (mistake_id,),
        ).fetchone()
        if not row:
            return None
        m = _row_to_mistake(row)
        m["render_images"] = json.loads(m.pop("render_images_json", "[]") or "[]")
        return m
    finally:
        conn.close()


def list_mistakes(
    grade_id: str | None = None,
    subject: str | None = None,
    mastery_status: str | None = None,
    keyword: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if grade_id and grade_id != "all":
            clauses.append("m.grade_id = ?")
            params.append(grade_id)
        if subject and subject != "全部":
            clauses.append("m.subject = ?")
            params.append(subject)
        if mastery_status and mastery_status != "全部":
            clauses.append("m.mastery_status = ?")
            params.append(mastery_status)
        if keyword:
            like = f"%{keyword.strip()}%"
            clauses.append(
                "(m.question_text LIKE ? OR m.error_analysis LIKE ? OR m.knowledge_explanation LIKE ? OR m.knowledge_points_json LIKE ? OR d.original_filename LIKE ?)"
            )
            params.extend([like, like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT m.*, d.original_filename, d.file_ext, d.stored_path, d.render_images_json
            FROM mistakes m
            LEFT JOIN documents d ON m.document_id = d.id
            {where}
            ORDER BY m.created_at DESC, m.question_index ASC
            """,
            params,
        ).fetchall()
        res: list[dict[str, Any]] = []
        for row in rows:
            m = _row_to_mistake(row)
            m["render_images"] = json.loads(m.pop("render_images_json", "[]") or "[]")
            res.append(m)
        return res
    finally:
        conn.close()


def update_mistake(mistake_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {"grade_id", "subject", "mastery_status", "error_analysis", "knowledge_explanation", "key_reminder"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_mistake(mistake_id)
    updates["updated_at"] = now_str()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [mistake_id]
    conn = get_conn()
    try:
        conn.execute(f"UPDATE mistakes SET {set_clause} WHERE id = ?", values)
        conn.commit()
        return get_mistake(mistake_id)
    finally:
        conn.close()


def delete_mistake(mistake_id: str) -> bool:
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM mistakes WHERE id = ?", (mistake_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def delete_document(doc_id: str) -> bool:
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def create_practice_set(
    mistake_id: str,
    grade_id: str,
    subject: str,
    target_weakness: str,
    difficulty: str,
    questions: list[dict[str, Any]],
) -> dict[str, Any]:
    pid = new_id("prc")
    ts = now_str()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO practice_sets (
                id, mistake_id, grade_id, subject, target_weakness,
                difficulty, questions_json, user_answers_json, score,
                total_count, feedback_json, created_at, submitted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '{}', NULL, ?, '{}', ?, '')
            """,
            (
                pid,
                mistake_id,
                grade_id,
                subject,
                target_weakness,
                difficulty,
                json.dumps(questions, ensure_ascii=False),
                len(questions),
                ts,
            ),
        )
        conn.execute(
            "UPDATE mistakes SET practice_count = practice_count + 1, mastery_status = CASE WHEN mastery_status = '待巩固' THEN '练习中' ELSE mastery_status END, updated_at = ? WHERE id = ?",
            (ts, mistake_id),
        )
        conn.commit()
        return get_practice_set(pid) or {}
    finally:
        conn.close()


def _row_to_practice(row: sqlite3.Row) -> dict[str, Any]:
    p = dict(row)
    p["questions"] = json.loads(p.pop("questions_json", "[]") or "[]")
    p["user_answers"] = json.loads(p.pop("user_answers_json", "{}") or "{}")
    p["feedback"] = json.loads(p.pop("feedback_json", "{}") or "{}")
    return p


def get_practice_set(practice_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM practice_sets WHERE id = ?", (practice_id,)).fetchone()
        return _row_to_practice(row) if row else None
    finally:
        conn.close()


def list_practice_sets(mistake_id: str | None = None, grade_id: str | None = None) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if mistake_id:
            clauses.append("mistake_id = ?")
            params.append(mistake_id)
        if grade_id and grade_id != "all":
            clauses.append("grade_id = ?")
            params.append(grade_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM practice_sets {where} ORDER BY created_at DESC",
            params,
        ).fetchall()
        return [_row_to_practice(r) for r in rows]
    finally:
        conn.close()


def submit_practice_set(
    practice_id: str,
    user_answers: dict[str, Any],
    score: int,
    feedback: dict[str, Any],
) -> dict[str, Any] | None:
    conn = get_conn()
    ts = now_str()
    try:
        row = conn.execute("SELECT mistake_id, total_count FROM practice_sets WHERE id = ?", (practice_id,)).fetchone()
        if not row:
            return None
        conn.execute(
            """
            UPDATE practice_sets
            SET user_answers_json = ?, score = ?, feedback_json = ?, submitted_at = ?
            WHERE id = ?
            """,
            (
                json.dumps(user_answers, ensure_ascii=False),
                score,
                json.dumps(feedback, ensure_ascii=False),
                ts,
                practice_id,
            ),
        )
        total = max(1, int(row["total_count"] or 1))
        if score >= total:
            conn.execute(
                "UPDATE mistakes SET correct_count = correct_count + 1, mastery_status = '已掌握', updated_at = ? WHERE id = ?",
                (ts, row["mistake_id"]),
            )
        else:
            conn.execute(
                "UPDATE mistakes SET mastery_status = '练习中', updated_at = ? WHERE id = ?",
                (ts, row["mistake_id"]),
            )
        conn.commit()
        return get_practice_set(practice_id)
    finally:
        conn.close()


def get_stats(grade_id: str | None = None) -> dict[str, Any]:
    conn = get_conn()
    try:
        clause = "WHERE grade_id = ?" if (grade_id and grade_id != "all") else ""
        params = [grade_id] if (grade_id and grade_id != "all") else []

        doc_count = conn.execute(f"SELECT COUNT(*) FROM documents {clause}", params).fetchone()[0]
        mst_rows = conn.execute(
            f"SELECT subject, mastery_status, knowledge_points_json, error_type FROM mistakes {clause}",
            params,
        ).fetchall()
        prc_count = conn.execute(f"SELECT COUNT(*) FROM practice_sets {clause}", params).fetchone()[0]

        by_subject: dict[str, dict[str, int]] = {}
        by_status = {"待巩固": 0, "练习中": 0, "已掌握": 0}
        knowledge_counts: dict[str, int] = {}
        error_type_counts: dict[str, int] = {}

        for r in mst_rows:
            subj = r["subject"] or "未分类"
            st = r["mastery_status"] or "待巩固"
            by_status[st] = by_status.get(st, 0) + 1
            bucket = by_subject.setdefault(subj, {"total": 0, "待巩固": 0, "练习中": 0, "已掌握": 0})
            bucket["total"] += 1
            bucket[st] = bucket.get(st, 0) + 1

            for kp in json.loads(r["knowledge_points_json"] or "[]"):
                knowledge_counts[kp] = knowledge_counts.get(kp, 0) + 1
            et = r["error_type"] or "其他"
            error_type_counts[et] = error_type_counts.get(et, 0) + 1

        top_kps = sorted(knowledge_counts.items(), key=lambda x: x[1], reverse=True)[:10]
        top_errors = sorted(error_type_counts.items(), key=lambda x: x[1], reverse=True)[:8]

        return {
            "document_count": doc_count,
            "mistake_count": len(mst_rows),
            "practice_count": prc_count,
            "by_status": by_status,
            "by_subject": by_subject,
            "top_knowledge_points": [{"name": k, "count": v} for k, v in top_kps],
            "top_error_types": [{"name": k, "count": v} for k, v in top_errors],
        }
    finally:
        conn.close()
