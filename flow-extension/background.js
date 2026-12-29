const DEFAULT_SETTINGS = {
  ytUrl: "http://127.0.0.1:8765",
  ytPin: "",
  igUrl: "http://127.0.0.1:8766",
  igPin: "",
  ttUrl: "http://127.0.0.1:8767",
  ttPin: "",
  autoSaveToBrowser: true
};

const TERMINAL_STATUSES = new Set(["Concluído", "Cancelado", "Erro"]);
const STORAGE_JOBS_KEY = "flowTrackedJobs";
const memoryJobs = new Map();
const activeKeepalivePorts = new Set();
let pollTimer = null;
let pollInFlight = false;

function normalizeBaseUrl(raw) {
  let clean = String(raw || "").trim().replace(/\/+$/, "");
  try {
    const u = new URL(clean);
    if (u.hostname === "localhost" || u.hostname === "::1" || u.hostname === "[::1]") {
      u.hostname = "127.0.0.1";
      clean = u.toString().replace(/\/+$/, "");
    }
  } catch (_e) {}
  return clean;
}

async function getSettings() {
  const stored = await chrome.storage.local.get(DEFAULT_SETTINGS);
  return {
    ytUrl: normalizeBaseUrl(stored.ytUrl || DEFAULT_SETTINGS.ytUrl),
    ytPin: String(stored.ytPin || "").trim(),
    igUrl: normalizeBaseUrl(stored.igUrl || DEFAULT_SETTINGS.igUrl),
    igPin: String(stored.igPin || "").trim(),
    ttUrl: normalizeBaseUrl(stored.ttUrl || DEFAULT_SETTINGS.ttUrl),
    ttPin: String(stored.ttPin || "").trim(),
    autoSaveToBrowser: stored.autoSaveToBrowser !== false
  };
}

function getServiceConfig(settings, service) {
  if (service === "ig") {
    return {
      baseUrl: settings.igUrl,
      pin: settings.igPin,
      pinHeader: "X-Instaflow-Pin",
      label: "InstaFlow (Instagram)"
    };
  }
  if (service === "tt") {
    return {
      baseUrl: settings.ttUrl,
      pin: settings.ttPin,
      pinHeader: "X-Tikflow-Pin",
      label: "TikFlow (TikTok)"
    };
  }
  return {
    baseUrl: settings.ytUrl,
    pin: settings.ytPin,
    pinHeader: "X-TubeFlow-Pin",
    label: "TubeFlow (YouTube)"
  };
}

