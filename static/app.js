const state = {
  grades: [],
  currentGrade: "grade_7",
  llmPresets: {},
  llmConfig: {},
  stats: {},
  selectedFiles: [],
  uploadResults: [],
  kbGrade: "grade_7",
  kbSubject: "全部",
  kbStatus: "全部",
  kbDateRange: "all",
  kbStartDate: "",
  kbEndDate: "",
  kbKeyword: "",
  kbSubtab: "mistakes",
  recentSubjectFilter: "全部",
  selectedRecentDocIds: [],
  selectedMistakeIds: [],
  mistakes: [],
  documents: [],
  timeline: [],
  reviews: [],
  trash: { documents: [], mistakes: [], reviews: [], total_count: 0, retention_days: 5 },
  activeReviewId: null,
  activeReviewMistakes: [],
  practices: [],
  activePracticeId: null,
  lastOriginMistakeId: null,
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatRichText(str) {
  let s = String(str ?? "");
  // 将常见简单 LaTeX 公式转换成易读 Unicode 表达
  s = s.replace(/\$([^$\n]{1,120})\$/g, (_, inner) =>
    inner
      .replace(/\\pm/g, "±")
      .replace(/\\times/g, "×")
      .replace(/\\div/g, "÷")
      .replace(/\\leq/g, "≤")
      .replace(/\\geq/g, "≥")
      .replace(/\\neq/g, "≠")
      .replace(/\\parallel/g, "∥")
      .replace(/\\perp/g, "⊥")
      .replace(/\\angle/g, "∠")
      .replace(/\\triangle/g, "△")
      .replace(/\^2/g, "²")
      .replace(/\^3/g, "³")
      .trim()
  );
  let escaped = escapeHtml(s);
  // 渲染 **加粗** 与 `代码`
  escaped = escaped.replace(/\*\*\s*([^*\n]+?)\s*\*\*/g, "<strong>$1</strong>");
  escaped = escaped.replace(/`([^`\n]+?)`/g, "<code>$1</code>");
  // 清理残留孤立的 ** 或 ### 标记
  escaped = escaped.replace(/\*\*/g, "").replace(/^#{1,4}\s+/gm, "");
  // 换行保留
  return escaped.replace(/\r?\n/g, "<br/>");
}

function showToast(msg, duration = 2600) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), duration);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || `请求失败 (${res.status})`);
    err.code = data.code;
    err.status = res.status;
    throw err;
  }
  return data;
}

function getGradeObj(gradeId) {
  return state.grades.find((g) => g.id === gradeId) || state.grades[1] || state.grades[0];
}

function renderGradeSelectors() {
  const globalSel = $("globalGradeSelect");
  const uploadSel = $("uploadGradeSelect");
  const kbSel = $("kbGradeFilter");

  const juniorGrades = state.grades.filter((g) => g.stage !== "高中");
  const seniorGrades = state.grades.filter((g) => g.stage === "高中");
  const buildOpts = (list) =>
    list.map((g) => `<option value="${g.id}">${escapeHtml(g.name)}</option>`).join("");

  const optsHtml = `
    <optgroup label="上海初中（五四制）">${buildOpts(juniorGrades)}</optgroup>
    <optgroup label="上海高中（3+3新高考）">${buildOpts(seniorGrades)}</optgroup>
  `;

  globalSel.innerHTML = optsHtml;
  globalSel.value = state.currentGrade;

  uploadSel.innerHTML = optsHtml;
  uploadSel.value = state.currentGrade;

  kbSel.innerHTML = `<option value="all">全部年级总库（跨学段复习）</option>` + optsHtml;
  kbSel.value = state.kbGrade;

  updateGradeBadge();
  renderUploadSubjectOptions();
}

function updateGradeBadge() {
  const g = getGradeObj(state.currentGrade);
  if (!g) return;
  const subjects = g.subjects.map((s) => (s.is_new ? `${s.name}(新)` : s.name)).join(" · ");
  $("gradeHintBadge").textContent = `${g.stage || "初中"} · 已启用 ${g.subjects.length} 科：${subjects}`;
}

function renderUploadSubjectOptions() {
  const gid = $("uploadGradeSelect").value || state.currentGrade;
  const g = getGradeObj(gid);
  const sel = $("uploadSubjectSelect");
  const opts = [`<option value="">自动识别科目（推荐：先判科再归档）</option>`];
  if (g) {
    for (const s of g.subjects) {
      opts.push(`<option value="${escapeHtml(s.name)}">手动指定：${escapeHtml(s.name)}</option>`);
    }
  }
  sel.innerHTML = opts.join("");
}

function renderLlmStatus() {
  const dot = $("llmStatusDot");
  if (state.llmConfig.llm_ready) {
    dot.className = "status-dot online";
  } else {
    dot.className = "status-dot offline";
  }
}

async function bootstrap() {
  const data = await apiFetch("/api/bootstrap");
  state.grades = data.grades;
  state.currentGrade = data.current_grade;
  state.kbGrade = data.current_grade;
  state.llmPresets = data.llm_presets;
  state.llmConfig = data.llm_config;
  state.stats = data.stats;

  renderGradeSelectors();
  renderLlmStatus();
  populateSettingsModal();
  await refreshKnowledgeBase();
  await refreshPractices();
}

// ---------- Navigation ----------
document.querySelectorAll(".nav-tab").forEach((btn) => {
  btn.addEventListener("click", () => switchMainTab(btn.dataset.tab));
});

function switchMainTab(tabName) {
  document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
  if (tabName === "kb") refreshKnowledgeBase();
  if (tabName === "practice") refreshPractices();
}

// ---------- Global Grade Switch ----------
$("globalGradeSelect").addEventListener("change", async (e) => {
  const gradeId = e.target.value;
  const data = await apiFetch("/api/settings/grade", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ grade_id: gradeId }),
  });
  state.currentGrade = data.current_grade;
  state.kbGrade = data.current_grade;
  state.kbSubject = "全部";
  renderGradeSelectors();
  await refreshKnowledgeBase();
  await refreshPractices();

  const newSubjects = (data.grade?.subjects || []).filter((s) => s.is_new).map((s) => s.name);
  if (newSubjects.length) {
    showToast(`已切换至 ${data.grade.name}，自动解锁新学科：${newSubjects.join("、")}！`, 3600);
  } else {
    showToast(`已切换至 ${data.grade.name}，后续上传将按该年级学科分类`);
  }
});

$("uploadGradeSelect").addEventListener("change", renderUploadSubjectOptions);

// ---------- Upload & Drag-Drop ----------
const dropZone = $("dropZone");
const fileInput = $("fileInput");

dropZone.addEventListener("click", () => fileInput.click());
dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("dragover");
});
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("dragover");
  setSelectedFiles(Array.from(e.dataTransfer.files || []));
});

fileInput.addEventListener("change", (e) => {
  setSelectedFiles(Array.from(e.target.files || []));
});

function setSelectedFiles(files) {
  state.selectedFiles = files;
  const box = $("selectedFilesPreview");
  const submitBtn = $("btnUploadSubmit");
  if (!files.length) {
    box.classList.add("hidden");
    submitBtn.disabled = true;
    return;
  }
  box.classList.remove("hidden");
  box.innerHTML = files
    .map(
      (f) =>
        `<div class="selected-file-item"><span>📎 ${escapeHtml(f.name)}</span><span class="muted-text">${(f.size / 1024).toFixed(1)} KB</span></div>`
    )
    .join("");
  submitBtn.disabled = false;
}

$("btnUploadSubmit").addEventListener("click", async () => {
  if (!state.selectedFiles.length) return;
  const btn = $("btnUploadSubmit");
  btn.disabled = true;
  btn.textContent = "正在解析文件、入知识库并智能判科...";
  $("workspaceBadge").textContent = "处理中...";

  try {
    const fd = new FormData();
    for (const f of state.selectedFiles) {
      fd.append("file", f);
    }
    fd.append("grade_id", $("uploadGradeSelect").value);
    fd.append("subject", $("uploadSubjectSelect").value);
    fd.append("notes", $("uploadNotes").value);

    const res = await apiFetch("/api/documents/upload", { method: "POST", body: fd });
    state.uploadResults = res.items.map((item) => ({ ...item, mistakes: [] }));
    renderUploadWorkspace();
    $("workspaceBadge").textContent = `已入库 ${res.items.length} 份资料`;
    showToast("文件已存入知识库并完成科目识别！");
    setSelectedFiles([]);
    fileInput.value = "";
  } catch (err) {
    showToast(err.message, 3800);
    $("workspaceBadge").textContent = "上传失败";
  } finally {
    btn.disabled = state.selectedFiles.length === 0;
    btn.textContent = "上传入知识库并自动识别科目";
  }
});

function renderUploadWorkspace() {
  const container = $("uploadWorkspace");
  const navBar = $("workspaceNavBar");
  if (!state.uploadResults.length) {
    if (navBar) navBar.classList.add("hidden");
    container.className = "workspace-empty";
    container.innerHTML = `
      <div class="empty-illustration">🎯</div>
      <p>上传一份错题图片、PDF 试卷或 Word 文档后，这里将立刻显示：</p>
      <ul>
        <li>科目智能判定结果（支持人工一键改判）</li>
        <li>本地 OCR 提取内容与原图预览</li>
        <li>AI 错题拆解、错因诊断与知识点讲解</li>
        <li>一键针对性出巩固练习题</li>
      </ul>
      <div id="recentHistoryBox" class="recent-history-box hidden"></div>
    `;
    $("workspaceBadge").textContent = "等待上传资料";
    renderRecentHistoryBox();
    return;
  }
  if (navBar) navBar.classList.remove("hidden");
  container.className = "";
  container.innerHTML = state.uploadResults
    .map((entry, idx) => {
      const doc = entry.document;
      const cls = entry.classification || {};
      const gradeObj = getGradeObj(doc.grade_id);
      const subjects = gradeObj ? gradeObj.subjects : [];
      const confPct = Math.round((cls.confidence || doc.subject_confidence || 0) * 100);
      const imagesHtml = (doc.render_images || [])
        .map((rel) => `<img class="preview-thumb" src="/files/${encodeURI(rel)}" alt="资料预览" onclick="window.open('/files/${encodeURI(rel)}', '_blank')" />`)
        .join("");

      const chipsHtml = subjects
        .map(
          (s) =>
            `<button class="subject-chip ${s.name === doc.confirmed_subject ? "active" : ""}" onclick="confirmDocSubject('${doc.id}', '${escapeHtml(s.name)}', ${idx})">${escapeHtml(s.name)}</button>`
        )
        .join("");

      const warningsHtml = (entry.warnings || [])
        .map((w) => `<div class="alert alert-err">${escapeHtml(w)}</div>`)
        .join("");

      const mistakesHtml = (entry.mistakes || []).length
        ? `<div style="margin-top:14px;"><h4>已提取并讲解错题（${entry.mistakes.length} 道）</h4><div class="mistakes-grid">${entry.mistakes
            .map((m) => renderMistakeCardHtml(m, true))
            .join("")}</div></div>`
        : "";

      return `
        <div class="doc-result-box" id="doc-box-${doc.id}">
          <div class="doc-result-head">
            <div>
              <strong>📄 ${escapeHtml(doc.original_filename)}</strong>
              <div class="muted-text">归属：${escapeHtml(gradeObj?.name || doc.grade_id)} · 已入知识库 (${doc.id})</div>
            </div>
            <span class="tag tag-green">${doc.status === "analyzed" ? "已完成错题精讲" : "已入库并判科"}</span>
          </div>

          ${warningsHtml}

          <div class="classify-banner">
            <div class="classify-row">
              <div>
                <strong>第一步 · 智能判科结果：</strong>
                <span class="tag tag-blue" style="font-size:14px;">${escapeHtml(doc.confirmed_subject || doc.detected_subject)}</span>
                <span class="muted-text">置信度 ${confPct}% · ${escapeHtml(doc.subject_reason || cls.reason || "")}</span>
              </div>
              <button class="btn btn-primary" id="btn-analyze-${doc.id}" onclick="analyzeDoc('${doc.id}', ${idx})">
                ${doc.status === "analyzed" ? "重新 AI 错题分析与讲解" : "开始 AI 错题分析与知识点讲解"}
              </button>
            </div>
            <div class="subject-chip-group">
              <span class="muted-text" style="line-height:26px;">快速改判科目：</span>
              ${chipsHtml}
            </div>
          </div>

          ${imagesHtml ? `<div class="preview-strip">${imagesHtml}</div>` : ""}

          <details class="ocr-details">
            <summary>查看提取到的文本 / OCR 内容（${(doc.extracted_text || "").length} 字）</summary>
            <pre class="ocr-box">${escapeHtml(doc.extracted_text || "（未提取到纯文本，将直接使用高清图像送入视觉模型分析）")}</pre>
          </details>

          ${mistakesHtml}
        </div>
      `;
    })
    .join("");
}

window.confirmDocSubject = async function (docId, subjectName, entryIdx) {
  const res = await apiFetch(`/api/documents/${docId}/confirm-subject`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ subject: subjectName }),
  });
  state.uploadResults[entryIdx].document = res.document;
  renderUploadWorkspace();
  showToast(`科目已确认为：${subjectName}`);
};

window.analyzeDoc = async function (docId, entryIdx) {
  const btn = $(`btn-analyze-${docId}`);
  const oldText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "AI 正在拆解错题并撰写知识点讲解...";

  try {
    const doc = state.uploadResults[entryIdx].document;
    const res = await apiFetch(`/api/documents/${docId}/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        grade_id: doc.grade_id,
        subject: doc.confirmed_subject,
        notes: doc.notes || "",
      }),
    });
    state.uploadResults[entryIdx].document = res.document;
    state.uploadResults[entryIdx].mistakes = res.mistakes;
    renderUploadWorkspace();
    showToast(`分析完成！共入库 ${res.mistakes.length} 道错题讲解`);
  } catch (err) {
    showToast(err.message, 4200);
    if (err.code === "LLM_NOT_CONFIGURED") {
      openModal("settingsModal");
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = oldText;
    }
  }
};

