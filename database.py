# -*- coding: utf-8 -*-
"""本地 SQLite 错题知识库持久化模块。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
RENDERS_DIR = DATA_DIR / "renders"
DB_PATH = DATA_DIR / "cuoti_kb.db"
TRASH_RETENTION_DAYS = 5

LLM_PRESETS: dict[str, dict[str, Any]] = {
    "bailian_token_plan": {
        "label": "阿里云百炼 Token Plan（订阅套餐 sk-sp-）",
        "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        "text_model": "qwen3.8-max",
        "fast_model": "qwen3.8-flash",
        "vision_model": "qwen4-max",
        "suggested_models": ["qwen3.8-max", "qwen3.8-flash", "qwen4-max", "qwen3.7-plus", "qwen3.6-flash", "deepseek-v4-pro", "glm-5.4", "auto"],
        "hint": "请填写百炼 Token Plan 专属 Key（sk-sp- 开头）。快速出题推荐填 qwen3.8-flash（几秒出卷），深度精讲用 qwen3.8-max / qwen4-max。",
    },
    "bailian_coding_plan": {
        "label": "阿里云百炼 Coding Plan（编程套餐 sk-sp-）",
        "base_url": "https://coding.dashscope.aliyuncs.com/v1",
        "text_model": "qwen3.7-plus",
        "fast_model": "qwen3.6-plus",
        "vision_model": "qwen3.7-plus",
        "suggested_models": ["qwen3.7-plus", "qwen3.6-plus", "qwen3.5-plus", "kimi-k2.5", "glm-5", "MiniMax-M2.5"],
        "hint": "请填写百炼 Coding Plan 专属 Key（sk-sp- 开头），不可与通用按量付费 Key 混用；qwen3.7-plus / qwen3.6-plus 原生支持看图。",
    },
    "qwen": {
        "label": "通义千问 Qwen（阿里云百炼·按量付费）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "text_model": "qwen-plus",
        "fast_model": "qwen-turbo",
        "vision_model": "qwen-vl-max",
        "suggested_models": ["qwen-plus", "qwen-turbo", "qwen-max", "qwen-vl-max", "qwen-vl-plus"],
        "hint": "适用于百炼通用按量付费 API Key（sk- 开头，非 sk-sp-）；支持 qwen-vl-max 多模态看图。",
    },
    "deepseek": {
        "label": "DeepSeek（深度求索）",
        "base_url": "https://api.deepseek.com/v1",
        "text_model": "deepseek-chat",
        "fast_model": "deepseek-chat",
        "vision_model": "",
        "suggested_models": ["deepseek-chat", "deepseek-reasoner"],
        "hint": "文本推理性价比极高；图片会先经本地 RapidOCR 识别后交由 DeepSeek 深度分析。",
    },
    "zhipu": {
        "label": "智谱 GLM（BigModel）",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "text_model": "glm-4-plus",
        "fast_model": "glm-4-flash",
        "vision_model": "glm-4v-plus",
        "suggested_models": ["glm-4-plus", "glm-4-flash", "glm-4v-plus"],
        "hint": "支持文本与 glm-4v-plus 多模态看图解题；快速出题可用 glm-4-flash。",
    },
    "kimi": {
        "label": "Kimi（月之暗面 Moonshot）",
        "base_url": "https://api.moonshot.cn/v1",
        "text_model": "moonshot-v1-8k",
        "fast_model": "moonshot-v1-8k",
        "vision_model": "moonshot-v1-8k-vision-preview",
        "suggested_models": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-8k-vision-preview"],
        "hint": "长文本与试卷整页识别能力强。",
    },
    "ollama": {
        "label": "本地 Ollama（离线免费）",
        "base_url": "http://localhost:11434/v1",
        "text_model": "qwen2.5:7b",
        "fast_model": "qwen2.5:7b",
        "vision_model": "qwen2.5vl:7b",
        "suggested_models": ["qwen2.5:7b", "qwen2.5:14b", "qwen2.5vl:7b"],
        "hint": "无需联网与 API Key，需本机已启动 Ollama 并拉取对应模型。",
    },
    "custom": {
        "label": "自定义 OpenAI 兼容接口",
        "base_url": "",
        "text_model": "",
        "fast_model": "",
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
                source TEXT NOT NULL DEFAULT 'upload',
                sub_category TEXT NOT NULL DEFAULT '',
                external_key TEXT NOT NULL DEFAULT '',
                source_url TEXT NOT NULL DEFAULT '',
                repeat_count INTEGER NOT NULL DEFAULT 1,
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

            CREATE TABLE IF NOT EXISTS analysis_history (
                id TEXT PRIMARY KEY,
                mistake_id TEXT NOT NULL,
                action TEXT NOT NULL DEFAULT 'initial',
                note TEXT NOT NULL DEFAULT '',
                error_type TEXT NOT NULL DEFAULT '',
                error_analysis TEXT NOT NULL DEFAULT '',
                knowledge_points_json TEXT NOT NULL DEFAULT '[]',
                knowledge_explanation TEXT NOT NULL DEFAULT '',
                key_reminder TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (mistake_id) REFERENCES mistakes(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS review_reports (
                id TEXT PRIMARY KEY,
                grade_id TEXT NOT NULL DEFAULT 'all',
                subject TEXT NOT NULL DEFAULT '全部',
                mistake_ids_json TEXT NOT NULL DEFAULT '[]',
                user_question TEXT NOT NULL DEFAULT '',
                report_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_docs_grade_subj ON documents(grade_id, confirmed_subject);
            CREATE INDEX IF NOT EXISTS idx_mistakes_grade_subj ON mistakes(grade_id, subject);
            CREATE INDEX IF NOT EXISTS idx_practice_mistake ON practice_sets(mistake_id);
            CREATE INDEX IF NOT EXISTS idx_history_mistake ON analysis_history(mistake_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_reviews_created ON review_reports(created_at DESC);
            """
        )
        # 兼容旧库平滑迁移字段
        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(mistakes)").fetchall()
        }
        migrations = [
            ("source", "TEXT NOT NULL DEFAULT 'upload'"),
            ("sub_category", "TEXT NOT NULL DEFAULT ''"),
            ("external_key", "TEXT NOT NULL DEFAULT ''"),
            ("source_url", "TEXT NOT NULL DEFAULT ''"),
            ("repeat_count", "INTEGER NOT NULL DEFAULT 1"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE mistakes ADD COLUMN {col_name} {col_def}")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_mistakes_external_key ON mistakes(external_key)"
        )
        # 回收站软删除字段迁移（documents / mistakes / review_reports）
        for tbl in ("documents", "mistakes", "review_reports"):
            cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if "deleted_at" not in cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_docs_deleted ON documents(deleted_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_mistakes_deleted ON mistakes(deleted_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_reviews_deleted ON review_reports(deleted_at)")
        # 为升级前已入库的旧错题补充初始历史快照（幂等）
        legacy_rows = conn.execute(
            """
            SELECT m.* FROM mistakes m
            WHERE NOT EXISTS (SELECT 1 FROM analysis_history h WHERE h.mistake_id = m.id)
            """
        ).fetchall()
        for mr in legacy_rows:
            conn.execute(
                """
                INSERT INTO analysis_history (
                    id, mistake_id, action, note, error_type, error_analysis,
                    knowledge_points_json, knowledge_explanation, key_reminder, created_at
                ) VALUES (?, ?, 'initial', '历史存档初始记录', ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("hst"),
                    mr["id"],
                    mr["error_type"],
                    mr["error_analysis"],
                    mr["knowledge_points_json"],
                    mr["knowledge_explanation"],
                    mr["key_reminder"],
                    mr["created_at"],
                ),
            )
        defaults = {
            "current_grade": "grade_7",
            "llm_config": json.dumps(
                {
                    "provider": "qwen",
                    "base_url": LLM_PRESETS["qwen"]["base_url"],
                    "api_key": "",
                    "text_model": LLM_PRESETS["qwen"]["text_model"],
                    "fast_model": LLM_PRESETS["qwen"]["fast_model"],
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
    purge_expired_trash(TRASH_RETENTION_DAYS)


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


def get_document(doc_id: str, include_deleted: bool = False) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        clause = "" if include_deleted else "AND COALESCE(deleted_at, '') = ''"
        row = conn.execute(f"SELECT * FROM documents WHERE id = ? {clause}", (doc_id,)).fetchone()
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


def _date_cutoff_clause(
    col: str,
    date_range: str | None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if start_date and start_date.strip():
        clauses.append(f"date({col}) >= date(?)")
        params.append(start_date.strip())
    if end_date and end_date.strip():
        clauses.append(f"date({col}) <= date(?)")
        params.append(end_date.strip())
    if clauses:
        return " AND ".join(clauses), params
    if not date_range or date_range == "all":
        return "", []
    if date_range == "today":
        return f"date({col}) = date('now', 'localtime')", []
    if date_range == "7d":
        return f"datetime({col}) >= datetime('now', 'localtime', '-7 days')", []
    if date_range == "30d":
        return f"datetime({col}) >= datetime('now', 'localtime', '-30 days')", []
    return "", []


def list_documents(
    grade_id: str | None = None,
    subject: str | None = None,
    date_range: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        clauses: list[str] = ["COALESCE(deleted_at, '') = ''"]
        params: list[Any] = []
        if grade_id and grade_id != "all":
            clauses.append("grade_id = ?")
            params.append(grade_id)
        if subject and subject != "全部":
            clauses.append("confirmed_subject = ?")
            params.append(subject)
        d_clause, d_params = _date_cutoff_clause("created_at", date_range, start_date, end_date)
        if d_clause:
            clauses.append(d_clause)
            params.extend(d_params)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM documents {where} ORDER BY updated_at DESC, created_at DESC",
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
                """
                INSERT INTO analysis_history (
                    id, mistake_id, action, note, error_type, error_analysis,
                    knowledge_points_json, knowledge_explanation, key_reminder, created_at
                ) VALUES (?, ?, 'initial', '首次 AI 错题分析入库', ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("hst"),
                    mid,
                    str(item.get("error_type", "概念与思路偏差")).strip(),
                    str(item.get("error_analysis", "")).strip(),
                    json.dumps(kps, ensure_ascii=False),
                    str(item.get("knowledge_explanation", "")).strip(),
                    str(item.get("key_reminder", "")).strip(),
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


def get_mistake(mistake_id: str, include_deleted: bool = False) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        clause = "" if include_deleted else "AND COALESCE(m.deleted_at, '') = '' AND COALESCE(d.deleted_at, '') = ''"
        row = conn.execute(
            f"""
            SELECT m.*, d.original_filename, d.file_ext, d.stored_path, d.render_images_json
            FROM mistakes m
            LEFT JOIN documents d ON m.document_id = d.id
            WHERE m.id = ? {clause}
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
    sub_category: str | None = None,
    source: str | None = None,
    date_range: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    document_id: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        clauses: list[str] = ["COALESCE(m.deleted_at, '') = ''", "COALESCE(d.deleted_at, '') = ''"]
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
        if sub_category and sub_category != "全部":
            clauses.append("m.sub_category = ?")
            params.append(sub_category)
        if source and source != "全部":
            clauses.append("m.source = ?")
            params.append(source)
        if document_id:
            clauses.append("m.document_id = ?")
            params.append(document_id)
        d_clause, d_params = _date_cutoff_clause("m.created_at", date_range, start_date, end_date)
        if d_clause:
            clauses.append(d_clause)
            params.extend(d_params)
        if keyword:
            like = f"%{keyword.strip()}%"
            clauses.append(
                "(m.question_text LIKE ? OR m.error_analysis LIKE ? OR m.knowledge_explanation LIKE ? OR m.knowledge_points_json LIKE ? OR m.sub_category LIKE ? OR d.original_filename LIKE ?)"
            )
            params.extend([like, like, like, like, like, like])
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
    allowed = {
        "grade_id",
        "subject",
        "sub_category",
        "mastery_status",
        "error_type",
        "error_analysis",
        "knowledge_explanation",
        "key_reminder",
        "difficulty",
        "knowledge_points_json",
    }
    updates: dict[str, Any] = {}
    for k, v in fields.items():
        if k == "knowledge_points":
            kps = [v] if isinstance(v, str) else (v or [])
            updates["knowledge_points_json"] = json.dumps(kps, ensure_ascii=False)
        elif k in allowed:
            updates[k] = v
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


def get_or_create_source_document(
    source_tag: str,
    original_filename: str,
    grade_id: str,
    subject: str,
    notes: str = "",
) -> dict[str, Any]:
    """为外部伴随采集（如智慧文化学习系统）按来源/年级/科目归档到同一虚拟资料记录。"""
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT * FROM documents
            WHERE stored_path = ? AND grade_id = ? AND confirmed_subject = ?
              AND COALESCE(deleted_at, '') = ''
            ORDER BY created_at ASC LIMIT 1
            """,
            (source_tag, grade_id, subject),
        ).fetchone()
        if row:
            return _row_to_doc(row)
    finally:
        conn.close()

    doc = create_document(
        original_filename=original_filename,
        file_ext=".ext",
        file_size=0,
        stored_path=source_tag,
        render_images=[],
        extracted_text=notes or original_filename,
        grade_id=grade_id,
        detected_subject=subject,
        subject_confidence=1.0,
        subject_reason=f"来自外部学习系统结构化采集（{source_tag}）",
        confirmed_subject=subject,
        notes=notes,
    )
    return update_document(doc["id"], status="analyzed") or doc


def upsert_structured_mistake(
    *,
    grade_id: str,
    subject: str,
    question_text: str,
    student_answer: str = "",
    correct_answer: str = "",
    error_type: str = "概念混淆",
    error_analysis: str = "",
    knowledge_points: list[str] | None = None,
    knowledge_explanation: str = "",
    key_reminder: str = "",
    difficulty: str = "中等",
    source: str = "zhwhxx",
    sub_category: str = "",
    external_key: str = "",
    source_url: str = "",
    archive_title: str = "",
) -> tuple[dict[str, Any], bool]:
    """结构化写入单条错题（支持按 external_key 去重并累加错题次数）。"""
    clean_q = question_text.strip()
    if not clean_q:
        raise ValueError("question_text 不能为空")

    kps = knowledge_points or ([sub_category] if sub_category else [subject])
    ts = now_str()

    conn = get_conn()
    try:
        existing = None
        if external_key:
            existing = conn.execute(
                "SELECT * FROM mistakes WHERE external_key = ? AND COALESCE(deleted_at, '') = '' LIMIT 1",
                (external_key,),
            ).fetchone()
        if not existing:
            existing = conn.execute(
                "SELECT * FROM mistakes WHERE source = ? AND grade_id = ? AND question_text = ? AND COALESCE(deleted_at, '') = '' LIMIT 1",
                (source, grade_id, clean_q),
            ).fetchone()

        if existing:
            mid = existing["id"]
            new_repeat = int(existing["repeat_count"] or 1) + 1
            new_status = "待巩固" if existing["mastery_status"] == "已掌握" else existing["mastery_status"]
            next_student = student_answer.strip() or existing["student_answer"]
            next_analysis = existing["error_analysis"] or error_analysis.strip()
            next_expl = existing["knowledge_explanation"] or knowledge_explanation.strip()
            conn.execute(
                """
                UPDATE mistakes
                SET student_answer = ?, error_analysis = ?, knowledge_explanation = ?,
                    sub_category = COALESCE(NULLIF(?, ''), sub_category),
                    source_url = COALESCE(NULLIF(?, ''), source_url),
                    repeat_count = ?, mastery_status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    next_student,
                    next_analysis,
                    next_expl,
                    sub_category.strip(),
                    source_url.strip(),
                    new_repeat,
                    new_status,
                    ts,
                    mid,
                ),
            )
            conn.execute(
                """
                INSERT INTO analysis_history (
                    id, mistake_id, action, note, error_type, error_analysis,
                    knowledge_points_json, knowledge_explanation, key_reminder, created_at
                ) VALUES (?, ?, 'repeat_hit', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("hst"),
                    mid,
                    f"第 {new_repeat} 次重复出错（来源：{source}）",
                    existing["error_type"],
                    next_analysis,
                    existing["knowledge_points_json"],
                    next_expl,
                    existing["key_reminder"],
                    ts,
                ),
            )
            conn.commit()
            return (get_mistake(mid) or {}, False)
    finally:
        conn.close()

    doc_label = archive_title.strip() or f"智慧文化学习系统 · {sub_category or subject}采集归档"
    source_tag = f"ext://{source}/{sub_category or subject}"
    doc = get_or_create_source_document(
        source_tag=source_tag,
        original_filename=doc_label,
        grade_id=grade_id,
        subject=subject,
        notes=f"由浏览器扩展自动同步自 {source}",
    )

    conn = get_conn()
    try:
        max_idx_row = conn.execute(
            "SELECT COALESCE(MAX(question_index), 0) AS mx FROM mistakes WHERE document_id = ?",
            (doc["id"],),
        ).fetchone()
        next_idx = int((max_idx_row["mx"] if max_idx_row else 0) or 0) + 1
        mid = new_id("mst")
        conn.execute(
            """
            INSERT INTO mistakes (
                id, document_id, grade_id, subject, question_index,
                question_text, student_answer, correct_answer,
                error_type, error_analysis, knowledge_points_json,
                knowledge_explanation, key_reminder, difficulty,
                mastery_status, practice_count, correct_count,
                source, sub_category, external_key, source_url, repeat_count,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '待巩固', 0, 0, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                mid,
                doc["id"],
                grade_id,
                subject,
                next_idx,
                clean_q,
                student_answer.strip(),
                correct_answer.strip(),
                error_type.strip() or "概念混淆",
                error_analysis.strip(),
                json.dumps(kps, ensure_ascii=False),
                knowledge_explanation.strip(),
                key_reminder.strip(),
                difficulty.strip() or "中等",
                source.strip() or "zhwhxx",
                sub_category.strip(),
                external_key.strip(),
                source_url.strip(),
                ts,
                ts,
            ),
        )
        conn.execute(
            "UPDATE documents SET status = 'analyzed', updated_at = ? WHERE id = ?",
            (ts, doc["id"]),
        )
        conn.execute(
            """
            INSERT INTO analysis_history (
                id, mistake_id, action, note, error_type, error_analysis,
                knowledge_points_json, knowledge_explanation, key_reminder, created_at
            ) VALUES (?, ?, 'initial', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("hst"),
                mid,
                f"首次采集入库（{source.strip() or 'zhwhxx'}）",
                error_type.strip() or "概念混淆",
                error_analysis.strip(),
                json.dumps(kps, ensure_ascii=False),
                knowledge_explanation.strip(),
                key_reminder.strip(),
                ts,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return (get_mistake(mid) or {}, True)


def record_analysis_snapshot(
    mistake_id: str,
    action: str = "enrich",
    note: str = "",
) -> None:
    """把当前错题讲解内容保存为一条历史快照（用于重新精讲/重分析前后对比追溯）。"""
    m = get_mistake(mistake_id)
    if not m:
        return
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO analysis_history (
                id, mistake_id, action, note, error_type, error_analysis,
                knowledge_points_json, knowledge_explanation, key_reminder, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("hst"),
                mistake_id,
                action,
                note,
                str(m.get("error_type", "")),
                str(m.get("error_analysis", "")),
                json.dumps(m.get("knowledge_points") or [], ensure_ascii=False),
                str(m.get("knowledge_explanation", "")),
                str(m.get("key_reminder", "")),
                now_str(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def list_analysis_history(mistake_id: str) -> list[dict[str, Any]]:
    """获取单道错题的历次分析/精讲/重复出错快照。"""
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM analysis_history WHERE mistake_id = ? ORDER BY created_at DESC, rowid DESC",
            (mistake_id,),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["knowledge_points"] = json.loads(item.pop("knowledge_points_json", "[]") or "[]")
            out.append(item)
        return out
    finally:
        conn.close()


def list_history_timeline(
    grade_id: str | None = None,
    subject: str | None = None,
    date_range: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    keyword: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """按时间倒序返回「资料/分析批次」及关联错题摘要，用于历史回顾时间线。"""
    conn = get_conn()
    try:
        clauses: list[str] = ["COALESCE(d.deleted_at, '') = ''"]
        params: list[Any] = []
        if grade_id and grade_id != "all":
            clauses.append("d.grade_id = ?")
            params.append(grade_id)
        if subject and subject != "全部":
            clauses.append("d.confirmed_subject = ?")
            params.append(subject)
        d_clause, d_params = _date_cutoff_clause(
            "COALESCE(NULLIF(d.updated_at, ''), d.created_at)",
            date_range,
            start_date,
            end_date,
        )
        m_clause, m_params = _date_cutoff_clause("m.created_at", date_range, start_date, end_date)
        if d_clause:
            clauses.append(f"(({d_clause}) OR EXISTS (SELECT 1 FROM mistakes m WHERE m.document_id = d.id AND ({m_clause})))")
            params.extend(d_params)
            params.extend(m_params)
        if keyword:
            like = f"%{keyword.strip()}%"
            clauses.append(
                "(d.original_filename LIKE ? OR d.extracted_text LIKE ? OR EXISTS ("
                "SELECT 1 FROM mistakes m WHERE m.document_id = d.id AND "
                "(m.question_text LIKE ? OR m.error_analysis LIKE ? OR m.knowledge_points_json LIKE ?)))"
            )
            params.extend([like, like, like, like, like])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        doc_rows = conn.execute(
            f"""
            SELECT d.* FROM documents d
            {where}
            ORDER BY COALESCE(NULLIF(d.updated_at, ''), d.created_at) DESC
            LIMIT ?
            """,
            params + [max(1, min(100, limit))],
        ).fetchall()

        timeline: list[dict[str, Any]] = []
        for drow in doc_rows:
            doc = _row_to_doc(drow)
            mrows = conn.execute(
                """
                SELECT m.*, d.original_filename, d.file_ext, d.stored_path, d.render_images_json
                FROM mistakes m
                LEFT JOIN documents d ON m.document_id = d.id
                WHERE m.document_id = ? AND COALESCE(m.deleted_at, '') = ''
                ORDER BY m.question_index ASC, m.created_at DESC
                """,
                (doc["id"],),
            ).fetchall()
            mistakes: list[dict[str, Any]] = []
            counts = {"total": 0, "待巩固": 0, "练习中": 0, "已掌握": 0}
            practice_total = 0
            for mr in mrows:
                m = _row_to_mistake(mr)
                m["render_images"] = json.loads(m.pop("render_images_json", "[]") or "[]")
                mistakes.append(m)
                counts["total"] += 1
                st = m.get("mastery_status") or "待巩固"
                counts[st] = counts.get(st, 0) + 1
                practice_total += int(m.get("practice_count") or 0)

            timeline.append(
                {
                    "document": doc,
                    "mistakes": mistakes,
                    "counts": counts,
                    "practice_total": practice_total,
                    "activity_at": doc.get("updated_at") or doc.get("created_at"),
                }
            )
        return timeline
    finally:
        conn.close()


def get_mistakes_by_ids(mistake_ids: list[str]) -> list[dict[str, Any]]:
    clean_ids = [str(mid).strip() for mid in mistake_ids if str(mid).strip()]
    if not clean_ids:
        return []
    conn = get_conn()
    try:
        placeholders = ",".join("?" for _ in clean_ids)
        rows = conn.execute(
            f"""
            SELECT m.*, d.original_filename, d.file_ext, d.stored_path, d.render_images_json
            FROM mistakes m
            LEFT JOIN documents d ON m.document_id = d.id
            WHERE m.id IN ({placeholders})
              AND COALESCE(m.deleted_at, '') = ''
              AND COALESCE(d.deleted_at, '') = ''
            ORDER BY m.created_at DESC
            """,
            clean_ids,
        ).fetchall()
        res: list[dict[str, Any]] = []
        for row in rows:
            m = _row_to_mistake(row)
            m["render_images"] = json.loads(m.pop("render_images_json", "[]") or "[]")
            res.append(m)
        return res
    finally:
        conn.close()


def create_review_report(
    grade_id: str,
    subject: str,
    mistake_ids: list[str],
    user_question: str,
    report: dict[str, Any],
) -> dict[str, Any]:
    rid = new_id("rev")
    ts = now_str()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO review_reports (
                id, grade_id, subject, mistake_ids_json, user_question, report_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rid,
                grade_id,
                subject,
                json.dumps(mistake_ids, ensure_ascii=False),
                user_question,
                json.dumps(report, ensure_ascii=False),
                ts,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM review_reports WHERE id = ?", (rid,)).fetchone()
        return _row_to_review(row) if row else {}
    finally:
        conn.close()


def _row_to_review(row: sqlite3.Row) -> dict[str, Any]:
    r = dict(row)
    r["mistake_ids"] = json.loads(r.pop("mistake_ids_json", "[]") or "[]")
    r["report"] = json.loads(r.pop("report_json", "{}") or "{}")
    return r


def list_review_reports(limit: int = 20) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM review_reports WHERE COALESCE(deleted_at, '') = '' ORDER BY created_at DESC LIMIT ?",
            (max(1, min(50, limit)),),
        ).fetchall()
        return [_row_to_review(r) for r in rows]
    finally:
        conn.close()


def _safe_remove_rel_file(rel_path: str) -> None:
    if not rel_path or rel_path.startswith("ext://"):
        return
    try:
        root = DATA_DIR.resolve()
        target = (DATA_DIR / rel_path).resolve()
        if root in target.parents and target.is_file():
            target.unlink(missing_ok=True)
    except OSError:
        pass


def _cleanup_doc_files(conn: sqlite3.Connection, doc_ids: list[str]) -> None:
    if not doc_ids:
        return
    placeholders = ",".join("?" for _ in doc_ids)
    rows = conn.execute(
        f"SELECT stored_path, render_images_json FROM documents WHERE id IN ({placeholders})",
        doc_ids,
    ).fetchall()
    for r in rows:
        sp = str(r["stored_path"] or "")
        if sp:
            _safe_remove_rel_file(sp)
        for img in json.loads(r["render_images_json"] or "[]"):
            _safe_remove_rel_file(str(img))


def delete_mistake(mistake_id: str, permanent: bool = False) -> bool:
    conn = get_conn()
    try:
        if permanent:
            cur = conn.execute("DELETE FROM mistakes WHERE id = ?", (mistake_id,))
        else:
            ts = now_str()
            cur = conn.execute(
                "UPDATE mistakes SET deleted_at = ?, updated_at = ? WHERE id = ? AND COALESCE(deleted_at, '') = ''",
                (ts, ts, mistake_id),
            )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def delete_document(doc_id: str, permanent: bool = False) -> bool:
    conn = get_conn()
    try:
        if permanent:
            _cleanup_doc_files(conn, [doc_id])
            cur = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        else:
            ts = now_str()
            cur = conn.execute(
                "UPDATE documents SET deleted_at = ?, updated_at = ? WHERE id = ? AND COALESCE(deleted_at, '') = ''",
                (ts, ts, doc_id),
            )
            conn.execute(
                "UPDATE mistakes SET deleted_at = ?, updated_at = ? WHERE document_id = ? AND COALESCE(deleted_at, '') = ''",
                (ts, ts, doc_id),
            )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def delete_documents_batch(doc_ids: list[str], permanent: bool = False) -> int:
    clean_ids = [str(x).strip() for x in doc_ids if str(x).strip()]
    if not clean_ids:
        return 0
    conn = get_conn()
    try:
        placeholders = ",".join("?" for _ in clean_ids)
        if permanent:
            _cleanup_doc_files(conn, clean_ids)
            cur = conn.execute(f"DELETE FROM documents WHERE id IN ({placeholders})", clean_ids)
        else:
            ts = now_str()
            cur = conn.execute(
                f"UPDATE documents SET deleted_at = ?, updated_at = ? WHERE id IN ({placeholders}) AND COALESCE(deleted_at, '') = ''",
                [ts, ts] + clean_ids,
            )
            conn.execute(
                f"UPDATE mistakes SET deleted_at = ?, updated_at = ? WHERE document_id IN ({placeholders}) AND COALESCE(deleted_at, '') = ''",
                [ts, ts] + clean_ids,
            )
        conn.commit()
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def delete_mistakes_batch(mistake_ids: list[str], permanent: bool = False) -> int:
    clean_ids = [str(x).strip() for x in mistake_ids if str(x).strip()]
    if not clean_ids:
        return 0
    conn = get_conn()
    try:
        placeholders = ",".join("?" for _ in clean_ids)
        if permanent:
            cur = conn.execute(f"DELETE FROM mistakes WHERE id IN ({placeholders})", clean_ids)
        else:
            ts = now_str()
            cur = conn.execute(
                f"UPDATE mistakes SET deleted_at = ?, updated_at = ? WHERE id IN ({placeholders}) AND COALESCE(deleted_at, '') = ''",
                [ts, ts] + clean_ids,
            )
        conn.commit()
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def get_review_report(review_id: str, include_deleted: bool = False) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        clause = "" if include_deleted else "AND COALESCE(deleted_at, '') = ''"
        row = conn.execute(f"SELECT * FROM review_reports WHERE id = ? {clause}", (review_id,)).fetchone()
        return _row_to_review(row) if row else None
    finally:
        conn.close()


def delete_review_report(review_id: str, permanent: bool = False) -> bool:
    conn = get_conn()
    try:
        if permanent:
            cur = conn.execute("DELETE FROM review_reports WHERE id = ?", (review_id,))
        else:
            cur = conn.execute(
                "UPDATE review_reports SET deleted_at = ? WHERE id = ? AND COALESCE(deleted_at, '') = ''",
                (now_str(), review_id),
            )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _remaining_retention_text(deleted_at_str: str, days: int = TRASH_RETENTION_DAYS) -> str:
    try:
        dt = datetime.strptime(deleted_at_str, "%Y-%m-%d %H:%M:%S")
        expire_at = dt + timedelta(days=days)
        delta = expire_at - datetime.now()
        secs = int(delta.total_seconds())
        if secs <= 0:
            return "即将自动清理"
        rem_days = secs // 86400
        rem_hours = (secs % 86400) // 3600
        if rem_days > 0:
            return f"剩 {rem_days} 天 {rem_hours} 小时"
        rem_mins = max(1, (secs % 3600) // 60)
        return f"剩 {rem_hours} 小时 {rem_mins} 分钟" if rem_hours > 0 else f"剩 {rem_mins} 分钟"
    except Exception:
        return f"保留 {days} 天"


def purge_expired_trash(days: int = TRASH_RETENTION_DAYS) -> dict[str, int]:
    """自动彻底清理超过保留天数（默认 5 天）的回收站记录及本地附件文件。"""
    conn = get_conn()
    modifier = f"-{int(days)} days"
    try:
        exp_docs = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM documents WHERE COALESCE(deleted_at, '') != '' AND datetime(deleted_at) <= datetime('now', 'localtime', ?)",
                (modifier,),
            ).fetchall()
        ]
        if exp_docs:
            _cleanup_doc_files(conn, exp_docs)
        cur_m = conn.execute(
            "DELETE FROM mistakes WHERE COALESCE(deleted_at, '') != '' AND datetime(deleted_at) <= datetime('now', 'localtime', ?)",
            (modifier,),
        )
        cur_d = conn.execute(
            "DELETE FROM documents WHERE COALESCE(deleted_at, '') != '' AND datetime(deleted_at) <= datetime('now', 'localtime', ?)",
            (modifier,),
        )
        cur_r = conn.execute(
            "DELETE FROM review_reports WHERE COALESCE(deleted_at, '') != '' AND datetime(deleted_at) <= datetime('now', 'localtime', ?)",
            (modifier,),
        )
        conn.commit()
        return {
            "documents": int(cur_d.rowcount or 0),
            "mistakes": int(cur_m.rowcount or 0),
            "reviews": int(cur_r.rowcount or 0),
        }
    finally:
        conn.close()


def list_trash(days: int = TRASH_RETENTION_DAYS) -> dict[str, Any]:
    purge_expired_trash(days)
    conn = get_conn()
    try:
        doc_rows = conn.execute(
            """
            SELECT d.*, (SELECT COUNT(*) FROM mistakes m WHERE m.document_id = d.id) AS mistake_count
            FROM documents d
            WHERE COALESCE(d.deleted_at, '') != ''
            ORDER BY d.deleted_at DESC
            """
        ).fetchall()
        docs: list[dict[str, Any]] = []
        for r in doc_rows:
            d = _row_to_doc(r)
            d["remaining_text"] = _remaining_retention_text(d.get("deleted_at", ""), days)
            docs.append(d)

        # 仅列出文档仍正常、单独被删除的错题，避免与整份删除的文档重复展示
        mst_rows = conn.execute(
            """
            SELECT m.*, d.original_filename, d.file_ext, d.stored_path, d.render_images_json
            FROM mistakes m
            LEFT JOIN documents d ON m.document_id = d.id
            WHERE COALESCE(m.deleted_at, '') != '' AND COALESCE(d.deleted_at, '') = ''
            ORDER BY m.deleted_at DESC
            """
        ).fetchall()
        msts: list[dict[str, Any]] = []
        for mr in mst_rows:
            m = _row_to_mistake(mr)
            m["render_images"] = json.loads(m.pop("render_images_json", "[]") or "[]")
            m["remaining_text"] = _remaining_retention_text(m.get("deleted_at", ""), days)
            msts.append(m)

        rev_rows = conn.execute(
            "SELECT * FROM review_reports WHERE COALESCE(deleted_at, '') != '' ORDER BY deleted_at DESC"
        ).fetchall()
        revs: list[dict[str, Any]] = []
        for rr in rev_rows:
            rv = _row_to_review(rr)
            rv["remaining_text"] = _remaining_retention_text(rv.get("deleted_at", ""), days)
            revs.append(rv)

        return {
            "retention_days": days,
            "documents": docs,
            "mistakes": msts,
            "reviews": revs,
            "total_count": len(docs) + len(msts) + len(revs),
        }
    finally:
        conn.close()


def restore_trash_items(item_type: str, ids: list[str]) -> int:
    clean_ids = [str(x).strip() for x in ids if str(x).strip()]
    if not clean_ids:
        return 0
    conn = get_conn()
    ts = now_str()
    try:
        placeholders = ",".join("?" for _ in clean_ids)
        if item_type == "document":
            cur = conn.execute(
                f"UPDATE documents SET deleted_at = '', updated_at = ? WHERE id IN ({placeholders}) AND COALESCE(deleted_at, '') != ''",
                [ts] + clean_ids,
            )
            conn.execute(
                f"UPDATE mistakes SET deleted_at = '', updated_at = ? WHERE document_id IN ({placeholders}) AND COALESCE(deleted_at, '') != ''",
                [ts] + clean_ids,
            )
        elif item_type == "mistake":
            # 若所属文档也在回收站，先一并恢复文档保证外键一致
            doc_rows = conn.execute(
                f"SELECT DISTINCT document_id FROM mistakes WHERE id IN ({placeholders})",
                clean_ids,
            ).fetchall()
            doc_ids = [r["document_id"] for r in doc_rows if r["document_id"]]
            if doc_ids:
                d_ph = ",".join("?" for _ in doc_ids)
                conn.execute(
                    f"UPDATE documents SET deleted_at = '', updated_at = ? WHERE id IN ({d_ph}) AND COALESCE(deleted_at, '') != ''",
                    [ts] + doc_ids,
                )
            cur = conn.execute(
                f"UPDATE mistakes SET deleted_at = '', updated_at = ? WHERE id IN ({placeholders}) AND COALESCE(deleted_at, '') != ''",
                [ts] + clean_ids,
            )
        elif item_type == "review":
            cur = conn.execute(
                f"UPDATE review_reports SET deleted_at = '' WHERE id IN ({placeholders}) AND COALESCE(deleted_at, '') != ''",
                clean_ids,
            )
        else:
            raise ValueError(f"未知的回收站类型: {item_type}")
        conn.commit()
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def purge_trash_items(item_type: str, ids: list[str] | None = None) -> dict[str, int]:
    conn = get_conn()
    try:
        if item_type == "all":
            all_docs = [
                r["id"] for r in conn.execute("SELECT id FROM documents WHERE COALESCE(deleted_at, '') != ''").fetchall()
            ]
            if all_docs:
                _cleanup_doc_files(conn, all_docs)
            cm = conn.execute("DELETE FROM mistakes WHERE COALESCE(deleted_at, '') != ''").rowcount or 0
            cd = conn.execute("DELETE FROM documents WHERE COALESCE(deleted_at, '') != ''").rowcount or 0
            cr = conn.execute("DELETE FROM review_reports WHERE COALESCE(deleted_at, '') != ''").rowcount or 0
            conn.commit()
            return {"documents": int(cd), "mistakes": int(cm), "reviews": int(cr)}

        clean_ids = [str(x).strip() for x in (ids or []) if str(x).strip()]
        if not clean_ids:
            return {"documents": 0, "mistakes": 0, "reviews": 0}
        placeholders = ",".join("?" for _ in clean_ids)
        if item_type == "document":
            _cleanup_doc_files(conn, clean_ids)
            cd = conn.execute(
                f"DELETE FROM documents WHERE id IN ({placeholders}) AND COALESCE(deleted_at, '') != ''",
                clean_ids,
            ).rowcount or 0
            conn.commit()
            return {"documents": int(cd), "mistakes": 0, "reviews": 0}
        if item_type == "mistake":
            cm = conn.execute(
                f"DELETE FROM mistakes WHERE id IN ({placeholders}) AND COALESCE(deleted_at, '') != ''",
                clean_ids,
            ).rowcount or 0
            conn.commit()
            return {"documents": 0, "mistakes": int(cm), "reviews": 0}
        if item_type == "review":
            cr = conn.execute(
                f"DELETE FROM review_reports WHERE id IN ({placeholders}) AND COALESCE(deleted_at, '') != ''",
                clean_ids,
            ).rowcount or 0
            conn.commit()
            return {"documents": 0, "mistakes": 0, "reviews": int(cr)}
        raise ValueError(f"未知的回收站类型: {item_type}")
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
        clauses: list[str] = ["COALESCE(m.deleted_at, '') = ''", "COALESCE(d.deleted_at, '') = ''"]
        params: list[Any] = []
        if mistake_id:
            clauses.append("p.mistake_id = ?")
            params.append(mistake_id)
        if grade_id and grade_id != "all":
            clauses.append("p.grade_id = ?")
            params.append(grade_id)
        where = f"WHERE {' AND '.join(clauses)}"
        rows = conn.execute(
            f"""
            SELECT p.* FROM practice_sets p
            JOIN mistakes m ON p.mistake_id = m.id
            LEFT JOIN documents d ON m.document_id = d.id
            {where}
            ORDER BY p.created_at DESC
            """,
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
        has_grade = bool(grade_id and grade_id != "all")
        params = [grade_id] if has_grade else []

        doc_where = "WHERE COALESCE(deleted_at, '') = ''" + (" AND grade_id = ?" if has_grade else "")
        doc_count = conn.execute(f"SELECT COUNT(*) FROM documents {doc_where}", params).fetchone()[0]

        mst_where = "WHERE COALESCE(m.deleted_at, '') = '' AND COALESCE(d.deleted_at, '') = ''" + (
            " AND m.grade_id = ?" if has_grade else ""
        )
        mst_rows = conn.execute(
            f"""
            SELECT m.subject, m.mastery_status, m.knowledge_points_json, m.error_type
            FROM mistakes m
            LEFT JOIN documents d ON m.document_id = d.id
            {mst_where}
            """,
            params,
        ).fetchall()
        prc_where = "WHERE COALESCE(m.deleted_at, '') = '' AND COALESCE(d.deleted_at, '') = ''" + (
            " AND p.grade_id = ?" if has_grade else ""
        )
        prc_count = conn.execute(
            f"""
            SELECT COUNT(*) FROM practice_sets p
            JOIN mistakes m ON p.mistake_id = m.id
            LEFT JOIN documents d ON m.document_id = d.id
            {prc_where}
            """,
            params,
        ).fetchone()[0]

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
