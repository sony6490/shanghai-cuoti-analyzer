# -*- coding: utf-8 -*-
"""错题智能处理核心引擎：
1. 先判断资料属于当前年级（如上海初一/初二）的哪个科目；
2. 拆解错题、诊断错因并精讲对应上海教材知识点；
3. 针对错因生成巩固练习题并支持在线自动批改。
"""

from __future__ import annotations

import re
from typing import Any

from curriculum import get_grade_config, get_subjects_for_grade
from llm_client import (
    LLMNotConfiguredError,
    chat_completion,
    extract_json_from_text,
    is_llm_ready,
)


def _stage_label(grade_cfg: dict[str, Any]) -> str:
    if grade_cfg.get("stage") == "高中":
        return "上海“3+3”新高考高中"
    return "上海“五四制”初中"


def _rule_based_subject_guess(text: str, filename: str, grade_id: str) -> dict[str, Any]:
    """当未配置 API Key 或需要快速兜底时，按上海五四制年级学科特征词典判科。"""
    subjects = get_subjects_for_grade(grade_id)
    corpus = f"{filename}\n{text}".lower()

    scores: list[tuple[int, str, list[str]]] = []
    for subj in subjects:
        name = subj["name"]
        hits: list[str] = []
        score = 0
        if name.lower() in corpus:
            score += 6
            hits.append(f"包含学科名称“{name}”")
        for kw in subj.get("keywords", []):
            if kw.lower() in corpus:
                score += 2
                if len(hits) < 4:
                    hits.append(kw)
        # 英语字母比例启发式判断（排除纯公式表达式干扰）
        if name == "英语":
            ascii_words = re.findall(r"\b[a-zA-Z]{3,}\b", text)
            ascii_letters = len(re.findall(r"[a-zA-Z]", text))
            if len(text) > 20 and ascii_letters / max(1, len(text)) > 0.35 and len(ascii_words) >= 4:
                score += 5
                hits.append("英文单词与句子占比较高")
        # 数学公式/符号启发式判断
        if name == "数学":
            math_hits = len(re.findall(r"[=+\-×÷∠△√π²³]|\\[a-z]+|[xy]\s*[=+\-]", text))
            if math_hits >= 3:
                score += 3
                hits.append("包含较多算式或几何符号")
        scores.append((score, name, hits))

    scores.sort(key=lambda x: x[0], reverse=True)
    best_score, best_name, best_hits = scores[0]
    if best_score <= 0:
        return {
            "subject": subjects[0]["name"],
            "confidence": 0.35,
            "reason": "未检测到明显学科关键词（当前未启用大模型或图片文字较少），请手动确认科目。",
            "candidates": [s["name"] for s in subjects],
            "method": "rule",
        }
    conf = min(0.92, round(0.48 + best_score * 0.05, 2))
    reason = f"本地特征匹配命中：{', '.join(best_hits)}"
    return {
        "subject": best_name,
        "confidence": conf,
        "reason": reason,
        "candidates": [s[1] for s in scores[:3] if s[0] > 0],
        "method": "rule",
    }


def classify_subject(
    text: str,
    filename: str,
    grade_id: str,
    image_rel_paths: list[str] | None = None,
) -> dict[str, Any]:
    """第一步：判断上传的 PDF/图片/Word 属于当前上海年级下的哪个学科。"""
    grade_cfg = get_grade_config(grade_id)
    subjects = grade_cfg["subjects"]
    subject_names = [s["name"] for s in subjects]

    if not is_llm_ready():
        return _rule_based_subject_guess(text, filename, grade_id)

    subject_desc = "\n".join(
        f"- {s['name']}（核心范围：{'、'.join(s.get('topics', [])[:4])}）"
        for s in subjects
    )
    stage_label = _stage_label(grade_cfg)
    system_prompt = (
        f"你是一位熟悉{stage_label}课程体系的资深教研老师。"
        "你的首要任务是根据学生上传资料的文字内容、文件名及图片内容，判断它属于当前年级的哪一个学科。"
        "必须严格返回 JSON 对象，不要输出任何额外解释。"
    )
    user_prompt = f"""当前学生学龄阶段：{stage_label}【{grade_cfg['name']}】
该年级开设学科如下：
{subject_desc}

原始文件名：{filename}
提取到的文本内容（可能含 OCR 识别文本）：
\"\"\"
{text[:3500] if text.strip() else "（未提取到明显纯文本，请重点结合附件图片判断）"}
\"\"\"

请严格从候选学科列表 {subject_names} 中选择最匹配的 1 个学科，并输出 JSON：
{{
  "subject": "必须是候选列表中的精确名称之一",
  "confidence": 0.95,
  "reason": "用一句话说明判断依据（如出现哪些题型、知识点或术语）",
  "candidates": ["第一可能学科", "第二可能学科"]
}}"""

    try:
        raw = chat_completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_rel_paths=image_rel_paths,
            temperature=0.1,
            timeout=60,
            prefer_fast=not bool(image_rel_paths),
        )
        parsed = extract_json_from_text(raw)
        chosen = str(parsed.get("subject", "")).strip()
        if chosen not in subject_names:
            # 模糊容错
            for name in subject_names:
                if name in chosen or chosen in name:
                    chosen = name
                    break
            else:
                return _rule_based_subject_guess(text, filename, grade_id)
        return {
            "subject": chosen,
            "confidence": float(parsed.get("confidence", 0.9)),
            "reason": str(parsed.get("reason", "AI 根据题目内容与学科知识特征完成识别")).strip(),
            "candidates": parsed.get("candidates") or [chosen],
            "method": "llm",
        }
    except Exception:
        return _rule_based_subject_guess(text, filename, grade_id)