// ---------- Mistake Card Renderer ----------
function statusTagClass(status) {
  if (status === "已掌握") return "tag-green";
  if (status === "练习中") return "tag-amber";
  return "tag-red";
}

function renderMistakeCardHtml(m, compact = false) {
  const kps = (m.knowledge_points || [])
    .map((k) => `<span class="tag tag-blue">${escapeHtml(k)}</span>`)
    .join(" ");
  const gradeObj = getGradeObj(m.grade_id);
  const sourceLabel = m.source === "zhwhxx" ? `智慧文化${m.sub_category ? " · " + m.sub_category : ""}` : (m.sub_category || "");
  const isChecked = state.selectedMistakeIds.includes(m.id);
  return `
    <article class="mistake-card">
      <div class="mistake-card-top">
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          ${
            !compact
              ? `<input type="checkbox" class="mistake-select-check" ${isChecked ? "checked" : ""} onchange="toggleMistakeSelect('${m.id}', this.checked)" title="勾选此题用于 AI 共性整理与 Review" />`
              : ""
          }
          <span class="tag">${escapeHtml(gradeObj?.short_name || m.grade_id)}</span>
          <span class="tag tag-blue">${escapeHtml(m.subject)}</span>
          ${sourceLabel ? `<span class="tag tag-amber">${escapeHtml(sourceLabel)}</span>` : ""}
          <span class="tag">${escapeHtml(m.error_type || "错题诊断")}</span>
          ${(m.repeat_count || 1) > 1 ? `<span class="tag tag-red">错 ${m.repeat_count} 次</span>` : ""}
        </div>
        <span class="tag ${statusTagClass(m.mastery_status)}">${escapeHtml(m.mastery_status)}</span>
      </div>

      <div class="mistake-stem">${escapeHtml(m.question_text)}</div>

      <div class="answer-pair">
        <div class="answer-wrong"><strong>原错解：</strong>${escapeHtml(m.student_answer || "未标明")}</div>
        <div class="answer-right"><strong>正解：</strong>${escapeHtml(m.correct_answer || "见讲解")}</div>
      </div>

      <div class="explain-block">
        <div><strong>错因分析：</strong>${formatRichText(m.error_analysis)}</div>
        ${compact ? `<div style="margin-top:6px;"><strong>知识点讲解：</strong>${formatRichText(m.knowledge_explanation)}</div>` : ""}
      </div>

      ${m.key_reminder ? `<div class="reminder-pill">💡 <strong>防错口诀：</strong>${formatRichText(m.key_reminder)}</div>` : ""}

      <div style="display:flex;gap:6px;flex-wrap:wrap;">${kps}</div>

      <div class="mistake-card-actions">
        <button class="btn btn-primary btn-sm" onclick="generatePractice('${m.id}', this)">出巩固练习题</button>
        ${
          m.source === "zhwhxx"
            ? `<button class="btn btn-outline btn-sm" onclick="enrichMistake('${m.id}', this)">AI 深度精讲</button>`
            : ""
        }
        <button class="btn btn-outline btn-sm" onclick="openMistakeDetail('${m.id}')">详情 / 原图 / 精讲</button>
        ${
          m.mastery_status !== "已掌握"
            ? `<button class="btn btn-ghost btn-sm" onclick="toggleMistakeStatus('${m.id}', '已掌握')">标为已掌握</button>`
            : `<button class="btn btn-ghost btn-sm" onclick="toggleMistakeStatus('${m.id}', '待巩固')">重设为待巩固</button>`
        }
        ${!compact ? `<button class="btn btn-danger-outline btn-sm" onclick="removeMistake('${m.id}')">删除</button>` : ""}
      </div>
    </article>
  `;
}

// ---------- Knowledge Base & History ----------
function _buildDateQs() {
  const parts = [`date_range=${encodeURIComponent(state.kbDateRange)}`];
  if (state.kbStartDate) parts.push(`start_date=${encodeURIComponent(state.kbStartDate)}`);
  if (state.kbEndDate) parts.push(`end_date=${encodeURIComponent(state.kbEndDate)}`);
  return parts.join("&");
}

async function refreshKnowledgeBase() {
  const gradeId = state.kbGrade || state.currentGrade;
  const qsBase = `grade_id=${encodeURIComponent(gradeId)}&subject=${encodeURIComponent(state.kbSubject)}&${_buildDateQs()}`;
  const [statsRes, mistakesRes, docsRes, tlRes, revRes, trashRes] = await Promise.all([
    apiFetch(`/api/stats?grade_id=${encodeURIComponent(gradeId)}`),
    apiFetch(
      `/api/mistakes?${qsBase}&mastery_status=${encodeURIComponent(state.kbStatus)}&keyword=${encodeURIComponent(state.kbKeyword)}`
    ),
    apiFetch(`/api/documents?${qsBase}`),
    apiFetch(`/api/history/timeline?${qsBase}&keyword=${encodeURIComponent(state.kbKeyword)}`),
    apiFetch(`/api/history/reviews?limit=20`),
    apiFetch(`/api/trash`),
  ]);

  state.stats = statsRes.stats;
  state.mistakes = mistakesRes.mistakes;
  state.documents = docsRes.documents;
  state.timeline = tlRes.timeline || [];
  state.reviews = revRes.reviews || [];
  state.trash = trashRes || { documents: [], mistakes: [], reviews: [], total_count: 0, retention_days: 5 };

  updateTrashBadges();
  renderKbStats();
  renderKbSubjects();
  renderKbLists();
  renderSelectionToolbar();
  renderRecentHistoryBox();
}

function updateTrashBadges() {
  const cnt = state.trash?.total_count || 0;
  const topBtn = $("btnOpenTrash");
  if (topBtn) topBtn.textContent = `🗑️ 回收站 (${cnt})`;
  const subBtn = document.querySelector('.subtab-btn[data-subtab="trash"]');
  if (subBtn) subBtn.textContent = `🗑️ 回收站 (${cnt})`;
}

window.openTrashTab = function () {
  state.kbSubtab = "trash";
  document.querySelectorAll(".subtab-btn").forEach((b) => b.classList.toggle("active", b.dataset.subtab === "trash"));
  switchMainTab("kb");
};

$("btnOpenTrash")?.addEventListener("click", openTrashTab);

window.resetUploadWorkspace = function () {
  state.uploadResults = [];
  renderUploadWorkspace();
};

window.returnToHistoryTimeline = function () {
  state.kbSubtab = "timeline";
  document.querySelectorAll(".subtab-btn").forEach((b) => b.classList.toggle("active", b.dataset.subtab === "timeline"));
  switchMainTab("kb");
};

window.setRecentSubjectFilter = function (subj) {
  state.recentSubjectFilter = subj;
  renderRecentHistoryBox();
};

window.toggleRecentDocSelect = function (docId, checked) {
  const set = new Set(state.selectedRecentDocIds);
  if (checked) set.add(docId);
  else set.delete(docId);
  state.selectedRecentDocIds = Array.from(set);
  renderRecentHistoryBox();
};

window.toggleSelectAllRecent = function (docIds, checked) {
  const set = new Set(state.selectedRecentDocIds);
  for (const id of docIds) {
    if (checked) set.add(id);
    else set.delete(id);
  }
  state.selectedRecentDocIds = Array.from(set);
  renderRecentHistoryBox();
};

window.deleteSingleRecentDoc = async function (docId, title) {
  if (!confirm(`确定将「${title}」及其拆解出的错题移入回收站吗？（保留 5 天，到期自动彻底删除）`)) return;
  await apiFetch(`/api/documents/${docId}`, { method: "DELETE" });
  state.selectedRecentDocIds = state.selectedRecentDocIds.filter((x) => x !== docId);
  showToast("已移入回收站（保留 5 天，可在回收站还原）");
  await refreshKnowledgeBase();
};

