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
  kbKeyword: "",
  kbSubtab: "mistakes",
  mistakes: [],
  documents: [],
  practices: [],
  activePracticeId: null,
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
  if (!state.uploadResults.length) {
    return;
  }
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
  return `
    <article class="mistake-card">
      <div class="mistake-card-top">
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          <span class="tag">${escapeHtml(gradeObj?.short_name || m.grade_id)}</span>
          <span class="tag tag-blue">${escapeHtml(m.subject)}</span>
          <span class="tag">${escapeHtml(m.error_type || "错题诊断")}</span>
        </div>
        <span class="tag ${statusTagClass(m.mastery_status)}">${escapeHtml(m.mastery_status)}</span>
      </div>

      <div class="mistake-stem">${escapeHtml(m.question_text)}</div>

      <div class="answer-pair">
        <div class="answer-wrong"><strong>原错解：</strong>${escapeHtml(m.student_answer || "未标明")}</div>
        <div class="answer-right"><strong>正解：</strong>${escapeHtml(m.correct_answer || "见讲解")}</div>
      </div>

      <div class="explain-block">
        <div><strong>错因分析：</strong>${escapeHtml(m.error_analysis)}</div>
        ${compact ? `<div style="margin-top:6px;"><strong>知识点讲解：</strong>${escapeHtml(m.knowledge_explanation)}</div>` : ""}
      </div>

      ${m.key_reminder ? `<div class="reminder-pill">💡 <strong>防错口诀：</strong>${escapeHtml(m.key_reminder)}</div>` : ""}

      <div style="display:flex;gap:6px;flex-wrap:wrap;">${kps}</div>

      <div class="mistake-card-actions">
        <button class="btn btn-primary btn-sm" onclick="generatePractice('${m.id}', this)">出巩固练习题</button>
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

// ---------- Knowledge Base ----------
async function refreshKnowledgeBase() {
  const gradeId = state.kbGrade || state.currentGrade;
  const [statsRes, mistakesRes, docsRes] = await Promise.all([
    apiFetch(`/api/stats?grade_id=${encodeURIComponent(gradeId)}`),
    apiFetch(
      `/api/mistakes?grade_id=${encodeURIComponent(gradeId)}&subject=${encodeURIComponent(state.kbSubject)}&mastery_status=${encodeURIComponent(state.kbStatus)}&keyword=${encodeURIComponent(state.kbKeyword)}`
    ),
    apiFetch(`/api/documents?grade_id=${encodeURIComponent(gradeId)}&subject=${encodeURIComponent(state.kbSubject)}`),
  ]);

  state.stats = statsRes.stats;
  state.mistakes = mistakesRes.mistakes;
  state.documents = docsRes.documents;

  renderKbStats();
  renderKbSubjects();
  renderKbLists();
}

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

function renderKbLists() {
  const mList = $("kbMistakesList");
  const dList = $("kbDocumentsList");

  mList.classList.toggle("hidden", state.kbSubtab !== "mistakes");
  dList.classList.toggle("hidden", state.kbSubtab !== "documents");

  if (!state.mistakes.length) {
    mList.innerHTML = `<div class="card workspace-empty" style="grid-column:1/-1;"><p>当前年级与学科下暂无错题记录，可以前往「上传入库与判科分析」添加，或点击右上角「导入初一示例」。</p></div>`;
  } else {
    mList.innerHTML = state.mistakes.map((m) => renderMistakeCardHtml(m, false)).join("");
  }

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
    document.querySelectorAll(".subtab-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderKbLists();
  });
});

$("btnExportPrintable").addEventListener("click", () => {
  const g = state.kbGrade === "all" ? state.currentGrade : state.kbGrade;
  window.open(`/api/export/mistakes?grade_id=${encodeURIComponent(g)}&subject=${encodeURIComponent(state.kbSubject)}`, "_blank");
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

window.removeMistake = async function (id) {
  if (!confirm("确定删除这道错题及其关联练习记录吗？")) return;
  await apiFetch(`/api/mistakes/${id}`, { method: "DELETE" });
  showToast("已删除错题");
  await refreshKnowledgeBase();
};

window.removeDocument = async function (id) {
  if (!confirm("确定删除这份原始资料及由此提取的错题吗？")) return;
  await apiFetch(`/api/documents/${id}`, { method: "DELETE" });
  showToast("已删除资料");
  await refreshKnowledgeBase();
};

// ---------- Mistake Detail Modal ----------
window.openMistakeDetail = async function (id) {
  const res = await apiFetch(`/api/mistakes/${id}`);
  const m = res.mistake;
  const gradeObj = getGradeObj(m.grade_id);
  const imgs = (m.render_images || [])
    .map((rel) => `<img class="preview-thumb" style="height:180px;" src="/files/${encodeURI(rel)}" onclick="window.open('/files/${encodeURI(rel)}','_blank')" />`)
    .join("");

  $("mistakeModalTitle").textContent = `${gradeObj?.name || ""} · ${m.subject} · 错题精讲`;
  $("mistakeModalBody").innerHTML = `
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
      <span class="tag tag-blue">${escapeHtml(m.subject)}</span>
      <span class="tag">${escapeHtml(m.error_type)}</span>
      <span class="tag ${statusTagClass(m.mastery_status)}">${escapeHtml(m.mastery_status)}</span>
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
    </div>
  `;
  openModal("mistakeModal");
};

// ---------- Targeted Practice Generation & Room ----------
window.generatePractice = async function (mistakeId, btn, fromModal = false) {
  const count = fromModal ? Number($("modalPracticeCount")?.value || 3) : 3;
  const difficulty = fromModal ? ($("modalPracticeDiff")?.value || "阶梯巩固（基础+变式）") : "阶梯巩固（基础+变式）";
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = "正在针对错因命制练习题...";
  try {
    const res = await apiFetch(`/api/mistakes/${mistakeId}/practice`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ count, difficulty }),
    });
    closeModal("mistakeModal");
    await refreshPractices();
    state.activePracticeId = res.practice.id;
    renderPracticeRoom();
    switchMainTab("practice");
    showToast("已生成针对性巩固练习卷，请开始作答！");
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
      ${
        active.submitted_at
          ? `<span class="tag tag-green" style="font-size:15px;">得分：${active.score} / ${active.total_count}</span>`
          : `<span class="tag tag-blue">共 ${active.total_count} 题</span>`
      }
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
  $("cfgVisionModel").value = preset.vision_model || "";
  renderSuggestedModelChips(preset.suggested_models || []);
});

function collectLlmForm() {
  return {
    provider: $("cfgProvider").value,
    base_url: $("cfgBaseUrl").value.trim(),
    api_key: $("cfgApiKey").value.trim(),
    text_model: $("cfgTextModel").value.trim(),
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
