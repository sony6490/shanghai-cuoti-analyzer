(() => {
  const CHALLENGE_TYPE_MAP = {
    "2": "汉字挑战",
    "3": "成语挑战",
    "4": "诗词挑战",
    "5": "常识挑战",
    "7": "名著挑战·三国演义",
    "8": "名著挑战·西游记",
    "9": "名著挑战·水浒传",
    "10": "名著挑战·红楼梦",
  };

  let settings = {
    serverUrl: "http://127.0.0.1:8765",
    autoCaptureChallenge: true,
    autoCaptureUnknown: true,
    autoEnrich: false,
  };

  let serverOnline = false;
  let lastQuestionSnapshot = null;
  let lastPopupSignature = "";
  let toastTimer = null;

  function cleanText(str) {
    return String(str || "")
      .replace(/\u00a0/g, " ")
      .replace(/[ \t]+\n/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  function isElementVisible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function parseHashRoute() {
    const raw = window.location.hash || "";
    const withoutHash = raw.replace(/^#/, "");
    const [pathPart, queryPart = ""] = withoutHash.split("?");
    const params = new URLSearchParams(queryPart);
    return { route: pathPart || "/", params };
  }

  function showToast(msg, isError = false) {
    let el = document.getElementById("cuoti-ext-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "cuoti-ext-toast";
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.className = isError ? "visible error" : "visible";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.classList.remove("visible");
    }, 3200);
  }

  async function refreshSettings() {
    try {
      const res = await chrome.runtime.sendMessage({ type: "GET_SETTINGS" });
      if (res && res.ok && res.settings) {
        settings = res.settings;
      }
    } catch (_e) {
      // ignore if extension context reloaded
    }
  }

  async function checkServerHealth() {
    try {
      const res = await chrome.runtime.sendMessage({ type: "CHECK_HEALTH" });
      serverOnline = Boolean(res && res.ok);
    } catch (_e) {
      serverOnline = false;
    }
    updateDockUi();
  }

  async function sendMistakeToLocal(payload, silentToast = false) {
    try {
      const res = await chrome.runtime.sendMessage({
        type: "IMPORT_MISTAKE",
        payload,
      });
      if (res && res.ok) {
        serverOnline = true;
        updateDockUi();
        const created = Boolean(res.data && res.data.created);
        const repeatCount = res.data?.mistake?.repeat_count || 1;
        if (!silentToast) {
          showToast(
            created
              ? `✅ 已收入上海错题系统（${payload.sub_category || "语文"}）`
              : `🔁 已累加错题次数（第 ${repeatCount} 次）：${payload.sub_category || "语文"}`
          );
        }
        return true;
      }
      serverOnline = false;
      updateDockUi();
      showToast(res?.error || "同步到本地错题系统失败", true);
      return false;
    } catch (err) {
      showToast("扩展通信异常，请刷新页面后重试", true);
      return false;
    }
  }

  // ---------- Challenge Question Extractor ----------
  function captureCurrentQuestionSnapshot() {
    const stemEl = document.querySelector(".learn_cont .learn_title .timu");
    if (!stemEl) return null;
    const stem = cleanText(stemEl.innerText);
    if (!stem) return null;

    const progress = cleanText(document.querySelector(".learn_cont .learn_title .yulie")?.innerText);
    const optionEls = Array.from(document.querySelectorAll(".learn_cont .learnei .daan .daanlist"));
    const options = optionEls.map((el) => cleanText(el.innerText)).filter(Boolean);
    const activeEl = document.querySelector(".learn_cont .learnei .daan .daanlist.active");
    const selectedText = cleanText(activeEl?.innerText);

    const snap = { progress, stem, options, selectedText, url: window.location.href };
    lastQuestionSnapshot = snap;
    return snap;
  }

  function matchOptionByLetter(options, rawAnswerText) {
    const letterMatch = String(rawAnswerText || "").match(/([A-Za-z])/);
    if (!letterMatch) return cleanText(rawAnswerText);
    const letter = letterMatch[1].toUpperCase();
    const matched = (options || []).find((opt) =>
      new RegExp(`^${letter}(?:[\\s\\.、:：]|$)`).test(opt.trim())
    );
    return matched || letter;
  }

  function readChallengeWrongPopupPayload() {
    const modal = document.querySelector(".tanchuang > .dacuo");
    if (!modal || !isElementVisible(modal)) return null;

    const trueEl = modal.querySelector(".truedaan");
    const rawTrue = cleanText(trueEl?.innerText);
    if (!rawTrue) return null;

    const explEl = modal.querySelector(".falsecont .falsecont_text");
    const rawExpl = cleanText(explEl?.innerText);

    const { params } = parseHashRoute();
    const typeId = params.get("type_id") || "";
    const groupId = params.get("group_id") || "";
    const levelTitle = decodeURIComponent(params.get("title") || "");
    const subCategory = CHALLENGE_TYPE_MAP[typeId] || "语文挑战";

    const snap = captureCurrentQuestionSnapshot() || lastQuestionSnapshot || {
      progress: "",
      stem: "",
      options: [],
      selectedText: "",
    };
    if (!snap.stem) return null;

    const correctAnswer = matchOptionByLetter(snap.options, rawTrue.replace(/^正确答案[:：]?\s*/i, ""));
    const headerTag = [subCategory, levelTitle, snap.progress].filter(Boolean).join(" · ");
    const optionsBlock = snap.options.length ? `\n${snap.options.join("\n")}` : "";
    const questionText = `[${headerTag}]\n${snap.stem}${optionsBlock}`;

    const studentAnswer = snap.selectedText || "（答错未捕获选项）";
    const externalKey = `zhwhxx:challenge:${typeId}:${groupId}:${snap.stem.slice(0, 80)}`;

    return {
      source: "zhwhxx",
      subject: "语文",
      sub_category: subCategory,
      question_text: questionText,
      student_answer: studentAnswer,
      correct_answer: correctAnswer,
      raw_explanation: rawExpl,
      error_type: subCategory.includes("成语")
        ? "词义成语误用"
        : subCategory.includes("汉字")
        ? "字音字形辨析"
        : subCategory.includes("诗词")
        ? "古诗文理解偏差"
        : subCategory.includes("名著") || subCategory.includes("常识")
        ? "文学常识记忆偏差"
        : "概念混淆",
      knowledge_points: [subCategory, levelTitle || "智慧文化通关挑战"].filter(Boolean),
      external_key: externalKey,
      source_url: window.location.href,
      archive_title: `智慧文化学习系统 · ${subCategory}`,
    };
  }

  // ---------- Knowledge / Flashcard Extractors ----------
  function extractWordDetailPayload() {
    const ch = cleanText(
      document.querySelector(".allusion_center_main .main_top_l .main_top_l_text")?.innerText
    );
    if (!ch) return null;
    const info = cleanText(
      document.querySelector(".allusion_center_main .main_top_l .main_top_l_info")?.innerText
    );
    const pinyin = cleanText(
      document.querySelector(".allusion_center_main .main_top_l .zy_bottom > uni-view")?.innerText
    );
    const activeTab = cleanText(
      document.querySelector(".main_bottom_content_nav > uni-view.active")?.innerText
    );
    const defText = cleanText(
      document.querySelector(".main_bottom_content .b_text_box uni-rich-text")?.innerText
    );
    const { params } = parseHashRoute();
    const refid = params.get("refid") || ch;

    return {
      source: "zhwhxx",
      subject: "语文",
      sub_category: "速斩生字",
      question_text: `【生字薄弱卡】${ch}${pinyin ? `\n${pinyin}` : ""}${info ? `\n${info}` : ""}`,
      student_answer: "标记为不会 / 需加强记忆",
      correct_answer: defText ? defText.slice(0, 500) : `${ch}（详见释义）`,
      raw_explanation: defText || info,
      error_type: "字音字形辨析",
      knowledge_points: ["速斩生字", `汉字：${ch}`],
      external_key: `zhwhxx:word:${refid}`,
      source_url: window.location.href,
      archive_title: "智慧文化学习系统 · 速斩生字本",
    };
  }

  function extractIdiomDetailPayload() {
    const title = cleanText(
      document.querySelector(".allusion_center_main .main_content_header > uni-view")?.innerText
    );
    if (!title) return null;
    const rows = Array.from(
      document.querySelectorAll(".allusion_center_main .main_content_text .main_content_text_item")
    )
      .map((row) => {
        const k = cleanText(row.querySelector(".main_content_text_item_title")?.innerText);
        const v = cleanText(row.querySelector(".main_content_text_item_info")?.innerText);
        return k || v ? `${k} ${v}`.trim() : "";
      })
      .filter(Boolean);

    const { params } = parseHashRoute();
    const id = params.get("id") || title;
    const detailStr = rows.join("\n");

    return {
      source: "zhwhxx",
      subject: "语文",
      sub_category: "成语典故",
      question_text: `【成语薄弱卡】${title}\n${detailStr}`,
      student_answer: "标记为不会 / 需掌握释义与出处",
      correct_answer: detailStr || title,
      raw_explanation: detailStr,
      error_type: "词义成语误用",
      knowledge_points: ["成语典故", title],
      external_key: `zhwhxx:idiom:${id}`,
      source_url: window.location.href,
      archive_title: "智慧文化学习系统 · 成语典故薄弱卡",
    };
  }

  function extractPoetryDetailPayload() {
    const panels = Array.from(document.querySelectorAll(".main_c_text")).filter(
      (el) => isElementVisible(el) && cleanText(el.innerText).length > 0
    );
    const panel = panels[0] || document.querySelector(".main_c_text");
    if (!panel) return null;

    const title = cleanText(panel.querySelector(".text_title")?.innerText);
    const author = cleanText(panel.querySelector(".text_info .text_info_title")?.innerText);
    const richBody = cleanText(panel.querySelector(".text_info .splrich")?.innerText);
    const fullBody = richBody || cleanText(panel.innerText);
    if (!title && !fullBody) return null;

    const activeTab = cleanText(
      document.querySelector(".main_left > .main_left_item_active")?.innerText
    ) || "正文";
    const { params } = parseHashRoute();
    const id = params.get("id") || title || "poem";

    return {
      source: "zhwhxx",
      subject: "语文",
      sub_category: "诗词歌赋",
      question_text: `【诗词薄弱卡 · ${activeTab}】${title || "古诗词"}${author ? `\n${author}` : ""}\n${fullBody.slice(0, 700)}`,
      student_answer: "标记为不会 / 背诵与赏析待巩固",
      correct_answer: fullBody.slice(0, 700),
      raw_explanation: `当前查看栏目：${activeTab}\n${fullBody}`,
      error_type: "古诗文理解偏差",
      knowledge_points: ["诗词歌赋", title || "古诗词背诵赏析"].filter(Boolean),
      external_key: `zhwhxx:poetry:${id}`,
      source_url: window.location.href,
      archive_title: "智慧文化学习系统 · 诗词歌赋薄弱卡",
    };
  }

  function extractClassicalDetailPayload() {
    const items = Array.from(document.querySelectorAll(".main_content > .main_content_item")).filter(
      (el) => isElementVisible(el) && cleanText(el.innerText).length > 0
    );
    const item = items[0] || document.querySelector(".main_content > .main_content_item");
    if (!item) return null;

    const title = cleanText(item.querySelector(".content_title")?.innerText);
    const sourceInfo = cleanText(item.querySelector(".content_title_two")?.innerText);
    const body = cleanText(item.querySelector(".indent_text")?.innerText) || cleanText(item.innerText);
    if (!title && !body) return null;

    const activeTab = cleanText(
      document.querySelector(".tab_list > .tab_list_item_active")?.innerText
    ) || "正文";
    const { params } = parseHashRoute();
    const xuhao = params.get("xuhao") || title || "classical";

    return {
      source: "zhwhxx",
      subject: "语文",
      sub_category: "文言名篇",
      question_text: `【文言薄弱卡 · ${activeTab}】${title || "文言名篇"}${sourceInfo ? `（${sourceInfo}）` : ""}\n${body.slice(0, 800)}`,
      student_answer: "标记为不会 / 实词虚词与译文待巩固",
      correct_answer: body.slice(0, 800),
      raw_explanation: `当前查看栏目：${activeTab}\n${body}`,
      error_type: "古诗文理解偏差",
      knowledge_points: ["文言名篇", title || "文言文阅读"].filter(Boolean),
      external_key: `zhwhxx:classical:${xuhao}`,
      source_url: window.location.href,
      archive_title: "智慧文化学习系统 · 文言名篇薄弱卡",
    };
  }

  function extractCurrentPagePayload() {
    const { route } = parseHashRoute();
    if (route.includes("/pages/accumulate/challengedetails")) {
      const popupPayload = readChallengeWrongPopupPayload();
      if (popupPayload) return popupPayload;
      const snap = captureCurrentQuestionSnapshot();
      if (snap && snap.stem) {
        const { params } = parseHashRoute();
        const typeId = params.get("type_id") || "";
        const groupId = params.get("group_id") || "";
        const levelTitle = decodeURIComponent(params.get("title") || "");
        const subCategory = CHALLENGE_TYPE_MAP[typeId] || "语文挑战";
        return {
          source: "zhwhxx",
          subject: "语文",
          sub_category: subCategory,
          question_text: `[${[subCategory, levelTitle, snap.progress].filter(Boolean).join(" · ")}]\n${snap.stem}${snap.options.length ? "\n" + snap.options.join("\n") : ""}`,
          student_answer: snap.selectedText || "手动收藏（尚未交卷判题）",
          correct_answer: "见后续 AI 精讲或原站核对",
          raw_explanation: "",
          error_type: "概念混淆",
          knowledge_points: [subCategory, levelTitle].filter(Boolean),
          external_key: `zhwhxx:challenge:${typeId}:${groupId}:${snap.stem.slice(0, 80)}`,
          source_url: window.location.href,
          archive_title: `智慧文化学习系统 · ${subCategory}`,
        };
      }
      return null;
    }
    if (route.includes("/pages/origin/word_d_info")) return extractWordDetailPayload();
    if (route.includes("/pages/origin/allusionInfo")) return extractIdiomDetailPayload();
    if (route.includes("/pages/poetry/tangPoetryInfo")) return extractPoetryDetailPayload();
    if (route.includes("/pages/classical/classical_info")) return extractClassicalDetailPayload();
    return null;
  }

  // ---------- Floating Dock UI ----------
  function getDockActionLabel(route) {
    if (route.includes("/pages/accumulate/challengedetails")) return "📥 收入当前错题";
    if (route.includes("/pages/origin/word_d_info")) return "📥 收入生字卡";
    if (route.includes("/pages/origin/allusionInfo")) return "📥 收入成语卡";
    if (route.includes("/pages/poetry/tangPoetryInfo")) return "📥 收入诗词卡";
    if (route.includes("/pages/classical/classical_info")) return "📥 收入文言卡";
    return "";
  }

  function ensureDock() {
    let dock = document.getElementById("cuoti-ext-dock");
    if (!dock) {
      dock = document.createElement("div");
      dock.id = "cuoti-ext-dock";
      dock.innerHTML = `
        <span class="cuoti-dot offline"></span>
        <span class="cuoti-label">上海错题系统未连接</span>
        <button type="button" class="cuoti-btn" style="display:none;">📥 收入错题本</button>
      `;
      document.body.appendChild(dock);

      dock.querySelector(".cuoti-btn").addEventListener("click", async () => {
        const payload = extractCurrentPagePayload();
        if (!payload) {
          showToast("当前页面未检测到可采集的题目或学习卡片", true);
          return;
        }
        await sendMistakeToLocal(payload, false);
      });
    }
    return dock;
  }

  function updateDockUi() {
    const dock = ensureDock();
    const { route } = parseHashRoute();
    const dot = dock.querySelector(".cuoti-dot");
    const label = dock.querySelector(".cuoti-label");
    const btn = dock.querySelector(".cuoti-btn");

    dot.className = serverOnline ? "cuoti-dot" : "cuoti-dot offline";
    const actionLabel = getDockActionLabel(route);
    if (actionLabel) {
      label.textContent = serverOnline ? "错题系统已连接" : "错题系统未启动";
      btn.style.display = "inline-block";
      btn.textContent = actionLabel;
    } else {
      label.textContent = serverOnline ? "错题助手待命中" : "本地错题系统未启动";
      btn.style.display = "none";
    }
  }

  // ---------- Event Listeners & Observer ----------
  document.addEventListener(
    "click",
    (e) => {
      const target = e.target;
      if (!(target instanceof Element)) return;

      const { route } = parseHashRoute();

      // 挑战答题区点击选项或确定前先更新当前题目快照
      if (route.includes("/pages/accumulate/challengedetails")) {
        if (target.closest(".daanlist") || target.closest(".queding")) {
          setTimeout(captureCurrentQuestionSnapshot, 20);
        }
        return;
      }

      // 知识卡片点击「不会」或生字详情「学」时自动采集
      if (!settings.autoCaptureUnknown) return;

      const isUnknownWordBtn =
        route.includes("/pages/origin/word_d_info") && target.closest(".list_btn > .yes_btn");
      const isUnknownCardBtn =
        (route.includes("/pages/origin/allusionInfo") ||
          route.includes("/pages/poetry/tangPoetryInfo") ||
          route.includes("/pages/classical/classical_info")) &&
        target.closest(".main_content_btns > .no_btn");

      if (isUnknownWordBtn || isUnknownCardBtn) {
        const payload = extractCurrentPagePayload();
        if (payload) {
          sendMistakeToLocal(payload, false);
        }
      }
    },
    true
  );

  const observer = new MutationObserver(() => {
    const { route } = parseHashRoute();
    if (!route.includes("/pages/accumulate/challengedetails")) {
      lastPopupSignature = "";
      return;
    }

    // 题目切换时刷新快照
    captureCurrentQuestionSnapshot();

    const modal = document.querySelector(".tanchuang > .dacuo");
    if (!modal || !isElementVisible(modal)) {
      lastPopupSignature = "";
      return;
    }

    if (!settings.autoCaptureChallenge) return;

    const payload = readChallengeWrongPopupPayload();
    if (!payload) return;

    const sig = `${payload.external_key}::${payload.student_answer}::${payload.correct_answer}`;
    if (sig === lastPopupSignature) return;
    lastPopupSignature = sig;

    sendMistakeToLocal(payload, false);
  });

  window.addEventListener("hashchange", () => {
    lastQuestionSnapshot = null;
    lastPopupSignature = "";
    updateDockUi();
  });

  chrome.storage.onChanged.addListener((changes) => {
    for (const [k, v] of Object.entries(changes)) {
      settings[k] = v.newValue;
    }
    if (changes.serverUrl) {
      checkServerHealth();
    }
  });

  (async function init() {
    await refreshSettings();
    ensureDock();
    updateDockUi();
    await checkServerHealth();
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      characterData: true,
    });
  })();
})();