def analyze_mistakes(
    text: str,
    filename: str,
    grade_id: str,
    subject: str,
    image_rel_paths: list[str] | None = None,
    user_note: str = "",
) -> list[dict[str, Any]]:
    """第二步：从上传资料中拆解错题、分析错因、对应上海教材知识点讲解。"""
    grade_cfg = get_grade_config(grade_id)
    subj_meta = next((s for s in grade_cfg["subjects"] if s["name"] == subject), None)
    topics_hint = "、".join(subj_meta.get("topics", [])) if subj_meta else ""

    stage_label = _stage_label(grade_cfg)
    system_prompt = (
        f"你是一位{stage_label}【{grade_cfg['name']} - {subject}】金牌辅导老师。"
        "你擅长从学生上传的试卷、作业照片、PDF 或 Word 错题集中精准识别错题（尤其关注红笔批改、打叉、错解步骤），"
        "给出直击本质的错因诊断，并结合上海本地教材（沪教版/上教版/统编版及上海考纲）把对应的知识点讲透。"
        "请只返回合法 JSON。"
    )
    user_prompt = f"""【学习档案】{stage_label} {grade_cfg['name']} · {subject}
【参考知识点范围】{topics_hint or '本年级核心考点'}
【文件名】{filename}
【家长/学生补充说明】{user_note or '无'}

【资料文本内容】
\"\"\"
{text[:6000] if text.strip() else "（请直接识别所附图片中的题目和做错位置）"}
\"\"\"

请识别资料中的错题（如果是一份包含多道题的卷子，请重点提取标错/有疑难的题目，最多提取 6 道；如果整份资料就是 1 道题，则提取该题）。
请严格输出如下 JSON 格式：
{{
  "mistakes": [
    {{
      "question_text": "完整清晰的题干原文（如有数学公式请用清晰符号或 LaTeX 表达）",
      "student_answer": "学生当时的错解或错误选项（若图片/文本中看不出，请写“未标明原错解，按典型易错点分析”）",
      "correct_answer": "标准正确答案及关键解题步骤",
      "error_type": "从以下选择最贴切的一类：概念混淆 / 审题漏条件 / 计算与符号失误 / 公式定理误用 / 思路方法卡壳 / 表达与规范扣分 / 词汇语法偏差",
      "error_analysis": "具体分析为什么会做错、思维卡在哪里、哪一步出现了偏差（100-220字）",
      "knowledge_points": ["知识点标签1", "知识点标签2"],
      "knowledge_explanation": "对应上海教材知识点的系统讲解：核心概念、适用条件、常用解题套路与例题示范（150-320字，条理清晰）",
      "key_reminder": "一句话考前防错口诀或避坑提醒",
      "difficulty": "基础 / 中等 / 拔高"
    }}
  ]
}}"""

    raw = chat_completion(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_rel_paths=image_rel_paths,
        temperature=0.2,
        timeout=120,
    )
    parsed = extract_json_from_text(raw)
    items = parsed.get("mistakes") if isinstance(parsed, dict) else parsed
    if not isinstance(items, list) or not items:
        raise ValueError("模型未返回有效的错题列表，请检查上传内容是否清晰。")
    return items


