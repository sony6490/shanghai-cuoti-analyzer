# -*- coding: utf-8 -*-
"""国内大模型（DeepSeek / 通义千问 / 智谱 GLM / Kimi / Ollama）OpenAI 兼容接口客户端。"""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from database import DATA_DIR, get_setting


class LLMNotConfiguredError(RuntimeError):
    """未配置 API Key 或接口地址时抛出。"""


class LLMRequestError(RuntimeError):
    """大模型接口调用失败时抛出。"""


def get_llm_config() -> dict[str, Any]:
    cfg = get_setting("llm_config", {}) or {}
    return {
        "provider": cfg.get("provider", "qwen"),
        "base_url": str(cfg.get("base_url", "")).strip().rstrip("/"),
        "api_key": str(cfg.get("api_key", "")).strip(),
        "text_model": str(cfg.get("text_model", "")).strip(),
        "fast_model": str(cfg.get("fast_model", "")).strip(),
        "vision_model": str(cfg.get("vision_model", "")).strip(),
        "use_vision": bool(cfg.get("use_vision", True)),
    }


def is_llm_ready(cfg: dict[str, Any] | None = None) -> bool:
    c = cfg or get_llm_config()
    if not c["base_url"] or not (c["text_model"] or c["fast_model"] or c["vision_model"]):
        return False
    if c["provider"] == "ollama":
        return True
    return bool(c["api_key"])


def get_active_model_name(prefer_fast: bool = False, has_images: bool = False) -> str:
    cfg = get_llm_config()
    if has_images and cfg["use_vision"] and cfg["vision_model"]:
        return _sanitize_model_name(cfg["vision_model"])
    if prefer_fast and cfg["fast_model"]:
        return _sanitize_model_name(cfg["fast_model"])
    return _sanitize_model_name(cfg["text_model"] or cfg["fast_model"] or cfg["vision_model"])


def _encode_image_data_url(rel_path: str) -> str | None:
    full_path = DATA_DIR / rel_path
    if not full_path.exists():
        return None
    raw = full_path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def chat_completion(
    system_prompt: str,
    user_prompt: str,
    image_rel_paths: list[str] | None = None,
    temperature: float = 0.2,
    timeout: int = 120,
    prefer_fast: bool = False,
    disable_thinking: bool = True,
) -> str:
    """调用 OpenAI 兼容 /chat/completions；如配置了视觉模型且提供图片，优先使用视觉模型，失败时降级文本模型；prefer_fast=True 时优先用快速模型。"""
    cfg = get_llm_config()
    if not is_llm_ready(cfg):
        raise LLMNotConfiguredError("尚未配置大模型 API Key（请在右上角【模型设置】中填写 DeepSeek / 通义千问 / 智谱 / Kimi 或本地 Ollama 配置）。")

    images = [p for p in (image_rel_paths or []) if (DATA_DIR / p).exists()][:3]
    use_vision_now = bool(images and cfg["use_vision"] and cfg["vision_model"])

    if use_vision_now:
        try:
            content_parts: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
            for rel in images:
                data_url = _encode_image_data_url(rel)
                if data_url:
                    content_parts.append({"type": "image_url", "image_url": {"url": data_url}})
            return _post_chat(
                base_url=cfg["base_url"],
                api_key=cfg["api_key"] or "ollama",
                model=cfg["vision_model"],
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": content_parts},
                ],
                temperature=temperature,
                timeout=timeout,
                disable_thinking=disable_thinking,
            )
        except LLMRequestError:
            if not (cfg["text_model"] or cfg["fast_model"]):
                raise

    if prefer_fast and cfg["fast_model"]:
        model_name = cfg["fast_model"]
    else:
        model_name = cfg["text_model"] or cfg["fast_model"] or cfg["vision_model"]

    return _post_chat(
        base_url=cfg["base_url"],
        api_key=cfg["api_key"] or "ollama",
        model=model_name,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
        timeout=timeout,
        disable_thinking=disable_thinking,
    )


def _sanitize_model_name(model: str) -> str:
    """防止误把多模型斜杠列表（如 a/b/c）直接当成单个模型 ID 发送。"""
    m = str(model or "").strip()
    if m.count("/") >= 2:
        parts = [p.strip() for p in m.split("/") if p.strip()]
        if parts:
            return parts[0]
    return m