window.deleteSelectedRecentDocs = async function () {
  const ids = state.selectedRecentDocIds;
  if (!ids.length) return;
  if (!confirm(`确定将已勾选的 ${ids.length} 条分析记录移入回收站吗？（保留 5 天，5 天内可随时还原）`)) return;
  const res = await apiFetch("/api/documents/batch-delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ document_ids: ids }),
  });
  state.selectedRecentDocIds = [];
  showToast(`已将 ${res.deleted || ids.length} 条记录移入回收站（保留 5 天）`);
  await refreshKnowledgeBase();
};

function renderRecentHistoryBox() {
  const box = $("recentHistoryBox");
  if (!box) return;
  const allItems = state.timeline || [];
  if (!allItems.length) {
    box.classList.add("hidden");
    return;
  }
  const existingDocIds = new Set(allItems.map((e) => e.document.id));
  state.selectedRecentDocIds = state.selectedRecentDocIds.filter((id) => existingDocIds.has(id));

  const subjSet = Array.from(
    new Set(allItems.map((e) => e.document.confirmed_subject || e.document.detected_subject || "未分类"))
  );
  const activeSubj = subjSet.includes(state.recentSubjectFilter) ? state.recentSubjectFilter : "全部";
  const filtered = allItems
    .filter((e) => activeSubj === "全部" || (e.document.confirmed_subject || e.document.detected_subject || "未分类") === activeSubj)
    .slice(0, 10);

  const visibleIds = filtered.map((e) => e.document.id);
  const allVisibleChecked = visibleIds.length > 0 && visibleIds.every((id) => state.selectedRecentDocIds.includes(id));
  const selectedCnt = state.selectedRecentDocIds.length;

  const filterChips = [
    `<button type="button" class="subject-chip ${activeSubj === "全部" ? "active" : ""}" onclick="setRecentSubjectFilter('全部')">全部</button>`,
    ...subjSet.map(
      (s) =>
        `<button type="button" class="subject-chip ${activeSubj === s ? "active" : ""}" onclick="setRecentSubjectFilter('${escapeHtml(s)}')">${escapeHtml(s)}</button>`
    ),
  ].join("");

  box.classList.remove("hidden");
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
      <h4 style="margin:0;">最近分析历史（刷新不丢失，点击回看）</h4>
      <button type="button" class="btn btn-ghost btn-sm" onclick="returnToHistoryTimeline()">进入完整时间线与共性 Review →</button>
    </div>
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
      <div class="subject-chip-group" style="margin-top:0;">${filterChips}</div>
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
        <label style="display:inline-flex;align-items:center;gap:4px;font-size:12px;cursor:pointer;">
          <input type="checkbox" class="mistake-select-check" ${allVisibleChecked ? "checked" : ""} onchange='toggleSelectAllRecent(${JSON.stringify(visibleIds)}, this.checked)' />
          全选当前(${visibleIds.length})
        </label>
        ${selectedCnt > 0 ? `<button type="button" class="btn btn-ghost btn-sm" onclick='toggleSelectAllRecent(${JSON.stringify(state.selectedRecentDocIds)}, false)'>清空</button>` : ""}
        <button type="button" class="btn btn-danger-outline btn-sm" ${selectedCnt === 0 ? "disabled" : ""} onclick="deleteSelectedRecentDocs()">批量删除 (${selectedCnt})</button>
      </div>
    </div>
    ${filtered
      .map((entry) => {
        const d = entry.document;
        const g = getGradeObj(d.grade_id);
        const isChecked = state.selectedRecentDocIds.includes(d.id);
        return `
          <div class="recent-history-item">
            <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1;">
              <input type="checkbox" class="mistake-select-check" ${isChecked ? "checked" : ""} onchange="toggleRecentDocSelect('${d.id}', this.checked)" title="勾选此条记录以便批量删除" />
              <div style="min-width:0;flex:1;">
                <strong style="word-break:break-all;">📄 ${escapeHtml(d.original_filename)}</strong>
                <div class="muted-text" style="font-size:12px;">
                  ${escapeHtml(g?.short_name || d.grade_id)} · ${escapeHtml(d.confirmed_subject || d.detected_subject || "未分类")} · ${escapeHtml(entry.activity_at || d.created_at)} · 共 ${entry.counts?.total || 0} 道错题
                </div>
              </div>
            </div>
            <div style="display:flex;gap:6px;flex-shrink:0;">
              <button type="button" class="btn btn-outline btn-sm" onclick="loadDocIntoWorkspace('${d.id}')">回看详情</button>
              <button type="button" class="btn btn-danger-outline btn-sm" onclick="deleteSingleRecentDoc('${d.id}', '${escapeHtml(d.original_filename)}')">删除</button>
            </div>
          </div>
        `;
      })
      .join("")}
  `;
}

window.loadDocIntoWorkspace = async function (docId) {
  const res = await apiFetch(`/api/documents/${docId}`);
  const doc = res.document;
  const mistakes = res.mistakes || [];
  state.uploadResults = [
    {
      document: doc,
      classification: {
        subject: doc.confirmed_subject || doc.detected_subject,
        confidence: doc.subject_confidence || 1.0,
        reason: doc.subject_reason || "",
      },
      warnings: [],
      mistakes,
    },
  ];
  renderUploadWorkspace();
  $("workspaceBadge").textContent = `历史回看：${mistakes.length} 道错题`;
  switchMainTab("upload");
  showToast(`已载入「${doc.original_filename}」的分析记录，顶部可随时返回最初列表`);
};

function renderKbStats() {
  const st = state.stats;
  const bySt = st.by_status || {};
  $("kbStatsGrid").innerHTML = `
    <div class="stat-box"><div class="stat-label">已入库原始资料</div><div class="stat-value">${st.document_count || 0}</div></div>
    <div class="stat-box"><div class="stat-label">累计分析错题</div><div class="stat-value">${st.mistake_count || 0}</div></div>
    <div class="stat-box"><div class="stat-label">待巩固 / 练习中</div><div class="stat-value" style="color:var(--warning);">${(bySt["待巩固"] || 0) + (bySt["练习中"] || 0)}</div></div>
    <div class="stat-box"><div class="stat-label">已攻克掌握</div><div class="stat-value" style="color:var(--success);">${bySt["已掌握"] || 0}</div></div>
  `;
}

function renderKbSubjects() {
  const gradeId = state.kbGrade;
  let subjectList = [];
  if (gradeId === "all") {
    const map = new Map();
    for (const g of state.grades) {
      for (const s of g.subjects) {
        if (!map.has(s.name)) map.set(s.name, s);
      }
    }
    subjectList = Array.from(map.values());
    $("kbSubjectMetaHint").textContent = "显示全部初中年级学科合并视图";
  } else {
    const g = getGradeObj(gradeId);
    subjectList = g ? g.subjects : [];
    $("kbSubjectMetaHint").textContent = g ? g.description : "";
  }

  const bySubj = state.stats.by_subject || {};
  const totalCount = state.stats.mistake_count || 0;

  const pills = [
    `<button class="subject-pill ${state.kbSubject === "全部" ? "active" : ""}" onclick="selectKbSubject('全部')">全部学科 (${totalCount})</button>`,
    ...subjectList.map((s) => {
      const cnt = bySubj[s.name]?.total || 0;
      return `
        <button class="subject-pill ${state.kbSubject === s.name ? "active" : ""}" onclick="selectKbSubject('${escapeHtml(s.name)}')">
          <span>${escapeHtml(s.name)} (${cnt})</span>
          ${s.is_new ? `<span class="pill-new">新增</span>` : ""}
        </button>
      `;
    }),
  ];
  $("kbSubjectPills").innerHTML = pills.join("");

  const kps = state.stats.top_knowledge_points || [];
  const bar = $("kbWeaknessBar");
  if (kps.length) {
    bar.classList.remove("hidden");
    bar.innerHTML =
      `<span class="muted-text">高频薄弱知识点：</span>` +
      kps.map((k) => `<button class="subject-chip" onclick="filterByKeyword('${escapeHtml(k.name)}')">${escapeHtml(k.name)} (${k.count})</button>`).join("");
  } else {
    bar.classList.add("hidden");
  }
}

window.selectKbSubject = function (subj) {
  state.kbSubject = subj;
  refreshKnowledgeBase();
};

window.filterByKeyword = function (kw) {
  state.kbKeyword = kw;
  $("kbSearchInput").value = kw;
  refreshKnowledgeBase();
};

function _dateBucketLabel(tsStr) {
  if (!tsStr) return "更早记录";
  const d = new Date(tsStr.replace(" ", "T"));
  if (Number.isNaN(d.getTime())) return "更早记录";
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const diffDays = (todayStart - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000;
  if (diffDays <= 0) return "今天";
  if (diffDays < 7) return "最近 7 天";
  return "更早记录";
}

function renderSelectionToolbar() {
  const cnt = state.selectedMistakeIds.length;
  const badge = $("selectedCountBadge");
  const clearBtn = $("btnClearSelection");
  const reviewBtn = $("btnOpenBatchReview");
  const delBtn = $("btnBatchDeleteMistakes");
  if (badge) badge.textContent = `已勾选 ${cnt} 题`;
  if (clearBtn) clearBtn.classList.toggle("hidden", cnt === 0);
  if (reviewBtn) reviewBtn.disabled = cnt === 0;
  if (delBtn) delBtn.disabled = cnt === 0;
}

window.toggleMistakeSelect = function (mistakeId, checked) {
  const set = new Set(state.selectedMistakeIds);
  if (checked) set.add(mistakeId);
  else set.delete(mistakeId);
  state.selectedMistakeIds = Array.from(set);
  renderSelectionToolbar();
};

window.toggleBatchSelect = function (mistakeIds, checked) {
  const set = new Set(state.selectedMistakeIds);
  for (const id of mistakeIds) {
    if (checked) set.add(id);
    else set.delete(id);
  }
  state.selectedMistakeIds = Array.from(set);
  renderSelectionToolbar();
  renderKbLists();
};

function renderTimelineList() {
  const tList = $("kbTimelineList");
  if (!tList) return;
  if (!state.timeline.length) {
    tList.innerHTML = `<div class="card workspace-empty"><p>当前筛选条件下暂无分析历史记录。</p></div>`;
    return;
  }

  // 统计当前时间线各学科分布，便于一键筛选（如只看语文）
  const subjCounts = {};
  for (const entry of state.timeline) {
    const s = entry.document.confirmed_subject || entry.document.detected_subject || "未分类";
    subjCounts[s] = (subjCounts[s] || 0) + (entry.counts?.total || 0);
  }
  const subjFilterBar = `
    <div class="card" style="padding:12px 16px;">
      <div class="subject-chip-group" style="margin-top:0;align-items:center;">
        <span class="muted-text" style="font-size:13px;">时间线按学科归类：</span>
        <button type="button" class="subject-chip ${state.kbSubject === "全部" ? "active" : ""}" onclick="selectKbSubject('全部')">全部学科</button>
        ${Object.entries(subjCounts)
          .map(
            ([s, cnt]) =>
              `<button type="button" class="subject-chip ${state.kbSubject === s ? "active" : ""}" onclick="selectKbSubject('${escapeHtml(s)}')">${escapeHtml(s)} (${cnt}题)</button>`
          )
          .join("")}
      </div>
    </div>
  `;

  const groups = { 今天: [], "最近 7 天": [], 更早记录: [] };
  for (const entry of state.timeline) {
    const label = _dateBucketLabel(entry.activity_at);
    groups[label].push(entry);
  }
  const htmlParts = [subjFilterBar];
  for (const groupName of ["今天", "最近 7 天", "更早记录"]) {
    const entries = groups[groupName];
    if (!entries.length) continue;
    htmlParts.push(`<div class="timeline-group"><h4 class="timeline-group-title">${groupName}（${entries.length} 份）</h4>`);
    for (const entry of entries) {
      const d = entry.document;
      const g = getGradeObj(d.grade_id);
      const cnt = entry.counts || {};
      const entryMistakeIds = (entry.mistakes || []).map((m) => m.id);
      const allBatchChecked =
        entryMistakeIds.length > 0 && entryMistakeIds.every((id) => state.selectedMistakeIds.includes(id));

      const imgs = (d.render_images || [])
        .slice(0, 3)
        .map((rel) => `<img class="preview-thumb" style="height:72px;" src="/files/${encodeURI(rel)}" onclick="window.open('/files/${encodeURI(rel)}','_blank')" />`)
        .join("");
      const mRows = (entry.mistakes || [])
        .map((m, i) => {
          const mChecked = state.selectedMistakeIds.includes(m.id);
          return `
            <div class="timeline-mistake-row">
              <input type="checkbox" class="mistake-select-check" ${mChecked ? "checked" : ""} onclick="event.stopPropagation()" onchange="toggleMistakeSelect('${m.id}', this.checked)" title="勾选加入共性 Review" />
              <div style="min-width:0;flex:1;cursor:pointer;" onclick="openMistakeDetail('${m.id}')">
                <span class="tag">${i + 1}</span>
                <span class="tag tag-blue">${escapeHtml(m.subject)}</span>
                <span class="tag">${escapeHtml(m.error_type || "错题")}</span>
                <span style="margin-left:6px;font-size:13px;">${escapeHtml((m.question_text || "").slice(0, 75))}${(m.question_text || "").length > 75 ? "..." : ""}</span>
              </div>
              <span class="tag ${statusTagClass(m.mastery_status)}" style="cursor:pointer;" onclick="openMistakeDetail('${m.id}')">${escapeHtml(m.mastery_status)}</span>
            </div>
          `;
        })
        .join("");

      htmlParts.push(`
        <div class="timeline-card">
          <div class="timeline-card-head">
            <div>
              <strong>📄 ${escapeHtml(d.original_filename)}</strong>
              <div class="muted-text" style="font-size:12px;">
                ${escapeHtml(g?.name || d.grade_id)} · ${escapeHtml(d.confirmed_subject || d.detected_subject || "未分类")} · 时间：${escapeHtml(entry.activity_at || d.created_at)}
              </div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              ${
                entryMistakeIds.length
                  ? `<label style="display:inline-flex;align-items:center;gap:4px;font-size:12px;cursor:pointer;"><input type="checkbox" class="mistake-select-check" ${allBatchChecked ? "checked" : ""} onchange='toggleBatchSelect(${JSON.stringify(entryMistakeIds)}, this.checked)' />勾选整批</label>`
                  : ""
              }
              <span class="tag tag-blue">错题 ${cnt.total || 0}</span>
              ${(cnt["待巩固"] || 0) > 0 ? `<span class="tag tag-red">待巩固 ${cnt["待巩固"]}</span>` : ""}
              ${(cnt["已掌握"] || 0) > 0 ? `<span class="tag tag-green">已掌握 ${cnt["已掌握"]}</span>` : ""}
              <button class="btn btn-outline btn-sm" onclick="loadDocIntoWorkspace('${d.id}')">工作区打开</button>
            </div>
          </div>
          ${imgs ? `<div class="preview-strip">${imgs}</div>` : ""}
          ${
            mRows
              ? `<div class="timeline-mistakes-list">${mRows}</div>`
              : `<div class="muted-text" style="margin-top:8px;font-size:12px;">尚未拆解错题 · <a href="javascript:void(0)" onclick="loadDocIntoWorkspace('${d.id}')">前往工作区分析</a></div>`
          }
        </div>
      `);
    }
    htmlParts.push(`</div>`);
  }
  tList.innerHTML = htmlParts.join("");
}

function renderReviewReportBodyHtml(reviewItem) {
  const rep = reviewItem.report || {};
  const pats = (rep.common_patterns || []).map((x) => `<li>${formatRichText(x)}</li>`).join("");
  const links = (rep.knowledge_links || []).map((x) => `<li>${formatRichText(x)}</li>`).join("");
  const actions = (rep.action_plan || []).map((x) => `<li>${formatRichText(x)}</li>`).join("");
  return `
    <div class="review-report-box">
      <div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:6px;">
          <span class="tag tag-blue">${escapeHtml(reviewItem.subject || "综合")}</span>
          <span class="tag">涵盖 ${(reviewItem.mistake_ids || []).length} 道错题</span>
          <span class="muted-text">${escapeHtml(reviewItem.created_at || "")}</span>
        </div>
        <h3 style="margin:0;">${formatRichText(rep.title || "历史错题综合 Review")}</h3>
        <p class="muted-text" style="margin:4px 0 0;">本次关注问题：${escapeHtml(reviewItem.user_question || "")}</p>
      </div>
      <div class="review-section">
        <h4>整体学情摘要</h4>
        <div>${formatRichText(rep.summary || "")}</div>
      </div>
      ${pats ? `<div class="review-section" style="border-left:3px solid var(--danger);"><h4>共性失分与思维盲区</h4><ul>${pats}</ul></div>` : ""}
      ${links ? `<div class="review-section" style="border-left:3px solid var(--primary);"><h4>关联考点与易混点串联</h4><ul>${links}</ul></div>` : ""}
      ${rep.answer_to_question ? `<div class="review-section" style="border-left:3px solid var(--success);"><h4>针对你所提问题的专项解答</h4><div>${formatRichText(rep.answer_to_question)}</div></div>` : ""}
      ${actions ? `<div class="review-section" style="border-left:3px solid var(--warning);"><h4>下一步可执行复习行动清单</h4><ol>${actions}</ol></div>` : ""}
    </div>
  `;
}

function _getFilteredReviews() {
  return (state.reviews || []).filter((rv) => {
    if (state.kbGrade && state.kbGrade !== "all" && rv.grade_id && rv.grade_id !== "all" && rv.grade_id !== state.kbGrade) {
      return false;
    }
    if (state.kbSubject && state.kbSubject !== "全部") {
      const subj = rv.subject || "";
      if (subj !== state.kbSubject && subj !== "跨学科综合") return false;
    }
    if (state.kbKeyword) {
      const kw = state.kbKeyword.trim().toLowerCase();
      const hay = `${rv.report?.title || ""} ${rv.report?.summary || ""} ${rv.user_question || ""} ${rv.subject || ""}`.toLowerCase();
      if (!hay.includes(kw)) return false;
    }
    return true;
  });
}

window.openReviewDetail = async function (reviewId) {
  state.activeReviewId = reviewId;
  state.activeReviewMistakes = [];
  renderReviewsList();
  try {
    const res = await apiFetch(`/api/history/reviews/${reviewId}`);
    if (state.activeReviewId === reviewId) {
      state.activeReviewMistakes = res.mistakes || [];
      renderReviewsList();
    }
  } catch (err) {
    showToast(err.message, 3200);
  }
};

window.backToReviewsList = function () {
  state.activeReviewId = null;
  state.activeReviewMistakes = [];
  renderReviewsList();
};

window.removeReviewReport = async function (reviewId, evt) {
  if (evt) evt.stopPropagation();
  if (!confirm("确定将这份综合 Review 报告移入回收站吗？（保留 5 天，到期自动彻底删除）")) return;
  await apiFetch(`/api/history/reviews/${reviewId}`, { method: "DELETE" });
  if (state.activeReviewId === reviewId) {
    state.activeReviewId = null;
    state.activeReviewMistakes = [];
  }
  showToast("已移入回收站（保留 5 天）");
  await refreshKnowledgeBase();
};

window.restoreTrashItem = async function (type, ids) {
  const idList = Array.isArray(ids) ? ids : [ids];
  const res = await apiFetch("/api/trash/restore", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ type, ids: idList }),
  });
  showToast(`已成功还原 ${res.restored || idList.length} 条记录！`);
  await refreshKnowledgeBase();
  await refreshPractices();
};

window.purgeTrashItem = async function (type, ids) {
  const idList = Array.isArray(ids) ? ids : [ids];
  if (!confirm("彻底删除后无法再恢复（含关联本地原图/附件），确定立即彻底删除吗？")) return;
  await apiFetch("/api/trash/purge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ type, ids: idList }),
  });
  showToast("已彻底删除");
  await refreshKnowledgeBase();
};

window.emptyTrash = async function () {
  const cnt = state.trash?.total_count || 0;
  if (!cnt) return;
  if (!confirm(`确定立即清空回收站全部 ${cnt} 条内容吗？清空后无法再恢复！`)) return;
  await apiFetch("/api/trash/purge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ type: "all" }),
  });
  showToast("回收站已清空");
  await refreshKnowledgeBase();
};

function renderTrashList() {
  const box = $("kbTrashList");
  if (!box) return;
  const tr = state.trash || { documents: [], mistakes: [], reviews: [], total_count: 0, retention_days: 5 };
  const docs = tr.documents || [];
  const msts = tr.mistakes || [];
  const revs = tr.reviews || [];

  const headerBar = `
    <div class="card" style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
      <div>
        <strong>🗑️ 回收站（共 ${tr.total_count || 0} 条）</strong>
        <div class="muted-text" style="font-size:13px;">删除的内容在此保留 <strong>${tr.retention_days || 5} 天</strong>，5 天内可随时一键还原；超过 5 天系统将自动彻底删除（含关联附件）。</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        ${docs.length ? `<button type="button" class="btn btn-outline btn-sm" onclick='restoreTrashItem("document", ${JSON.stringify(docs.map((d) => d.id))})'>全部还原资料</button>` : ""}
        ${tr.total_count ? `<button type="button" class="btn btn-danger-outline btn-sm" onclick="emptyTrash()">立即清空回收站</button>` : ""}
      </div>
    </div>
  `;

  if (!tr.total_count) {
    box.innerHTML =
      headerBar +
      `<div class="card workspace-empty"><p>回收站为空，当前没有待清理的记录。</p></div>`;
    return;
  }

  const sections = [headerBar];

  if (docs.length) {
    sections.push(`<div class="timeline-group"><h4 class="timeline-group-title">已删除的分析资料 / 整批记录（${docs.length} 份）</h4>`);
    for (const d of docs) {
      const g = getGradeObj(d.grade_id);
      sections.push(`
        <div class="review-summary-row" style="cursor:default;">
          <div class="review-summary-main">
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              <span class="tag">${escapeHtml(g?.short_name || d.grade_id)}</span>
              <span class="tag tag-blue">${escapeHtml(d.confirmed_subject || d.detected_subject || "未分类")}</span>
              <span class="tag">含 ${d.mistake_count || 0} 道错题</span>
              <span class="tag tag-amber">${escapeHtml(d.remaining_text || "5天内有效")}</span>
            </div>
            <div class="review-summary-title">📄 ${escapeHtml(d.original_filename)}</div>
            <div class="review-summary-snippet">删除时间：${escapeHtml(d.deleted_at || "")} ｜ 原创建时间：${escapeHtml(d.created_at || "")}</div>
          </div>
          <div style="display:flex;gap:8px;flex-shrink:0;">
            <button type="button" class="btn btn-primary btn-sm" onclick="restoreTrashItem('document', '${d.id}')">还原</button>
            <button type="button" class="btn btn-danger-outline btn-sm" onclick="purgeTrashItem('document', '${d.id}')">彻底删除</button>
          </div>
        </div>
      `);
    }
    sections.push(`</div>`);
  }

  if (msts.length) {
    sections.push(`<div class="timeline-group"><h4 class="timeline-group-title">单独删除的错题（${msts.length} 道）</h4>`);
    for (const m of msts) {
      const g = getGradeObj(m.grade_id);
      sections.push(`
        <div class="review-summary-row" style="cursor:default;">
          <div class="review-summary-main">
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              <span class="tag">${escapeHtml(g?.short_name || m.grade_id)}</span>
              <span class="tag tag-blue">${escapeHtml(m.subject)}</span>
              <span class="tag">${escapeHtml(m.error_type || "错题")}</span>
              <span class="tag tag-amber">${escapeHtml(m.remaining_text || "5天内有效")}</span>
            </div>
            <div class="review-summary-title" style="font-size:14px;">${escapeHtml((m.question_text || "").slice(0, 85))}${(m.question_text || "").length > 85 ? "..." : ""}</div>
            <div class="review-summary-snippet">删除时间：${escapeHtml(m.deleted_at || "")} ｜ 来源：${escapeHtml(m.original_filename || "")}</div>
          </div>
          <div style="display:flex;gap:8px;flex-shrink:0;">
            <button type="button" class="btn btn-primary btn-sm" onclick="restoreTrashItem('mistake', '${m.id}')">还原</button>
            <button type="button" class="btn btn-danger-outline btn-sm" onclick="purgeTrashItem('mistake', '${m.id}')">彻底删除</button>
          </div>
        </div>
      `);
    }
    sections.push(`</div>`);
  }

  if (revs.length) {
    sections.push(`<div class="timeline-group"><h4 class="timeline-group-title">已删除的综合 Review 报告（${revs.length} 份）</h4>`);
    for (const rv of revs) {
      sections.push(`
        <div class="review-summary-row" style="cursor:default;">
          <div class="review-summary-main">
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              <span class="tag tag-blue">${escapeHtml(rv.subject || "综合")}</span>
              <span class="tag">涵盖 ${(rv.mistake_ids || []).length} 道错题</span>
              <span class="tag tag-amber">${escapeHtml(rv.remaining_text || "5天内有效")}</span>
            </div>
            <div class="review-summary-title" style="font-size:14px;">${formatRichText(rv.report?.title || "综合 Review 报告")}</div>
            <div class="review-summary-snippet">删除时间：${escapeHtml(rv.deleted_at || "")} ｜ 关注问题：${escapeHtml(rv.user_question || "")}</div>
          </div>
          <div style="display:flex;gap:8px;flex-shrink:0;">
            <button type="button" class="btn btn-primary btn-sm" onclick="restoreTrashItem('review', '${rv.id}')">还原</button>
            <button type="button" class="btn btn-danger-outline btn-sm" onclick="purgeTrashItem('review', '${rv.id}')">彻底删除</button>
          </div>
        </div>
      `);
    }
    sections.push(`</div>`);
  }

  box.innerHTML = sections.join("");
}

function renderReviewsList() {
  const rList = $("kbReviewsList");
  if (!rList) return;
  const filtered = _getFilteredReviews();

  if (!state.reviews.length) {
    rList.innerHTML = `<div class="card workspace-empty"><p>暂无综合 Review 报告。在「错题卡片库」或「分析历史时间线」中勾选几道历史错题，点击「AI 综合整理与共性 Review」即可生成！</p></div>`;
    return;
  }

  // 详情视图
  if (state.activeReviewId) {
    const idx = filtered.findIndex((x) => x.id === state.activeReviewId);
    const rv = idx !== -1 ? filtered[idx] : state.reviews.find((x) => x.id === state.activeReviewId);
    if (!rv) {
      state.activeReviewId = null;
      return renderReviewsList();
    }
    const prevRv = idx > 0 ? filtered[idx - 1] : null;
    const nextRv = idx !== -1 && idx < filtered.length - 1 ? filtered[idx + 1] : null;

    const coveredHtml = state.activeReviewMistakes.length
      ? `
        <div class="history-trail" style="margin-top:16px;">
          <h4>本次复盘涵盖的原错题（${state.activeReviewMistakes.length} 道 · 点击可查看单题详情）</h4>
          <div style="display:flex;flex-direction:column;gap:6px;">
            ${state.activeReviewMistakes
              .map(
                (m, i) => `
                <div class="timeline-mistake-row" onclick="openMistakeDetail('${m.id}')">
                  <div style="min-width:0;flex:1;">
                    <span class="tag">${i + 1}</span>
                    <span class="tag tag-blue">${escapeHtml(m.subject)}</span>
                    <span style="margin-left:6px;font-size:13px;">${escapeHtml((m.question_text || "").slice(0, 75))}${(m.question_text || "").length > 75 ? "..." : ""}</span>
                  </div>
                  <span class="tag ${statusTagClass(m.mastery_status)}">${escapeHtml(m.mastery_status)}</span>
                </div>
              `
              )
              .join("")}
          </div>
        </div>
      `
      : "";

    rList.innerHTML = `
      <div class="timeline-card">
        <div class="review-detail-nav">
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline btn-sm" onclick="backToReviewsList()">← 返回综合 Review 列表（缩略版）</button>
            ${idx !== -1 ? `<span class="muted-text" style="font-size:12px;">第 ${idx + 1} / ${filtered.length} 份</span>` : ""}
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            ${prevRv ? `<button type="button" class="btn btn-ghost btn-sm" onclick="openReviewDetail('${prevRv.id}')">← 上一份</button>` : ""}
            ${nextRv ? `<button type="button" class="btn btn-ghost btn-sm" onclick="openReviewDetail('${nextRv.id}')">下一份 →</button>` : ""}
            <button type="button" class="btn btn-danger-outline btn-sm" onclick="removeReviewReport('${rv.id}')">删除报告</button>
          </div>
        </div>
        ${renderReviewReportBodyHtml(rv)}
        ${coveredHtml}
      </div>
    `;
    return;
  }

  // 缩略列表视图
  if (!filtered.length) {
    rList.innerHTML = `<div class="card workspace-empty"><p>当前筛选条件（年级/学科/关键词）下暂无匹配的 Review 报告。</p></div>`;
    return;
  }

  rList.innerHTML = filtered
    .map((rv) => {
      const rep = rv.report || {};
      const gradeObj = rv.grade_id && rv.grade_id !== "all" ? getGradeObj(rv.grade_id) : null;
      return `
        <div class="review-summary-row" onclick="openReviewDetail('${rv.id}')">
          <div class="review-summary-main">
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              ${gradeObj ? `<span class="tag">${escapeHtml(gradeObj.short_name)}</span>` : ""}
              <span class="tag tag-blue">${escapeHtml(rv.subject || "综合")}</span>
              <span class="tag">涵盖 ${(rv.mistake_ids || []).length} 道错题</span>
              <span class="muted-text" style="font-size:12px;">${escapeHtml(rv.created_at || "")}</span>
            </div>
            <div class="review-summary-title">${formatRichText(rep.title || "历史错题综合 Review 报告")}</div>
            <div class="review-summary-snippet">关注问题：${escapeHtml(rv.user_question || "")} ｜ ${escapeHtml((rep.summary || "").slice(0, 90))}</div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-shrink:0;">
            <button type="button" class="btn btn-primary btn-sm" onclick="event.stopPropagation(); openReviewDetail('${rv.id}')">查看详情 →</button>
            <button type="button" class="btn btn-danger-outline btn-sm" onclick="removeReviewReport('${rv.id}', event)">删除</button>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderKbLists() {
  const mList = $("kbMistakesList");
  const tList = $("kbTimelineList");
  const dList = $("kbDocumentsList");
  const rList = $("kbReviewsList");
  const trList = $("kbTrashList");

  mList.classList.toggle("hidden", state.kbSubtab !== "mistakes");
  if (tList) tList.classList.toggle("hidden", state.kbSubtab !== "timeline");
  dList.classList.toggle("hidden", state.kbSubtab !== "documents");
  if (rList) rList.classList.toggle("hidden", state.kbSubtab !== "reviews");
  if (trList) trList.classList.toggle("hidden", state.kbSubtab !== "trash");

  if (!state.mistakes.length) {
    mList.innerHTML = `<div class="card workspace-empty" style="grid-column:1/-1;"><p>当前年级、学科与时间范围内暂无错题记录。</p></div>`;
  } else {
    mList.innerHTML = state.mistakes.map((m) => renderMistakeCardHtml(m, false)).join("");
  }

  renderTimelineList();
  renderReviewsList();
  renderTrashList();

  if (!state.documents.length) {
    dList.innerHTML = `<div class="card workspace-empty" style="grid-column:1/-1;"><p>当前筛选下暂无原始资料记录。</p></div>`;
  } else {
    dList.innerHTML = state.documents
      .map((d) => {
        const gradeObj = getGradeObj(d.grade_id);
        return `
          <div class="card">
            <div class="mistake-card-top">
              <strong>📄 ${escapeHtml(d.original_filename)}</strong>
              <span class="tag tag-blue">${escapeHtml(d.confirmed_subject || d.detected_subject || "未分类")}</span>
            </div>
            <p class="muted-text">${escapeHtml(gradeObj?.name || d.grade_id)} · ${escapeHtml(d.created_at)} · ${(d.file_size / 1024).toFixed(1)} KB</p>
            <p style="font-size:13px;">${escapeHtml((d.extracted_text || "").slice(0, 140))}${(d.extracted_text || "").length > 140 ? "..." : ""}</p>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button class="btn btn-outline btn-sm" onclick="loadDocIntoWorkspace('${d.id}')">回看原件与错题</button>
              ${d.status !== "analyzed" ? `<button class="btn btn-primary btn-sm" onclick="analyzeStoredDoc('${d.id}', this)">开始 AI 错题分析</button>` : `<span class="tag tag-green">已分析入库</span>`}
              <button class="btn btn-danger-outline btn-sm" onclick="removeDocument('${d.id}')">删除资料</button>
            </div>
          </div>
        `;
      })
      .join("");
  }
}

$("kbGradeFilter").addEventListener("change", (e) => {
  state.kbGrade = e.target.value;
  state.kbSubject = "全部";
  refreshKnowledgeBase();
});
$("kbDateFilter").addEventListener("change", (e) => {
  state.kbDateRange = e.target.value;
  if (e.target.value !== "custom") {
    state.kbStartDate = "";
    state.kbEndDate = "";
    $("kbStartDate").value = "";
    $("kbEndDate").value = "";
    $("btnClearDates").classList.add("hidden");
  }
  refreshKnowledgeBase();
});
function _onCustomDateChange() {
  state.kbStartDate = $("kbStartDate").value;
  state.kbEndDate = $("kbEndDate").value;
  if (state.kbStartDate || state.kbEndDate) {
    state.kbDateRange = "custom";
    $("kbDateFilter").value = "custom";
    $("btnClearDates").classList.remove("hidden");
  } else {
    state.kbDateRange = "all";
    $("kbDateFilter").value = "all";
    $("btnClearDates").classList.add("hidden");
  }
  refreshKnowledgeBase();
}
$("kbStartDate").addEventListener("change", _onCustomDateChange);
$("kbEndDate").addEventListener("change", _onCustomDateChange);
$("btnClearDates").addEventListener("click", () => {
  state.kbStartDate = "";
  state.kbEndDate = "";
  state.kbDateRange = "all";
  $("kbStartDate").value = "";
  $("kbEndDate").value = "";
  $("kbDateFilter").value = "all";
  $("btnClearDates").classList.add("hidden");
  refreshKnowledgeBase();
});
$("kbStatusFilter").addEventListener("change", (e) => {
  state.kbStatus = e.target.value;
  refreshKnowledgeBase();
});
$("kbSearchInput").addEventListener("input", (e) => {
  state.kbKeyword = e.target.value;
  clearTimeout($("kbSearchInput")._t);
  $("kbSearchInput")._t = setTimeout(refreshKnowledgeBase, 250);
});
document.querySelectorAll(".subtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.kbSubtab = btn.dataset.subtab;
    if (btn.dataset.subtab === "reviews") {
      state.activeReviewId = null;
      state.activeReviewMistakes = [];
    }
    document.querySelectorAll(".subtab-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderKbLists();
  });
});