def generate_targeted_practice(
    mistake: dict[str, Any],
    count: int = 3,
    target_difficulty: str = "阶梯巩固（基础+变式）",
) -> dict[str, Any]:
    """第三步：针对具体错因与薄弱知识点，出对应的巩固练习题。"""
    grade_cfg = get_grade_config(mistake["grade_id"])
    subject = mistake["subject"]
    kps = "、".join(mistake.get("knowledge_points") or []) or subject

    stage_label = _stage_label(grade_cfg)
    system_prompt = (
        f"你是{stage_label}【{grade_cfg['name']} - {subject}】命题专家。"
        "现在要针对学生的一道具体错题，定向命制巩固练习题。"
        "要求题目紧扣同一个易错点和知识点，避免机械照搬原题数字，而是做“变式+防错陷阱”设计。"
        "请只返回合法 JSON。"
    )
    user_prompt = f"""【学龄阶段】{stage_label} {grade_cfg['name']} · {subject}
【原错题】{mistake['question_text'][:600]}
【学生错因】{mistake.get('error_type', '')}：{mistake.get('error_analysis', '')[:350]}
【薄弱知识点】{kps}
【本次难度】{target_difficulty}
【题数】{count} 道

请紧凑命制 {count} 道针对性巩固练习题（优先选择题/填空题，解法与防错提示各控制在 1~3 句精炼要点，加速输出），严格输出 JSON：
{{
  "target_weakness": "1句话核心弱点",
  "questions": [
    {{
      "index": 1,
      "type": "选择题 或 填空题 或 解答题",
      "stem": "题干内容",
      "options": ["A. ...", "B. ...", "C. ...", "D. ..."],
      "answer": "标准答案（选择题只写字母如 B）",
      "solution": "精炼解题过程与避坑要点",
      "trap_tip": "1句话防错陷阱提示"
    }}
  ]
}}
注意：填空题或解答题 options 请设为 []。"""

    raw = chat_completion(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_rel_paths=None,
        temperature=0.4,
        timeout=90,
        prefer_fast=True,
    )
    parsed = extract_json_from_text(raw)
    questions = parsed.get("questions") or []
    if not isinstance(questions, list) or not questions:
        raise ValueError("未能成功生成巩固练习题，请重试。")
    return {
        "target_weakness": str(parsed.get("target_weakness", kps)).strip(),
        "questions": questions,
    }


def grade_practice_answers(
    practice_set: dict[str, Any],
    user_answers: dict[str, str],
) -> dict[str, Any]:
    """批改在线巩固练习：客观题精确比对，主观题有大模型时智能点评，无大模型时展示参考答案自评。"""
    questions = practice_set.get("questions") or []
    results: list[dict[str, Any]] = []
    score = 0
    subjective_items: list[tuple[int, dict[str, Any], str]] = []

    for idx, q in enumerate(questions):
        qid = str(q.get("index", idx + 1))
        u_ans = str(user_answers.get(qid, "")).strip()
        std_ans = str(q.get("answer", "")).strip()
        q_type = str(q.get("type", "")).strip()

        if q.get("options"):
            u_norm = re.sub(r"[^A-Za-z]", "", u_ans).upper()[:1]
            s_norm = re.sub(r"[^A-Za-z]", "", std_ans).upper()[:1]
            is_correct = bool(u_norm and s_norm and u_norm == s_norm)
            if is_correct:
                score += 1
            results.append(
                {
                    "index": qid,
                    "is_correct": is_correct,
                    "user_answer": u_ans or "未作答",
                    "correct_answer": std_ans,
                    "comment": "回答正确，已避开常见陷阱！" if is_correct else f"答案有误，建议重看解析：{q.get('trap_tip', '')}",
                }
            )
        else:
            # 简单归一化精确比对，若不匹配且大模型可用，则交由大模型判定等价性
            u_clean = re.sub(r"\s+", "", u_ans).lower()
            s_clean = re.sub(r"\s+", "", std_ans).lower()
            if u_clean and u_clean == s_clean:
                score += 1
                results.append(
                    {
                        "index": qid,
                        "is_correct": True,
                        "user_answer": u_ans,
                        "correct_answer": std_ans,
                        "comment": "回答完全正确！",
                    }
                )
            elif q_type in {"填空题", "解答题"} and u_ans and is_llm_ready():
                subjective_items.append((len(results), q, u_ans))
                results.append(
                    {
                        "index": qid,
                        "is_correct": False,
                        "user_answer": u_ans,
                        "correct_answer": std_ans,
                        "comment": "",
                    }
                )
            else:
                results.append(
                    {
                        "index": qid,
                        "is_correct": False,
                        "user_answer": u_ans or "未作答",
                        "correct_answer": std_ans,
                        "comment": "请对照标准答案与解题步骤自查细节。",
                    }
                )

    if subjective_items and is_llm_ready():
        try:
            judge_prompt_items = [
                {
                    "index": str(q.get("index")),
                    "stem": q.get("stem"),
                    "standard_answer": q.get("answer"),
                    "student_answer": u_ans,
                }
                for _, q, u_ans in subjective_items
            ]
            raw = chat_completion(
                system_prompt="你是严谨的上海中学（初高中）阅卷老师，请判断学生的主观题/填空题作答是否实质等价于标准答案，并给出简短点评。只输出 JSON。",
                user_prompt=f"""请批改以下题目：
{judge_prompt_items}
输出格式：
{{"judgements": [{{"index": "1", "is_correct": true, "comment": "点评"}}]}}""",
                temperature=0.1,
                timeout=45,
            )
            parsed = extract_json_from_text(raw)
            judge_map = {str(j["index"]): j for j in (parsed.get("judgements") or [])}
            for res_pos, q, _ in subjective_items:
                qid = str(q.get("index"))
                j = judge_map.get(qid)
                if j:
                    ok = bool(j.get("is_correct"))
                    results[res_pos]["is_correct"] = ok
                    results[res_pos]["comment"] = str(j.get("comment", ""))
                    if ok:
                        score += 1
        except (LLMNotConfiguredError, Exception):
            pass

    return {
        "score": score,
        "total": len(questions),
        "results": results,
    }