def _post_chat(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    temperature: float,
    timeout: int,
    disable_thinking: bool = True,
) -> str:
    url = f"{base_url}/chat/completions"
    clean_model = _sanitize_model_name(model)
    payload: dict[str, Any] = {
        "model": clean_model,
        "messages": messages,
        "temperature": temperature,
    }
    if disable_thinking and ("aliyuncs.com" in base_url or "qwen" in clean_model.lower()):
        payload["enable_thinking"] = False

    def _send(pl: dict[str, Any]) -> str:
        body = json.dumps(pl, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        if not choices:
            raise LLMRequestError(f"模型返回空结果: {data}")
        msg = choices[0].get("message", {})
        content = msg.get("content", "")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        return str(content).strip()

    try:
        return _send(payload)
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="ignore")
        # 若网关/模型不支持 enable_thinking 参数，自动去掉后重试一次
        if exc.code == 400 and "enable_thinking" in payload and "enable_thinking" in err_text:
            payload.pop("enable_thinking", None)
            try:
                return _send(payload)
            except Exception as retry_exc:
                raise LLMRequestError(f"模型接口错误: {retry_exc}") from retry_exc
        raise LLMRequestError(f"模型接口 HTTP {exc.code}: {err_text[:400]}") from exc
    except urllib.error.URLError as exc:
        raise LLMRequestError(f"无法连接到模型接口 ({url}): {exc.reason}") from exc
    except Exception as exc:
        raise LLMRequestError(f"调用大模型异常: {exc}") from exc


def extract_json_from_text(raw: str) -> Any:
    """稳健提取模型输出中的 JSON（兼容 ```json 代码块及前后解释文字）。"""
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = cleaned.find(open_ch)
        end = cleaned.rfind(close_ch)
        if start != -1 and end > start:
            snippet = cleaned[start : end + 1]
            try:
                return json.loads(snippet)
            except json.JSONDecodeError:
                continue
    raise ValueError(f"未能从模型响应中解析出有效 JSON：{raw[:300]}")


def test_connection(override_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """测试当前或待保存的大模型配置是否连通。"""
    cfg = override_cfg or get_llm_config()
    base_url = str(cfg.get("base_url", "")).strip().rstrip("/")
    api_key = str(cfg.get("api_key", "")).strip()
    provider = str(cfg.get("provider", "qwen")).strip()
    model = str(cfg.get("text_model") or cfg.get("vision_model") or "").strip()

    if not base_url or not model:
        return {"ok": False, "message": "请填写完整的 Base URL 和模型名称。"}
    if provider != "ollama" and not api_key:
        return {"ok": False, "message": "请先填写 API Key。"}

    try:
        reply = _post_chat(
            base_url=base_url,
            api_key=api_key or "ollama",
            model=model,
            messages=[{"role": "user", "content": "请仅回复：OK"}],
            temperature=0.0,
            timeout=25,
        )
        return {"ok": True, "message": f"连接成功！模型 {model} 响应：{reply[:40]}"}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


def fetch_available_models(override_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """调用 OpenAI 兼容 /models 接口拉取当前 Key 实际可用的模型列表。"""
    cfg = override_cfg or get_llm_config()
    base_url = str(cfg.get("base_url", "")).strip().rstrip("/")
    api_key = str(cfg.get("api_key", "")).strip()
    provider = str(cfg.get("provider", "qwen")).strip()

    if not base_url:
        return {"ok": False, "models": [], "message": "请先填写 API Base URL。"}
    if provider != "ollama" and not api_key:
        return {"ok": False, "models": [], "message": "请先填写 API Key 再拉取模型列表。"}

    url = f"{base_url}/models"
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {api_key or 'ollama'}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = data.get("data") or []
        models = sorted({str(m.get("id", "")).strip() for m in items if isinstance(m, dict) and m.get("id")})
        if not models:
            return {"ok": False, "models": [], "message": "接口未返回可用模型列表，可参考上方推荐模型手动填写。"}
        return {"ok": True, "models": models, "message": f"已获取 {len(models)} 个可用模型，点击下方标签即可填入。"}
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="ignore")
        return {"ok": False, "models": [], "message": f"拉取模型列表失败 HTTP {exc.code}: {err_text[:250]}"}
    except Exception as exc:
        return {"ok": False, "models": [], "message": f"拉取模型列表异常: {exc}"}