$("btnSelectAllVisible").addEventListener("click", () => {
  const ids =
    state.kbSubtab === "timeline"
      ? state.timeline.flatMap((e) => (e.mistakes || []).map((m) => m.id))
      : state.mistakes.map((m) => m.id);
  const set = new Set(state.selectedMistakeIds);
  for (const id of ids) set.add(id);
  state.selectedMistakeIds = Array.from(set);
  renderSelectionToolbar();
  renderKbLists();
});

$("btnClearSelection").addEventListener("click", () => {
  state.selectedMistakeIds = [];
  renderSelectionToolbar();
  renderKbLists();
});

$("btnOpenBatchReview").addEventListener("click", () => openBatchReviewModal());

$("btnBatchDeleteMistakes").addEventListener("click", async () => {
  const ids = state.selectedMistakeIds;
  if (!ids.length) return;
  if (!confirm(`确定将已勾选的 ${ids.length} 道错题移入回收站吗？（保留 5 天，5 天内可还原）`)) return;
  const res = await apiFetch("/api/mistakes/batch-delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mistake_ids: ids }),
  });
  state.selectedMistakeIds = [];
  showToast(`已将 ${res.deleted || ids.length} 道错题移入回收站（保留 5 天）`);
  await refreshKnowledgeBase();
});