def enrich_structured_mistake(mistake: dict[str, Any]) -> dict[str, Any]:
    """对外部结构化采集的错题/薄弱卡（如智慧文化系统）进行上海初高中考纲级深度精讲扩写。"""
    grade_cfg = get_grade_config(mistake.get("grade_id", "grade_7"))
    subject = mistake.get("subject") or "语文"
    sub_cat = mistake.get("sub_category") or subject
    stage_label = _stage_label(grade_cfg)
    subj_meta = next((s for s in grade_cfg["subjects"] if s["name"] == subject), None)
    topics_hint = "、".join(subj_meta.get("topics", [])) if subj_meta else ""

    system_prompt = (
        f"你是一位精通{stage_label}【{grade_cfg['name']} - {subject}】课程与中高考考纲的资深语文名师。"
        "现在需要把从外部题库采集的一道简略错题或薄弱知识卡，升级成适合上海学生复习的深度错题精讲卡片。"
        "请只返回合法 JSON。"
    )
    user_prompt = f"""【学习阶段】{stage_label} {grade_cfg['name']} · {subject}（专项：{sub_cat}）
【上海本年级核心考点参考】{topics_hint or '核心基础与阅读写作素养'}
【题目/内容】
{mistake.get('question_text', '')}

【学生错解/薄弱状态】{mistake.get('student_answer', '') or '未标明'}
【参考答案/原站释义】{mistake.get('correct_answer', '') or '见内容'}
【原站简略解析】{mistake.get('knowledge_explanation', '') or mistake.get('error_analysis', '') or '无'}

请结合上海初高中教材与考纲要求，输出如下 JSON：
{{
  "error_type": "从以下选最贴切的一类：概念混淆 / 字音字形辨析 / 词义成语误用 / 古诗文理解偏差 / 文学常识记忆偏差 / 审题漏条件 / 表达与规范扣分",
  "error_analysis": "直击这道题的易错原因、常见干扰项陷阱或记忆盲区（80-180字）",
  "knowledge_points": ["具体考点标签1", "具体考点标签2", "上海考纲关联标签3"],
  "knowledge_explanation": "系统精讲：讲清词义/字源/典故/诗文主旨/常考辨析，并指出在上海初中或高中考试中通常如何考查（150-320字）",
  "key_reminder": "一句话朗朗上口的防错口诀或秒杀提醒",
  "difficulty": "基础 / 中等 / 拔高"
}}"""

    raw = chat_completion(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_rel_paths=None,
        temperature=0.25,
        timeout=90,
    )
    parsed = extract_json_from_text(raw)
    if not isinstance(parsed, dict) or not parsed.get("knowledge_explanation"):
        raise ValueError("大模型未返回有效的精讲结果，请重试。")
    kps = parsed.get("knowledge_points") or []
    if isinstance(kps, str):
        kps = [kps]
    return {
        "error_type": str(parsed.get("error_type", mistake.get("error_type", "概念混淆"))).strip(),
        "error_analysis": str(parsed.get("error_analysis", "")).strip(),
        "knowledge_points": [str(x).strip() for x in kps if str(x).strip()],
        "knowledge_explanation": str(parsed.get("knowledge_explanation", "")).strip(),
        "key_reminder": str(parsed.get("key_reminder", "")).strip(),
        "difficulty": str(parsed.get("difficulty", "中等")).strip(),
    }


