const DEFAULT_SETTINGS = {
  serverUrl: "http://127.0.0.1:8765",
  autoCaptureChallenge: true,
  autoCaptureUnknown: true,
  autoEnrich: false,
  importedCount: 0,
};

async function getSettings() {
  const stored = await chrome.storage.local.get(Object.keys(DEFAULT_SETTINGS));
  return { ...DEFAULT_SETTINGS, ...stored };
}

function normalizeServerUrl(url) {
  return String(url || DEFAULT_SETTINGS.serverUrl)
    .trim()
    .replace(/\/+$/, "");
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  (async () => {
    if (!message || !message.type) {
      sendResponse({ ok: false, error: "未知消息类型" });
      return;
    }

    if (message.type === "GET_SETTINGS") {
      const settings = await getSettings();
      sendResponse({ ok: true, settings });
      return;
    }

    if (message.type === "SAVE_SETTINGS") {
      const current = await getSettings();
      const next = {
        ...current,
        ...(message.patch || {}),
      };
      next.serverUrl = normalizeServerUrl(next.serverUrl);
      await chrome.storage.local.set(next);
      sendResponse({ ok: true, settings: next });
      return;
    }

    if (message.type === "CHECK_HEALTH") {
      const settings = await getSettings();
      const base = normalizeServerUrl(message.serverUrl || settings.serverUrl);
      try {
        const res = await fetch(`${base}/api/health`, { method: "GET" });
        const data = await res.json();
        sendResponse({ ok: res.ok && Boolean(data.ok), data });
      } catch (err) {
        sendResponse({
          ok: false,
          error: `无法连接 ${base}（请确认已运行「启动错题分析系统.bat」）`,
        });
      }
      return;
    }

    if (message.type === "IMPORT_MISTAKE") {
      const settings = await getSettings();
      const base = normalizeServerUrl(settings.serverUrl);
      const payload = {
        ...(message.payload || {}),
        auto_enrich: Boolean(settings.autoEnrich),
      };
      try {
        const res = await fetch(`${base}/api/mistakes/import-structured`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          sendResponse({
            ok: false,
            error: data.error || `入库失败 (${res.status})`,
          });
          return;
        }
        if (data.created) {
          await chrome.storage.local.set({
            importedCount: Number(settings.importedCount || 0) + 1,
          });
        }
        sendResponse({ ok: true, data });
      } catch (err) {
        sendResponse({
          ok: false,
          error: `无法连接本地错题系统 (${base})，请先启动服务端`,
        });
      }
      return;
    }

    sendResponse({ ok: false, error: `不支持的操作: ${message.type}` });
  })();
  return true;
});
