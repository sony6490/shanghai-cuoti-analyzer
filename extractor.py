# -*- coding: utf-8 -*-
"""多格式错题资料解析器：支持 PDF、图片（PNG/JPG/WEBP/BMP）、Word（.docx）。"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

import pymupdf as fitz
from docx import Document as DocxDocument
from PIL import Image

from database import RENDERS_DIR

_OCR_ENGINE = None


def _get_ocr():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def run_ocr_on_image(image_path: Path) -> str:
    """对单张图片运行本地 RapidOCR，返回按行拼接的文字。"""
    try:
        ocr = _get_ocr()
        result, _ = ocr(str(image_path))
        if not result:
            return ""
        lines = [item[1].strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
        return "\n".join(lines)
    except Exception as exc:
        return f"[OCR识别提示: {exc}]"


def _normalize_image(src_path: Path, out_prefix: str) -> Path:
    """将图片转换为适合预览与多模态模型的 PNG/JPG（限制最大边长 2048px）。"""
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RENDERS_DIR / f"{out_prefix}.png"
    with Image.open(src_path) as img:
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        max_side = 2048
        w, h = img.size
        if max(w, h) > max_side:
            ratio = max_side / float(max(w, h))
            img = img.resize((int(w * ratio), int(h * ratio)), Image.Resampling.LANCZOS)
        img.save(out_path, format="PNG", optimize=True)
    return out_path


def extract_content(file_path: Path, doc_key: str | None = None) -> dict[str, Any]:
    """
    统一抽取 PDF / 图片 / Word 的文本与渲染图片路径。
    返回:
      {
        "text": "...",
        "render_images": ["renders/xxx.png", ...],  # 相对于 DATA_DIR 的路径
        "page_count": int,
        "warnings": [...]
      }
    """
    ext = file_path.suffix.lower()
    key = doc_key or uuid.uuid4().hex[:10]
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    if ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}:
        render_path = _normalize_image(file_path, f"{key}_img")
        ocr_text = run_ocr_on_image(render_path)
        return {
            "text": ocr_text,
            "render_images": [f"renders/{render_path.name}"],
            "page_count": 1,
            "warnings": warnings,
        }

    if ext == ".pdf":
        return _extract_pdf(file_path, key, warnings)

    if ext == ".docx":
        return _extract_docx(file_path, key, warnings)

    if ext == ".doc":
        warnings.append("暂不直接支持旧版二进制 .doc 格式，请在 Word/WPS 中另存为 .docx 或导出为 PDF 后上传。")
        return {
            "text": "",
            "render_images": [],
            "page_count": 0,
            "warnings": warnings,
        }

    if ext in {".txt", ".md"}:
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        return {
            "text": content.strip(),
            "render_images": [],
            "page_count": 1,
            "warnings": warnings,
        }

    raise ValueError(f"不支持的文件格式: {ext}。请上传 PDF、图片（PNG/JPG/WEBP/BMP）或 Word（.docx）。")


def _extract_pdf(file_path: Path, key: str, warnings: list[str]) -> dict[str, Any]:
    doc = fitz.open(str(file_path))
    texts: list[str] = []
    render_images: list[str] = []
    max_render_pages = min(len(doc), 8)

    try:
        for idx, page in enumerate(doc):
            page_num = idx + 1
            raw_text = (page.get_text("text") or "").strip()

            render_name = f"{key}_p{page_num}.png"
            render_path = RENDERS_DIR / render_name
            if idx < max_render_pages:
                pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False)
                pix.save(str(render_path))
                render_images.append(f"renders/{render_name}")

            # 若页面为扫描件/图片型 PDF（文字少于 35 字），自动执行 OCR
            if len(raw_text) < 35 and render_path.exists():
                ocr_text = run_ocr_on_image(render_path)
                combined = f"--- 第 {page_num} 页（OCR识别）---\n{ocr_text or raw_text}"
            else:
                combined = f"--- 第 {page_num} 页 ---\n{raw_text}"
            texts.append(combined)

        if len(doc) > max_render_pages:
            warnings.append(f"PDF 共 {len(doc)} 页，已为前 {max_render_pages} 页生成高清视图供看图分析。")

        return {
            "text": "\n\n".join(texts).strip(),
            "render_images": render_images,
            "page_count": len(doc),
            "warnings": warnings,
        }
    finally:
        doc.close()


def _extract_docx(file_path: Path, key: str, warnings: list[str]) -> dict[str, Any]:
    docx_doc = DocxDocument(str(file_path))
    parts: list[str] = []

    for para in docx_doc.paragraphs:
        txt = para.text.strip()
        if txt:
            parts.append(txt)

    for t_idx, table in enumerate(docx_doc.tables, start=1):
        table_lines: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if any(cells):
                table_lines.append(" | ".join(cells))
        if table_lines:
            parts.append(f"[表格 {t_idx}]\n" + "\n".join(table_lines))

    # 提取 Word 文档中嵌入的错题截图
    render_images: list[str] = []
    ocr_blocks: list[str] = []
    img_counter = 0
    for rel in docx_doc.part.rels.values():
        if "image" in rel.reltype:
            img_counter += 1
            if img_counter > 8:
                warnings.append("Word 文档内嵌图片超过 8 张，仅对前 8 张进行了预览与 OCR 提取。")
                break
            blob = rel.target_part.blob
            ext = os.path.splitext(rel.target_ref)[1] or ".png"
            tmp_path = RENDERS_DIR / f"{key}_raw_{img_counter}{ext}"
            tmp_path.write_bytes(blob)
            norm_path = _normalize_image(tmp_path, f"{key}_docx_img_{img_counter}")
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            render_images.append(f"renders/{norm_path.name}")
            ocr_txt = run_ocr_on_image(norm_path)
            if ocr_txt and not ocr_txt.startswith("[OCR识别提示"):
                ocr_blocks.append(f"[内嵌图片 {img_counter} OCR]\n{ocr_txt}")

    full_text = "\n\n".join(parts + ocr_blocks).strip()
    return {
        "text": full_text,
        "render_images": render_images,
        "page_count": max(1, len(render_images)),
        "warnings": warnings,
    }
