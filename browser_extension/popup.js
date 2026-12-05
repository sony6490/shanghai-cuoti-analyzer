const $ = (id) => document.getElementById(id);

async function refreshStatus(serverUrl) {
  const res = await chrome.runtime.sendMessage({ type: "CHECK_HEALTH", serverUrl });
  const dot = $("statusDot");
  const text = $("statusText");
  const grade = $("gradeText");

  if (res && res.ok && res.data) {
    dot.className = "dot online";
    text.textContent = "已连接本地错题系统";
    const st = res.data.stats || {};
    grade.textContent = `当前年级：${res.data.current_grade_name || res.data.current_grade} · 累计错题 ${st.mistake_count || 0} 道 · 大模型${res.data.llm_ready ? "已就绪" : "未配置"}`;
  } else {
    dot.className = "dot";
    text.textContent = "未连接到本地服务";
    grade.textContent = res?.error || "请先双击「启动错题分析系统.bat」";
  }
}

async function init() {
  const res = await chrome.runtime.sendMessage({ type: "GET_SETTINGS" });
  const cfg = res?.settings || {};
  $("serverUrlInput").value = cfg.serverUrl || "http://127.0.0.1:8765";
  $("chkChallenge").checked = cfg.autoCaptureChallenge !== false;
  $("chkUnknown").checked = cfg.autoCaptureUnknown !== false;
  $("chkEnrich").checked = Boolean(cfg.autoEnrich);
  $("countBadge").textContent = `已采 ${cfg.importedCount || 0} 条`;

  await refreshStatus(cfg.serverUrl);

  const saveToggle = async (patch) => {
    await chrome.runtime.sendMessage({ type: "SAVE_SETTINGS", patch });
  };

  $("chkChallenge").addEventListener("change", (e) =>
    saveToggle({ autoCaptureChallenge: e.target.checked })
  );
  $("chkUnknown").addEventListener("change", (e) =>
    saveToggle({ autoCaptureUnknown: e.target.checked })
  );
  $("chkEnrich").addEventListener("change", (e) =>
    saveToggle({ autoEnrich: e.target.checked })
  );

  $("btnSaveUrl").addEventListener("click", async () => {
    const url = $("serverUrlInput").value.trim() || "http://127.0.0.1:8765";
    const saved = await chrome.runtime.sendMessage({
      type: "SAVE_SETTINGS",
      patch: { serverUrl: url },
    });
    $("serverUrlInput").value = saved.settings.serverUrl;
    await refreshStatus(saved.settings.serverUrl);
  });

  $("btnOpenSystem").addEventListener("click", () => {
    const url = ($("serverUrlInput").value.trim() || "http://127.0.0.1:8765").replace(/\/+$/, "");
    chrome.tabs.create({ url: `${url}/` });
  });
}

init();