function openBatchReviewModal() {
  const ids = state.selectedMistakeIds;
  if (!ids.length) {
    showToast("请先勾选至少 1 道历史错题");
    return;
  }
  const byId = new Map();
  for (const m of state.mistakes) byId.set(m.id, m);
  for (const e of state.timeline) {
    for (const m of e.mistakes || []) byId.set(m.id, m);
  }
  const selectedObjs = ids.map((id) => byId.get(id)).filter(Boolean);

  $("reviewModalBody").innerHTML = `
    <p class="muted-text" style="margin-top:0;">已选 <strong>${selectedObjs.length}</strong> 道历史错题进行综合复盘（最多支持一次分析 20 道）：</p>
    <div style="max-height:160px;overflow-y:auto;border:1px solid var(--border);border-radius:8px;padding:8px;margin-bottom:12px;background:var(--surface-soft);">
      ${selectedObjs
        .map(
          (m, idx) => `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:4px 0;font-size:13px;border-bottom:1px dashed #e2e8f0;">
            <span><strong>${idx + 1}. [${escapeHtml(m.subject)}]</strong> ${escapeHtml((m.question_text || "").slice(0, 60))}...</span>
            <button type="button" class="btn btn-ghost btn-sm" onclick="removeFromReviewSelection('${m.id}')">移除</button>
          </div>
        `
        )
        .join("")}
    </div>

    <div class="form-group">
      <label for="reviewQuestionInput">你想重点了解这批历史记录的什么问题？（可自由提问或点击下方快捷问题）</label>
      <textarea id="reviewQuestionInput" rows="3" placeholder="例如：这几道语文错题有哪些共性失分点？考前我该重点复习哪一块？"></textarea>
      <div class="subject-chip-group">
        <button type="button" class="subject-chip" onclick="setReviewQuestion('总结这些历史错题的共性失分原因和高频陷阱')">共性失分原因</button>
        <button type="button" class="subject-chip" onclick="setReviewQuestion('串联这些错题涉及的核心知识点，梳理易混点对比')">串联易混知识点</button>
        <button type="button" class="subject-chip" onclick="setReviewQuestion('根据这批错题的薄弱程度，帮我制定考前一周最省力的复习计划')">考前复习计划</button>
        <button type="button" class="subject-chip" onclick="setReviewQuestion('分析其中重复出错的题目，给出具体的答题检查清单')">答题自查清单</button>
      </div>
    </div>

    <div id="reviewResultArea"></div>

    <label class="checkbox-row" style="margin-top:6px;">
      <input type="checkbox" id="reviewFastMode" />
      <span>极速快览模式（切换为快速模型，约 8~10s；默认关闭，采用【深度教研直出】约 20~30s，洞察更精准）</span>
    </label>

    <div class="modal-footer">
      <button type="button" class="btn btn-outline" onclick="closeModal('reviewModal')">返回历史列表</button>
      <button type="button" id="btnRunBatchReview" class="btn btn-primary" onclick="submitBatchReview()">开始 AI 综合整理与 Review</button>
    </div>
  `;
  openModal("reviewModal");
}