function buildDownloadUrl(baseUrl, pin, path) {
  const url = `${baseUrl}${path}`;
  if (!pin) return url;
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}pin=${encodeURIComponent(pin)}`;
}

async function apiRequest(service, path, options = {}) {
  const settings = await getSettings();
  const cfg = getServiceConfig(settings, service);
  const headers = Object.assign(
    { "Content-Type": "application/json" },
    options.headers || {}
  );
  if (cfg.pin) {
    headers[cfg.pinHeader] = cfg.pin;
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), options.timeoutMs || 15000);

  let response;
  try {
    response = await fetch(`${cfg.baseUrl}${path}`, {
      method: options.method || "GET",
      headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
      signal: controller.signal
    });
  } catch (networkErr) {
    clearTimeout(timer);
    const err = new Error(
      networkErr && networkErr.name === "AbortError"
        ? `${cfg.label} demorou para responder em ${cfg.baseUrl}.`
        : `${cfg.label} offline em ${cfg.baseUrl}. Rode INSTALAR.bat (1ª vez) e INICIAR_SERVIDORES.bat no PC (ou ajuste o servidor na aba Config).`
    );
    err.isNetwork = true;
    throw err;
  } finally {
    clearTimeout(timer);
  }

  if (response.status === 401) {
    const err = new Error(`PIN incorreto para ${cfg.label}. Ajuste o PIN nas configurações da extensão.`);
    err.status = 401;
    throw err;
  }
  if (!response.ok) {
    let detail = `Erro ${response.status}`;
    try {
      const payload = await response.json();
      if (payload && payload.detail) detail = payload.detail;
    } catch (_e) {}
    const err = new Error(detail);
    err.status = response.status;
    throw err;
  }

  try {
    return await response.json();
  } catch (_parseErr) {
    const err = new Error(
      `Resposta inválida de ${cfg.label} em ${cfg.baseUrl} (outro programa pode estar usando a porta).`
    );
    err.status = response.status;
    throw err;
  }
}

async function loadTrackedJobs() {
  try {
    if (chrome.storage.local) {
      const data = await chrome.storage.local.get({ [STORAGE_JOBS_KEY]: {} });
      const stored = data[STORAGE_JOBS_KEY];
      if (stored && typeof stored === "object" && Object.keys(stored).length > 0) {
        return stored;
      }
    }
  } catch (_e) {}
  try {
    if (chrome.storage.session) {
      const data = await chrome.storage.session.get({ trackedJobs: {} });
      if (data.trackedJobs && Object.keys(data.trackedJobs).length > 0) {
        return data.trackedJobs;
      }
    }
  } catch (_e) {}
  return Object.fromEntries(memoryJobs.entries());
}

async function saveTrackedJobs(jobsObj) {
  memoryJobs.clear();
  for (const [k, v] of Object.entries(jobsObj)) {
    memoryJobs.set(k, v);
  }
  try {
    if (chrome.storage.local) {
      await chrome.storage.local.set({ [STORAGE_JOBS_KEY]: jobsObj });
    }
  } catch (_e) {}
  try {
    if (chrome.storage.session) {
      await chrome.storage.session.set({ trackedJobs: jobsObj });
    }
  } catch (_e) {}
}

function isLocalHostUrl(rawUrl) {
  try {
    const u = new URL(rawUrl);
    return ["127.0.0.1", "localhost", "::1", "[::1]"].includes(u.hostname);
  } catch (_e) {
    return false;
  }
}

function formatNetscapeCookies(cookies) {
  const lines = ["# Netscape HTTP Cookie File"];
  for (const c of cookies) {
    const domain = String(c.domain || "");
    if (!domain) continue;
    const includeSubdomains = domain.startsWith(".") ? "TRUE" : "FALSE";
    const path = String(c.path || "/");
    const secure = c.secure ? "TRUE" : "FALSE";
    const expiry = c.expirationDate ? Math.floor(c.expirationDate) : 0;
    const name = String(c.name || "");
    const value = String(c.value || "");
    if (!name) continue;
    lines.push([domain, includeSubdomains, path, secure, String(expiry), name, value].join("\t"));
  }
  return lines.join("\n");
}

async function syncInstagramCookies() {
  const settings = await getSettings();
  if (!isLocalHostUrl(settings.igUrl)) {
    throw new Error("Por segurança, a sincronização automática só é permitida para servidor local (127.0.0.1/localhost).");
  }
  if (!chrome.cookies) {
    throw new Error("Permissão de cookies indisponível no navegador.");
  }
  const cookies = await chrome.cookies.getAll({ domain: "instagram.com" });
  const hasSession = cookies.some((c) => c.name === "sessionid" && Boolean(c.value));
  if (!hasSession) {
    throw new Error("Nenhuma conta do Instagram logada nesta janela do Chrome. Faça login no Instagram primeiro.");
  }
  const cookiesTxt = formatNetscapeCookies(cookies);
  try {
    return await apiRequest("ig", "/api/cookies/sync", {
      method: "POST",
      body: { cookies_txt: cookiesTxt }
    });
  } catch (err) {
    if (err && err.status === 404) {
      throw new Error(
        "Servidor InstaFlow (:8766) desatualizado. Atualize a pasta pelo GitHub e execute INICIAR_SERVIDORES.bat."
      );
    }
    throw err;
  }
}

async function syncYouTubeCookies() {
  const settings = await getSettings();
  if (!isLocalHostUrl(settings.ytUrl)) {
    throw new Error("Por segurança, a sincronização automática só é permitida para servidor local (127.0.0.1/localhost).");
  }
  if (!chrome.cookies) {
    throw new Error("Permissão de cookies indisponível no navegador.");
  }
  const cookies = await chrome.cookies.getAll({ domain: "youtube.com" });
  const authNames = new Set([
    "SID",
    "HSID",
    "SSID",
    "APISID",
    "SAPISID",
    "__Secure-1PSID",
    "__Secure-3PSID",
    "LOGIN_INFO"
  ]);
  const hasSession = cookies.some((c) => authNames.has(c.name) && Boolean(c.value));
  if (!hasSession) {
    throw new Error(
      "Nenhuma conta do YouTube logada nesta janela do Chrome. Abra youtube.com, faça login no Google e clique novamente."
    );
  }
  const cookiesTxt = formatNetscapeCookies(cookies);
  try {
    return await apiRequest("yt", "/api/cookies/sync", {
      method: "POST",
      body: { cookies_txt: cookiesTxt }
    });
  } catch (err) {
    if (err && err.status === 404) {
      throw new Error(
        "Servidor TubeFlow (:8765) está rodando numa versão antiga sem /api/cookies/sync. Atualize os arquivos do GitHub na mesma pasta e execute INICIAR_SERVIDORES.bat."
      );
    }
    throw err;
  }
}

async function enqueueAndTrackDownload(service, payload, tabId) {
  const task = await apiRequest(service, "/api/downloads", {
    method: "POST",
    body: payload,
    timeoutMs: 25000
  });
  const jobs = await loadTrackedJobs();
  jobs[`${service}:${task.task_id}`] = {
    service,
    taskId: task.task_id,
    tabId,
    payload,
    title: task.title || payload.url,
    lastStatus: task.status,
    savedToBrowser: false,
    pollErrors: 0,
    createdAt: Date.now()
  };
  await saveTrackedJobs(jobs);
  startPolling();
  notifyTab(tabId, {
    type: "FLOW_JOB_UPDATE",
    service,
    task
  });
  return task;
}

function notifyTab(tabId, message) {
  if (!tabId) return;
  chrome.tabs.sendMessage(tabId, message).catch(() => {});
}

async function probeDownloadReady(downloadUrl, cfg) {
  const headers = { Range: "bytes=0-0" };
  if (cfg.pin) headers[cfg.pinHeader] = cfg.pin;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 12000);
  try {
    const resp = await fetch(downloadUrl, { method: "GET", headers, signal: controller.signal });
    const ctype = (resp.headers.get("content-type") || "").toLowerCase();
    if (!resp.ok && resp.status !== 416) {
      let detail = `Erro ${resp.status} ao baixar arquivo do servidor.`;
      try {
        if (ctype.includes("json")) {
          const data = await resp.json();
          if (data && data.detail) detail = data.detail;
        }
      } catch (_e) {}
      throw new Error(detail);
    }
    if (ctype.includes("application/json")) {
      throw new Error("Servidor retornou JSON inesperado em vez do arquivo de mídia.");
    }
  } finally {
    clearTimeout(timer);
  }
}

async function triggerBrowserDownload(service, taskId, fileIndex = null) {
  if (!taskId) {
    throw new Error("ID da tarefa ausente para download no navegador.");
  }
  const settings = await getSettings();
  const cfg = getServiceConfig(settings, service);
  const path =
    fileIndex === null || fileIndex === undefined
      ? `/api/tasks/${encodeURIComponent(taskId)}/download`
      : `/api/tasks/${encodeURIComponent(taskId)}/files/${Number(fileIndex)}`;
  const downloadUrl = buildDownloadUrl(cfg.baseUrl, cfg.pin, path);
  await probeDownloadReady(downloadUrl, cfg);
  return chrome.downloads.download({
    url: downloadUrl,
    conflictAction: "uniquify",
    saveAs: false
  });
}

function schedulePruneJob(key) {
  setTimeout(async () => {
    const latest = await loadTrackedJobs();
    if (latest[key]) {
      delete latest[key];
      await saveTrackedJobs(latest);
    }
  }, 15000);
}

async function pollTrackedJobs() {
  if (pollInFlight) return;
  pollInFlight = true;
  try {
    const jobs = await loadTrackedJobs();
    const entries = Object.entries(jobs);
    if (entries.length === 0) {
      stopPolling();
      return;
    }

    // Keep MV3 Service Worker active cleanly while jobs run
    try {
      chrome.runtime.getPlatformInfo(() => {});
    } catch (_e) {}

    const settings = await getSettings();
    let changed = false;
    let hasActive = false;

    for (const [key, job] of entries) {
      if (TERMINAL_STATUSES.has(job.lastStatus)) {
        continue;
      }
      hasActive = true;
      try {
        const task = await apiRequest(job.service, `/api/tasks/${encodeURIComponent(job.taskId)}`);
        job.lastStatus = task.status;
        job.title = task.title || job.title;
        job.pollErrors = 0;
        changed = true;

        const needsCookies =
          task.status === "Erro" &&
          ((job.service === "ig" &&
            /sess[aã]o|login|cookies|resposta vazia/i.test(task.error_message || "")) ||
            (job.service === "yt" &&
              /not a bot|confirm.*bot|sign in|confirma[cç][aã]o de conta|cookies|autentica[cç][aã]o|login|sess[aã]o/i.test(
                task.error_message || ""
              )));

        notifyTab(job.tabId, {
          type: "FLOW_JOB_UPDATE",
          service: job.service,
          task,
          needsCookies,
          retryPayload: task.status === "Erro" ? job.payload : null
        });

        if (task.status === "Concluído" && !job.savedToBrowser) {
          job.savedToBrowser = true;
          if (settings.autoSaveToBrowser && task.files && task.files.length > 0) {
            try {
              await triggerBrowserDownload(job.service, task.task_id || job.taskId);
            } catch (dlErr) {
              notifyTab(job.tabId, {
                type: "FLOW_JOB_UPDATE",
                service: job.service,
                retryPayload: job.payload,
                task: Object.assign({}, task, {
                  status: "Erro",
                  error_message: `Arquivo pronto no servidor, mas o navegador falhou ao salvar: ${dlErr.message || dlErr}`
                })
              });
            }
          }
          try {
            chrome.notifications.create(`flow-${task.task_id}`, {
              type: "basic",
              iconUrl: "icons/icon128.png",
              title:
                job.service === "ig"
                  ? "InstaFlow — Concluído"
                  : job.service === "tt"
                    ? "TikFlow — Concluído"
                    : "TubeFlow — Concluído",
              message: `${task.title || "Mídia"} pronta e salva nos Downloads.`
            });
          } catch (_nErr) {}
        }

        if (TERMINAL_STATUSES.has(task.status)) {
          schedulePruneJob(key);
        }
      } catch (err) {
        job.pollErrors = (job.pollErrors || 0) + 1;
        changed = true;
        const missingOnServer = err && err.status === 404 && job.pollErrors >= 2;
        const networkDropped = job.pollErrors >= 15;
        if (missingOnServer || networkDropped) {
          job.lastStatus = "Erro";
          const reason = missingOnServer
            ? "O servidor local reiniciou durante o download. Tente novamente."
            : (err && err.message) || "Conexão com o servidor local caiu durante o download.";
          notifyTab(job.tabId, {
            type: "FLOW_JOB_UPDATE",
            service: job.service,
            retryPayload: job.payload,
            task: {
              task_id: job.taskId,
              url: job.payload ? job.payload.url : "",
              title: job.title,
              status: "Erro",
              progress: 0,
              error_message: reason
            }
          });
          schedulePruneJob(key);
        }
      }
    }

    if (changed) {
      await saveTrackedJobs(jobs);
    }
    if (!hasActive) {
      stopPolling();
    }
  } finally {
    pollInFlight = false;
  }
}

function startPolling() {
  if (!pollTimer) {
    pollTimer = setInterval(pollTrackedJobs, 950);
  }
  try {
    chrome.alarms.create("flow-poll", { periodInMinutes: 0.5 });
  } catch (_e) {}
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  try {
    chrome.alarms.clear("flow-poll");
  } catch (_e) {}
}

async function resumePendingPolling() {
  const jobs = await loadTrackedJobs();
  const hasActive = Object.values(jobs).some((j) => j && !TERMINAL_STATUSES.has(j.lastStatus));
  if (hasActive) {
    startPolling();
    pollTrackedJobs();
  }
}

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "flow-poll") {
    resumePendingPolling();
  }
});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "flow-keepalive") return;
  activeKeepalivePorts.add(port);
  port.onMessage.addListener(() => {
    resumePendingPolling();
  });
  port.onDisconnect.addListener(() => {
    activeKeepalivePorts.delete(port);
  });
});

chrome.runtime.onStartup.addListener(() => {
  resumePendingPolling();
});

resumePendingPolling();

async function checkServiceHealth(service) {
  try {
    const health = await apiRequest(service, "/api/health", { timeoutMs: 3500 });
    if (!health || typeof health.app_name !== "string") {
      return {
        online: false,
        error: "Resposta inesperada na porta configurada.",
        health: null,
        options: null
      };
    }
    let options = null;
    try {
      options = await apiRequest(service, "/api/options", { timeoutMs: 3500 });
    } catch (optErr) {
      return { online: true, authError: optErr.message, health, options: null };
    }
    return { online: true, authError: null, health, options };
  } catch (err) {
    return { online: false, error: err.message, health: null, options: null };
  }
}

async function reinjectContentScriptsIntoOpenTabs() {
  if (!chrome.scripting) return;
  const targets = [
    {
      patterns: [
        "https://www.youtube.com/*",
        "https://m.youtube.com/*",
        "https://music.youtube.com/*"
      ],
      files: ["content/shared.js", "content/youtube.js"]
    },
    {
      patterns: ["https://www.instagram.com/*", "https://m.instagram.com/*"],
      files: ["content/shared.js", "content/instagram.js"]
    },
    {
      patterns: ["https://tiktok.com/*", "https://*.tiktok.com/*"],
      files: ["content/shared.js", "content/tiktok.js"]
    }
  ];

  for (const target of targets) {
    try {
      const tabs = await chrome.tabs.query({ url: target.patterns });
      for (const tab of tabs) {
        if (!tab || !tab.id) continue;
        chrome.scripting
          .insertCSS({ target: { tabId: tab.id }, files: ["content/overlay.css"] })
          .catch(() => {});
        chrome.scripting
          .executeScript({ target: { tabId: tab.id }, files: target.files })
          .catch(() => {});
      }
    } catch (_err) {}
  }
}

chrome.runtime.onInstalled.addListener(() => {
  reinjectContentScriptsIntoOpenTabs();
  resumePendingPolling();
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    switch (msg.type) {
      case "FLOW_GET_SETTINGS": {
        sendResponse({ ok: true, settings: await getSettings() });
        break;
      }
      case "FLOW_SAVE_SETTINGS": {
        const incoming = msg.settings || {};
        const next = {
          ytUrl: normalizeBaseUrl(incoming.ytUrl || DEFAULT_SETTINGS.ytUrl),
          ytPin: String(incoming.ytPin || "").trim(),
          igUrl: normalizeBaseUrl(incoming.igUrl || DEFAULT_SETTINGS.igUrl),
          igPin: String(incoming.igPin || "").trim(),
          ttUrl: normalizeBaseUrl(incoming.ttUrl || DEFAULT_SETTINGS.ttUrl),
          ttPin: String(incoming.ttPin || "").trim(),
          autoSaveToBrowser: incoming.autoSaveToBrowser !== false
        };
        await chrome.storage.local.set(next);
        sendResponse({ ok: true, settings: next });
        break;
      }
      case "FLOW_CHECK_HEALTH": {
        const [yt, ig, tt] = await Promise.all([
          checkServiceHealth("yt"),
          checkServiceHealth("ig"),
          checkServiceHealth("tt")
        ]);
        sendResponse({ ok: true, yt, ig, tt });
        break;
      }
      case "FLOW_ANALYZE": {
        const data = await apiRequest(msg.service, "/api/analyze", {
          method: "POST",
          body: { url: msg.url },
          timeoutMs: 30000
        });
        sendResponse({ ok: true, data });
        break;
      }
      case "FLOW_START_DOWNLOAD": {
        const tabId = msg.tabId ?? sender?.tab?.id ?? null;
        const task = await enqueueAndTrackDownload(msg.service, msg.payload, tabId);
        sendResponse({ ok: true, task });
        break;
      }
      case "FLOW_SYNC_IG_COOKIES": {
        const result = await syncInstagramCookies();
        sendResponse({ ok: true, result });
        break;
      }
      case "FLOW_CLEAR_IG_COOKIES": {
        const result = await apiRequest("ig", "/api/cookies/sync", { method: "DELETE" });
        sendResponse({ ok: true, result });
        break;
      }
      case "FLOW_SYNC_YT_COOKIES": {
        const result = await syncYouTubeCookies();
        sendResponse({ ok: true, result });
        break;
      }
      case "FLOW_CLEAR_YT_COOKIES": {
        const result = await apiRequest("yt", "/api/cookies/sync", { method: "DELETE" });
        sendResponse({ ok: true, result });
        break;
      }
      case "FLOW_RETRY_WITH_COOKIES": {
        const targetSvc = msg.service === "yt" ? "yt" : "ig";
        if (targetSvc === "yt") {
          await syncYouTubeCookies();
        } else {
          await syncInstagramCookies();
        }
        const tabId = msg.tabId ?? sender?.tab?.id ?? null;
        const task = await enqueueAndTrackDownload(targetSvc, msg.payload, tabId);
        sendResponse({ ok: true, task });
        break;
      }
      case "FLOW_GET_TASKS": {
        const data = await apiRequest(msg.service, "/api/tasks", { timeoutMs: 8000 });
        sendResponse({ ok: true, tasks: data.tasks || [] });
        break;
      }
      case "FLOW_CANCEL_TASK": {
        const task = await apiRequest(
          msg.service,
          `/api/tasks/${encodeURIComponent(msg.taskId)}/cancel`,
          { method: "POST" }
        );
        sendResponse({ ok: true, task });
        break;
      }
      case "FLOW_SAVE_FILE": {
        const downloadId = await triggerBrowserDownload(
          msg.service,
          msg.taskId,
          msg.fileIndex
        );
        sendResponse({ ok: true, downloadId });
        break;
      }
      case "FLOW_RESUME_POLL": {
        await resumePendingPolling();
        sendResponse({ ok: true });
        break;
      }
      default:
        sendResponse({ ok: false, error: "Ação desconhecida." });
    }
  })().catch((err) => {
    sendResponse({ ok: false, error: err.message || String(err) });
  });
  return true;
});