def review_mistakes_batch(
    mistakes: list[dict[str, Any]],
    user_question: str = "",
    fast_mode: bool = False,
    deep_thinking: bool = False,
) -> dict[str, Any]:
    """对用户选中的多条历史错题进行综合整理、共性诊断并回答用户提出的具体复习问题。
    默认采用“深度教研直出”（旗舰模型 + 关闭冗余慢思考），兼顾教研深度与稳定性。
    """
    if not mistakes:
        raise ValueError("请至少选择 1 道错题进行综合复盘。")

    selected = mistakes[:20]
    subjects = sorted({m.get("subject", "") for m in selected if m.get("subject")})
    grades = sorted({get_grade_config(m.get("grade_id", "grade_7"))["name"] for m in selected})
    question = (user_question or "").strip() or "请帮我总结这些错题的共性失分原因、高频薄弱知识点，并给出下一步最省力的复习建议。"

    digest_lines: list[str] = []
    for idx, m in enumerate(selected, start=1):
        kps = "、".join((m.get("knowledge_points") or [])[:4])
        digest_lines.append(
            f"[{idx}] {m.get('subject', '')} | {m.get('mastery_status', '')} | 错{m.get('repeat_count', 1)}次 | {m.get('error_type', '')} | 考点:{kps}\n"
            f"题:{(m.get('question_text') or '')[:160]} / 错解:{(m.get('student_answer') or '无')[:70]} / 正解:{(m.get('correct_answer') or '')[:80]}\n"
            f"因:{(m.get('error_analysis') or '')[:110]}"
        )

    system_prompt = (
        "你是一位熟悉上海初高中全科教研与学习诊断的资深学科顾问。"
        "现在家长/学生挑选了一批历史错题，请你站在宏观角度进行综合复盘（Review），"
        "挖掘跨题目的共性思维盲区、串联关联知识点，并直接、务实地回答用户提出的专项问题。"
        "要求内容精炼直击要点，字符串内请使用纯文本与中文标点（如【】、序号分点），不要包含 ** 或 # 等 Markdown 符号。只返回合法 JSON。"
    )
    user_prompt = f"""【范围】年级：{'、'.join(grades)} ｜ 学科：{'、'.join(subjects)} ｜ 共 {len(selected)} 题
【用户问题】{question}

【错题摘要】
{chr(10).join(digest_lines)}

请严格输出精炼 JSON：
{{
  "title": "1句话概括本次 Review 主题",
  "summary": "整体学情诊断摘要（80-150字）",
  "common_patterns": ["共性问题1（标出涉及题号）", "共性问题2"],
  "knowledge_links": ["关联考点/易混点串联1", "关联考点2"],
  "answer_to_question": "针对【用户问题】的直接、分点解答",
  "action_plan": ["复习行动建议1", "建议2", "建议3"]
}}"""

    raw = chat_completion(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_rel_paths=None,
        temperature=0.25,
        timeout=90,
        prefer_fast=bool(fast_mode and not deep_thinking),
        disable_thinking=not deep_thinking,
    )
    parsed = extract_json_from_text(raw)
    if not isinstance(parsed, dict) or not parsed.get("summary"):
        raise ValueError("大模型未返回有效的综合复盘报告，请重试。")
    return {
        "title": str(parsed.get("title", "历史错题综合 Review 报告")).strip(),
        "summary": str(parsed.get("summary", "")).strip(),
        "common_patterns": [str(x).strip() for x in (parsed.get("common_patterns") or []) if str(x).strip()],
        "knowledge_links": [str(x).strip() for x in (parsed.get("knowledge_links") or []) if str(x).strip()],
        "answer_to_question": str(parsed.get("answer_to_question", "")).strip(),
        "action_plan": [str(x).strip() for x in (parsed.get("action_plan") or []) if str(x).strip()],
    }