window.removeFromReviewSelection = function (id) {
  state.selectedMistakeIds = state.selectedMistakeIds.filter((x) => x !== id);
  renderSelectionToolbar();
  renderKbLists();
  if (!state.selectedMistakeIds.length) {
    closeModal("reviewModal");
  } else {
    openBatchReviewModal();
  }
};

window.setReviewQuestion = function (q) {
  const el = $("reviewQuestionInput");
  if (el) el.value = q;
};

window.submitBatchReview = async function () {
  const btn = $("btnRunBatchReview");
  const area = $("reviewResultArea");
  const question = $("reviewQuestionInput")?.value.trim() || "";
  if (!state.selectedMistakeIds.length) return;

  btn.disabled = true;
  const startMs = Date.now();
  btn.textContent = "已提交综合分析...";

  try {
    const fastMode = Boolean($("reviewFastMode")?.checked);
    const startRes = await apiFetch("/api/history/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mistake_ids: state.selectedMistakeIds,
        user_question: question,
        grade_id: state.kbGrade,
        fast_mode: fastMode,
        async: true,
      }),
    });
    const jobId = startRes.job_id;
    const modelName = startRes.model || "大模型";

    const timer = setInterval(async () => {
      const sec = Math.floor((Date.now() - startMs) / 1000);
      btn.textContent = `正在用 ${modelName} 综合整理（${sec}s）...`;
      try {
        const job = await apiFetch(`/api/jobs/${jobId}`);
        if (job.status === "running") return;
        clearInterval(timer);
        btn.disabled = false;
        btn.textContent = "重新生成综合 Review";
        if (job.status === "done" && job.review) {
          area.innerHTML = `<div class="card" style="margin-top:12px;">${renderReviewReportBodyHtml(job.review)}</div>`;
          await refreshKnowledgeBase();
          showToast(`综合 Review 报告已生成并归档（耗时 ${job.elapsed_sec ?? sec}s）！`);
        } else {
          area.innerHTML = `<div class="alert alert-err">${escapeHtml(job.error || "综合整理失败")}</div>`;
        }
      } catch (pollErr) {
        clearInterval(timer);
        btn.disabled = false;
        btn.textContent = "开始 AI 综合整理与 Review";
        area.innerHTML = `<div class="alert alert-err">${escapeHtml(pollErr.message)}</div>`;
      }
    }, 900);
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "开始 AI 综合整理与 Review";
    showToast(err.message, 4000);
    if (err.code === "LLM_NOT_CONFIGURED") openModal("settingsModal");
  }
};

$("btnExportPrintable").addEventListener("click", () => {
  const g = state.kbGrade === "all" ? state.currentGrade : state.kbGrade;
  window.open(
    `/api/export/mistakes?grade_id=${encodeURIComponent(g)}&subject=${encodeURIComponent(state.kbSubject)}&${_buildDateQs()}`,
    "_blank"
  );
});

window.analyzeStoredDoc = async function (docId, btn) {
  btn.disabled = true;
  btn.textContent = "分析中...";
  try {
    await apiFetch(`/api/documents/${docId}/analyze`, { method: "POST", body: "{}" });
    showToast("错题分析完成！");
    await refreshKnowledgeBase();
  } catch (err) {
    showToast(err.message, 3800);
    if (err.code === "LLM_NOT_CONFIGURED") openModal("settingsModal");
  } finally {
    btn.disabled = false;
  }
};

window.toggleMistakeStatus = async function (id, newStatus) {
  await apiFetch(`/api/mistakes/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mastery_status: newStatus }),
  });
  showToast(`已更新状态为：${newStatus}`);
  await refreshKnowledgeBase();
};

window.enrichMistake = async function (id, btn, reopenModal = false) {
  const old = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "AI 精讲中...";
  }
  try {
    await apiFetch(`/api/mistakes/${id}/enrich`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    showToast("已完成上海考纲级 AI 深度精讲！");
    await refreshKnowledgeBase();
    if (reopenModal) {
      await openMistakeDetail(id);
    }
  } catch (err) {
    showToast(err.message, 4000);
    if (err.code === "LLM_NOT_CONFIGURED") openModal("settingsModal");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = old;
    }
  }
};

window.removeMistake = async function (id) {
  if (!confirm("确定将这道错题移入回收站吗？（保留 5 天，到期自动彻底删除）")) return;
  await apiFetch(`/api/mistakes/${id}`, { method: "DELETE" });
  showToast("已移入回收站（保留 5 天）");
  await refreshKnowledgeBase();
};

window.removeDocument = async function (id) {
  if (!confirm("确定将这份资料及其拆解错题移入回收站吗？（保留 5 天，到期自动彻底删除）")) return;
  await apiFetch(`/api/documents/${id}`, { method: "DELETE" });
  showToast("已移入回收站（保留 5 天）");
  await refreshKnowledgeBase();
};

// ---------- Mistake Detail Modal ----------
window.openMistakeDetail = async function (id) {
  const res = await apiFetch(`/api/mistakes/${id}`);
  const m = res.mistake;
  const practices = res.practices || [];
  const history = res.history || [];
  const gradeObj = getGradeObj(m.grade_id);
  const imgs = (m.render_images || [])
    .map((rel) => `<img class="preview-thumb" style="height:180px;" src="/files/${encodeURI(rel)}" onclick="window.open('/files/${encodeURI(rel)}','_blank')" />`)
    .join("");

  const historyHtml = history.length
    ? history
        .map((h) => {
          const actionLabel =
            h.action === "enrich"
              ? "AI 深度精讲"
              : h.action === "repeat_hit"
              ? "重复出错记录"
              : "首次分析入库";
          return `
            <div class="history-entry">
              <div><strong>${actionLabel}</strong> <span class="muted-text">· ${escapeHtml(h.created_at)} ${h.note ? "· " + escapeHtml(h.note) : ""}</span></div>
              <div class="muted-text" style="font-size:12px;margin-top:2px;">错因类型：${escapeHtml(h.error_type || "-")}</div>
              <details style="margin-top:4px;">
                <summary style="cursor:pointer;font-size:12px;color:var(--primary);">展开当时讲解快照</summary>
                <div style="font-size:12px;margin-top:4px;background:#fff;padding:8px;border-radius:6px;border:1px solid var(--border);">
                  <div><strong>错因：</strong>${escapeHtml(h.error_analysis || "")}</div>
                  <div style="margin-top:4px;"><strong>精讲：</strong>${escapeHtml(h.knowledge_explanation || "")}</div>
                </div>
              </details>
            </div>
          `;
        })
        .join("")
    : `<div class="muted-text" style="font-size:13px;">录入时间：${escapeHtml(m.created_at)}（暂无多次改写快照）</div>`;

  const practicesTrailHtml = practices.length
    ? practices
        .map((p) => {
          const scoreTag = p.submitted_at
            ? `<span class="tag tag-green">已交卷 · ${p.score}/${p.total_count}</span>`
            : `<span class="tag tag-amber">待作答</span>`;
          return `
            <div class="timeline-mistake-row" onclick="openPracticeFromHistory('${p.id}')">
              <div>
                <strong>${escapeHtml(p.subject)}巩固卷（${p.total_count}题）</strong>
                <div class="muted-text" style="font-size:12px;">${escapeHtml(p.created_at)} · ${escapeHtml(p.difficulty)}</div>
              </div>
              <div style="display:flex;gap:6px;align-items:center;">
                ${scoreTag}
                <span class="btn btn-outline btn-sm">去查看/作答</span>
              </div>
            </div>
          `;
        })
        .join("")
    : `<div class="muted-text" style="font-size:13px;">暂未生成巩固练习卷，点击下方按钮可立即快速生成。</div>`;

  $("mistakeModalTitle").textContent = `${gradeObj?.name || ""} · ${m.subject} · 错题精讲`;
  $("mistakeModalBody").innerHTML = `
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
      <span class="tag tag-blue">${escapeHtml(m.subject)}</span>
      <span class="tag">${escapeHtml(m.error_type)}</span>
      <span class="tag ${statusTagClass(m.mastery_status)}">${escapeHtml(m.mastery_status)}</span>
      ${(m.repeat_count || 1) > 1 ? `<span class="tag tag-red">累计错 ${m.repeat_count} 次</span>` : ""}
      <span class="muted-text">来源：${escapeHtml(m.original_filename || "")}</span>
    </div>
    ${imgs ? `<div class="preview-strip">${imgs}</div>` : ""}
    <h4>题目原文</h4>
    <div class="mistake-stem">${escapeHtml(m.question_text)}</div>
    <div class="answer-pair" style="margin:12px 0;">
      <div class="answer-wrong"><strong>学生错解：</strong><br/>${escapeHtml(m.student_answer || "未标明")}</div>
      <div class="answer-right"><strong>标准解答：</strong><br/>${escapeHtml(m.correct_answer)}</div>
    </div>
    <h4>错因深度分析</h4>
    <div class="explain-block">${escapeHtml(m.error_analysis)}</div>
    <h4>对应上海教材知识点讲解（${escapeHtml((m.knowledge_points || []).join("、"))}）</h4>
    <div class="explain-block" style="border-left-color:var(--success);">${escapeHtml(m.knowledge_explanation)}</div>
    ${m.key_reminder ? `<div class="reminder-pill" style="margin-top:12px;">💡 <strong>防错口诀：</strong>${escapeHtml(m.key_reminder)}</div>` : ""}

    <div class="history-trail">
      <h4>历史巩固练习记录（${practices.length} 次）</h4>
      <div style="display:flex;flex-direction:column;gap:6px;">${practicesTrailHtml}</div>
      <h4 style="margin-top:12px;">分析与精讲历史轨迹（${history.length} 条）</h4>
      ${historyHtml}
    </div>

    <div class="card" style="margin-top:16px;background:var(--surface-soft);">
      <h4>针对该错因出巩固练习题</h4>
      <div class="form-row-2" style="margin-top:10px;">
        <div class="form-group">
          <label>题量</label>
          <select id="modalPracticeCount">
            <option value="2">2 道精选巩固</option>
            <option value="3" selected>3 道阶梯巩固</option>
            <option value="4">4 道强化训练</option>
          </select>
        </div>
        <div class="form-group">
          <label>难度定位</label>
          <select id="modalPracticeDiff">
            <option value="基础巩固（夯实概念与易错步骤）">基础巩固</option>
            <option value="阶梯巩固（基础+变式）" selected>阶梯巩固（基础+变式）</option>
            <option value="变式拔高（对接上海区统考压轴）">变式拔高（上海考题风格）</option>
          </select>
        </div>
      </div>
      <button class="btn btn-primary" onclick="generatePractice('${m.id}', this, true)">立即生成针对性练习并前往做题</button>
      <button class="btn btn-outline" style="margin-left:8px;" onclick="enrichMistake('${m.id}', this, true)">AI 重新深度精讲</button>
    </div>
  `;
  openModal("mistakeModal");
};

window.openPracticeFromHistory = async function (practiceId) {
  closeModal("mistakeModal");
  await refreshPractices();
  state.activePracticeId = practiceId;
  renderPracticeRoom();
  switchMainTab("practice");
};

// ---------- Targeted Practice Generation (Async + Live Timer) ----------
let _activeJobTimer = null;

function showAsyncBanner(text, showDismiss = true) {
  const banner = $("asyncJobBanner");
  if (!banner) return;
  banner.classList.remove("hidden");
  banner.innerHTML = `
    <span class="spinner-dot"></span>
    <span style="flex:1;">${escapeHtml(text)}</span>
    ${showDismiss ? `<button class="btn btn-ghost btn-sm" onclick="hideAsyncBanner()">隐藏</button>` : ""}
  `;
}

window.hideAsyncBanner = function () {
  $("asyncJobBanner")?.classList.add("hidden");
};

window.generatePractice = async function (mistakeId, btn, fromModal = false) {
  const count = fromModal ? Number($("modalPracticeCount")?.value || 3) : 3;
  const difficulty = fromModal ? ($("modalPracticeDiff")?.value || "阶梯巩固（基础+变式）") : "阶梯巩固（基础+变式）";
  const old = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "已提交生成任务...";
  }

  try {
    const startRes = await apiFetch(`/api/mistakes/${mistakeId}/practice`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ count, difficulty, async: true }),
    });
    const jobId = startRes.job_id;
    const modelName = startRes.model || "大模型";

    if (fromModal) closeModal("mistakeModal");
    if (btn) {
      btn.disabled = false;
      btn.textContent = old;
    }

    const startMs = Date.now();
    clearInterval(_activeJobTimer);
    showAsyncBanner(`正在使用 ${modelName} 命制巩固练习题（已耗时 0s）…`);

    _activeJobTimer = setInterval(async () => {
      const sec = Math.floor((Date.now() - startMs) / 1000);
      try {
        const job = await apiFetch(`/api/jobs/${jobId}`);
        if (job.status === "running") {
          showAsyncBanner(`正在使用 ${modelName} 命制 ${count} 道巩固题（已耗时 ${sec}s，可先浏览其他内容）…`);
          return;
        }
        clearInterval(_activeJobTimer);
        hideAsyncBanner();
        if (job.status === "done" && job.practice) {
          await refreshPractices();
          state.activePracticeId = job.practice.id;
          renderPracticeRoom();
          switchMainTab("practice");
          showToast(`已生成巩固练习卷（耗时 ${job.elapsed_sec ?? sec}s），请开始作答！`, 3400);
        } else {
          showToast(job.error || "生成巩固练习失败", 4500);
        }
      } catch (pollErr) {
        clearInterval(_activeJobTimer);
        hideAsyncBanner();
        showToast(pollErr.message, 4000);
      }
    }, 900);
  } catch (err) {
    if (btn) {
      btn.disabled = false;
      btn.textContent = old;
    }
    showToast(err.message, 4000);
    if (err.code === "LLM_NOT_CONFIGURED") openModal("settingsModal");
  }
};

async function refreshPractices() {
  const res = await apiFetch(`/api/practices?grade_id=${encodeURIComponent(state.kbGrade === "all" ? "all" : state.currentGrade)}`);
  state.practices = res.practices;
  if (!state.activePracticeId && state.practices.length) {
    state.activePracticeId = state.practices[0].id;
  }
  renderPracticeRoom();
}

function renderPracticeRoom() {
  $("practiceListCount").textContent = `${state.practices.length} 份`;
  const listEl = $("practiceList");
  const detailEl = $("practiceDetail");

  if (!state.practices.length) {
    listEl.innerHTML = `<p class="muted-text">暂无巩固练习卷。请先分析错题后点击「出巩固练习题」。</p>`;
    detailEl.className = "workspace-empty";
    detailEl.innerHTML = `<div class="empty-illustration">✍️</div><p>在错题卡上点击「出巩固练习题」即可针对性生成巩固训练。</p>`;
    return;
  }

  listEl.innerHTML = state.practices
    .map((p) => {
      const done = p.submitted_at ? `得分 ${p.score}/${p.total_count}` : "待作答";
      return `
        <div class="practice-item ${p.id === state.activePracticeId ? "active" : ""}" onclick="selectPractice('${p.id}')">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong>${escapeHtml(p.subject)}巩固卷</strong>
            <span class="tag ${p.submitted_at ? "tag-green" : "tag-amber"}">${done}</span>
          </div>
          <div class="muted-text" style="font-size:12px;margin-top:4px;">${escapeHtml(p.target_weakness)}</div>
        </div>
      `;
    })
    .join("");

  const active = state.practices.find((p) => p.id === state.activePracticeId) || state.practices[0];
  if (!active) return;

  const gradeObj = getGradeObj(active.grade_id);
  const resultsMap = {};
  for (const r of active.feedback?.results || []) {
    resultsMap[String(r.index)] = r;
  }

  detailEl.className = "";
  detailEl.innerHTML = `
    <div class="card-header">
      <div>
        <h2>${escapeHtml(gradeObj?.short_name || "")} · ${escapeHtml(active.subject)} 针对性巩固训练</h2>
        <p class="muted-text" style="margin:4px 0 0;">靶向弱点：${escapeHtml(active.target_weakness)} · 难度：${escapeHtml(active.difficulty)}</p>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        ${active.mistake_id ? `<button type="button" class="btn btn-outline btn-sm" onclick="openMistakeDetail('${active.mistake_id}')">← 回看原错题精讲</button>` : ""}
        <button type="button" class="btn btn-ghost btn-sm" onclick="returnToHistoryTimeline()">← 返回历史时间线</button>
        ${
          active.submitted_at
            ? `<span class="tag tag-green" style="font-size:15px;">得分：${active.score} / ${active.total_count}</span>`
            : `<span class="tag tag-blue">共 ${active.total_count} 题</span>`
        }
      </div>
    </div>

    <form id="practiceForm">
      ${(active.questions || [])
        .map((q, idx) => {
          const qid = String(q.index ?? idx + 1);
          const prevAns = active.user_answers?.[qid] || "";
          const graded = resultsMap[qid];
          let inputHtml = "";
          if (q.options && q.options.length) {
            inputHtml = q.options
              .map((opt) => {
                const letter = opt.trim().slice(0, 1);
                const checked = prevAns.toUpperCase() === letter.toUpperCase() ? "checked" : "";
                return `
                  <label class="option-label">
                    <input type="radio" name="q_${qid}" value="${escapeHtml(letter)}" ${checked} />
                    <span>${escapeHtml(opt)}</span>
                  </label>
                `;
              })
              .join("");
          } else {
            inputHtml = `<input type="text" name="q_${qid}" value="${escapeHtml(prevAns)}" placeholder="在此输入你的答案..." style="width:100%;padding:9px 11px;border:1px solid var(--border);border-radius:8px;margin-top:8px;" />`;
          }

          const feedbackHtml = graded
            ? `
              <div class="alert ${graded.is_correct ? "alert-ok" : "alert-err"}">
                <strong>${graded.is_correct ? "✅ 回答正确" : "❌ 还需注意"}</strong> · 你的答案：${escapeHtml(graded.user_answer)} · 标准答案：${escapeHtml(graded.correct_answer)}
                <div style="margin-top:4px;">${escapeHtml(graded.comment)}</div>
                <div style="margin-top:6px;"><strong>解析：</strong>${escapeHtml(q.solution || "")}</div>
                ${q.trap_tip ? `<div style="margin-top:4px;"><strong>防错提示：</strong>${escapeHtml(q.trap_tip)}</div>` : ""}
              </div>
            `
            : "";

          return `
            <div class="practice-q-card">
              <div style="display:flex;justify-content:space-between;margin-bottom:6px;">
                <strong>第 ${idx + 1} 题（${escapeHtml(q.type || "练习")}）</strong>
              </div>
              <div style="white-space:pre-wrap;">${escapeHtml(q.stem)}</div>
              ${inputHtml}
              ${feedbackHtml}
            </div>
          `;
        })
        .join("")}
      <button type="submit" class="btn btn-primary">${active.submitted_at ? "重新作答并批改" : "提交答卷并自动批改"}</button>
    </form>
  `;

  $("practiceForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const answers = {};
    (active.questions || []).forEach((q, idx) => {
      const qid = String(q.index ?? idx + 1);
      const checked = e.target.querySelector(`input[name="q_${qid}"]:checked`);
      const textInput = e.target.querySelector(`input[type="text"][name="q_${qid}"]`);
      answers[qid] = checked ? checked.value : textInput ? textInput.value : "";
    });
    const res = await apiFetch(`/api/practices/${active.id}/submit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers }),
    });
    const idx = state.practices.findIndex((p) => p.id === active.id);
    if (idx !== -1) state.practices[idx] = res.practice;
    renderPracticeRoom();
    await refreshKnowledgeBase();
    showToast(`批改完成！得分 ${res.grading.score} / ${res.grading.total}`);
  });
};

window.selectPractice = function (id) {
  state.activePracticeId = id;
  renderPracticeRoom();
};

// ---------- Modals & Settings ----------
function openModal(id) {
  $(id).classList.remove("hidden");
}
function closeModal(id) {
  $(id).classList.add("hidden");
}

document.querySelectorAll("[data-close]").forEach((el) => {
  el.addEventListener("click", () => closeModal(el.dataset.close));
});

$("btnOpenSettings").addEventListener("click", () => {
  populateSettingsModal();
  openModal("settingsModal");
});

function renderSuggestedModelChips(modelsList, label = "常用模型快速填入：") {
  const box = $("cfgSuggestedModels");
  if (!box) return;
  if (!modelsList || !modelsList.length) {
    box.innerHTML = "";
    return;
  }
  box.innerHTML =
    `<span class="muted-text" style="line-height:26px;">${escapeHtml(label)}</span>` +
    modelsList
      .map(
        (m) =>
          `<button type="button" class="subject-chip" onclick="applyModelChip('${escapeHtml(m)}')">${escapeHtml(m)}</button>`
      )
      .join("");
}

window.applyModelChip = function (modelId) {
  if (/flash|turbo/i.test(modelId)) {
    $("cfgFastModel").value = modelId;
    if (!$("cfgTextModel").value.trim()) $("cfgTextModel").value = modelId;
    return;
  }
  $("cfgTextModel").value = modelId;
  const provider = $("cfgProvider").value;
  if (
    provider === "bailian_token_plan" ||
    provider === "bailian_coding_plan" ||
    /vl|vision|qwen3\.|qwen4/i.test(modelId)
  ) {
    $("cfgVisionModel").value = modelId;
  }
};

function populateSettingsModal() {
  const sel = $("cfgProvider");
  sel.innerHTML = Object.entries(state.llmPresets)
    .map(([k, v]) => `<option value="${k}">${escapeHtml(v.label)}</option>`)
    .join("");
  const cfg = state.llmConfig || {};
  sel.value = cfg.provider || "bailian_token_plan";
  if (!state.llmPresets[sel.value]) sel.value = "qwen";
  const preset = state.llmPresets[sel.value] || {};
  $("cfgProviderHint").textContent = preset.hint || "";
  $("cfgBaseUrl").value = cfg.base_url || "";
  $("cfgTextModel").value = cfg.text_model || "";
  $("cfgFastModel").value = cfg.fast_model || preset.fast_model || "";
  $("cfgVisionModel").value = cfg.vision_model || "";
  $("cfgUseVision").checked = cfg.use_vision !== false;
  $("cfgApiKey").value = "";
  $("cfgKeySavedTip").textContent = cfg.has_api_key ? `（已保存：${cfg.api_key_masked}）` : "（尚未保存）";
  $("cfgTestResult").classList.add("hidden");
  renderSuggestedModelChips(preset.suggested_models || []);
}

$("cfgProvider").addEventListener("change", (e) => {
  const preset = state.llmPresets[e.target.value];
  if (!preset) return;
  $("cfgProviderHint").textContent = preset.hint || "";
  if (preset.base_url) $("cfgBaseUrl").value = preset.base_url;
  $("cfgTextModel").value = preset.text_model || "";
  $("cfgFastModel").value = preset.fast_model || "";
  $("cfgVisionModel").value = preset.vision_model || "";
  renderSuggestedModelChips(preset.suggested_models || []);
});

function collectLlmForm() {
  return {
    provider: $("cfgProvider").value,
    base_url: $("cfgBaseUrl").value.trim(),
    api_key: $("cfgApiKey").value.trim(),
    text_model: $("cfgTextModel").value.trim(),
    fast_model: $("cfgFastModel").value.trim(),
    vision_model: $("cfgVisionModel").value.trim(),
    use_vision: $("cfgUseVision").checked,
    keep_existing_key: true,
  };
}

$("btnFetchModels").addEventListener("click", async () => {
  const box = $("cfgTestResult");
  box.className = "alert";
  box.textContent = "正在从当前 Base URL 拉取可用模型列表...";
  box.classList.remove("hidden");
  try {
    const res = await apiFetch("/api/settings/llm/models", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectLlmForm()),
    });
    box.className = `alert ${res.ok ? "alert-ok" : "alert-err"}`;
    box.textContent = res.message;
    if (res.ok && res.models?.length) {
      renderSuggestedModelChips(res.models, "当前账号可用模型（点击填入）：");
    }
  } catch (err) {
    box.className = "alert alert-err";
    box.textContent = err.message;
  }
});

$("btnTestLlm").addEventListener("click", async () => {
  const box = $("cfgTestResult");
  box.className = "alert";
  box.textContent = "正在测试连通性，请稍候...";
  box.classList.remove("hidden");

  try {
    const res = await apiFetch("/api/settings/llm/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectLlmForm()),
    });
    box.className = `alert ${res.ok ? "alert-ok" : "alert-err"}`;
    box.textContent = res.message;
  } catch (err) {
    box.className = "alert alert-err";
    box.textContent = err.message;
  }
});

$("btnSaveLlm").addEventListener("click", async () => {
  const res = await apiFetch("/api/settings/llm", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(collectLlmForm()),
  });
  state.llmConfig = res.llm_config;
  renderLlmStatus();
  closeModal("settingsModal");
  showToast("大模型配置已保存！");
});

// ---------- Demo Seed ----------
$("btnSeedDemo").addEventListener("click", async () => {
  await apiFetch("/api/demo/seed", { method: "POST" });
  await refreshKnowledgeBase();
  await refreshPractices();
  switchMainTab("kb");
  showToast("已导入 2 道上海初一示例错题及 1 份巩固练习卷！");
});

bootstrap().catch((err) => {
  console.error(err);
  showToast(`初始化失败: ${err.message}`, 4000);
});
