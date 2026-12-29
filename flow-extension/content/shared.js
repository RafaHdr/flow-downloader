(() => {
  const runtimeId = typeof chrome !== "undefined" && chrome.runtime ? chrome.runtime.id : null;
  if (!runtimeId) return;

  if (window.FlowTabBridge && window.FlowTabBridge.runtimeId === runtimeId) {
    return;
  }

  if (Array.isArray(window.__flowTabCleanups)) {
    while (window.__flowTabCleanups.length) {
      const fn = window.__flowTabCleanups.pop();
      try {
        fn();
      } catch (_e) {}
    }
  } else {
    window.__flowTabCleanups = [];
  }

  const toastCards = new Map();
  let keepalivePort = null;
  let keepaliveTimer = null;

  function registerCleanup(fn) {
    if (typeof fn === "function") {
      window.__flowTabCleanups.push(fn);
    }
  }

  function isRuntimeValid() {
    try {
      return Boolean(typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.id);
    } catch (_e) {
      return false;
    }
  }

  function isInvalidatedError(err) {
    const msg = err && err.message ? err.message : String(err || "");
    return /Extension context invalidated|context invalidated|EXTENSION_CONTEXT_INVALIDATED/i.test(msg);
  }

  function stopKeepalive() {
    if (keepaliveTimer !== null) {
      clearInterval(keepaliveTimer);
      keepaliveTimer = null;
    }
    if (keepalivePort) {
      try {
        keepalivePort.disconnect();
      } catch (_e) {}
      keepalivePort = null;
    }
  }

  function syncKeepalive() {
    let hasActive = false;
    for (const entry of toastCards.values()) {
      if (entry && entry.active) {
        hasActive = true;
        break;
      }
    }
    if (!hasActive || !isRuntimeValid()) {
      stopKeepalive();
      return;
    }
    if (!keepalivePort) {
      try {
        keepalivePort = chrome.runtime.connect({ name: "flow-keepalive" });
        keepalivePort.onDisconnect.addListener(() => {
          keepalivePort = null;
          setTimeout(() => {
            if (isRuntimeValid()) syncKeepalive();
          }, 900);
        });
      } catch (_e) {
        keepalivePort = null;
      }
    }
    if (keepaliveTimer === null) {
      keepaliveTimer = setInterval(() => {
        if (!isRuntimeValid()) {
          stopKeepalive();
          return;
        }
        if (!keepalivePort) {
          syncKeepalive();
          return;
        }
        try {
          keepalivePort.postMessage({ type: "KEEPALIVE_PING" });
        } catch (_e) {
          keepalivePort = null;
        }
      }, 14000);
    }
  }

  registerCleanup(stopKeepalive);

  async function sendMessageSafe(payload) {
    if (!isRuntimeValid()) {
      throw new Error("EXTENSION_CONTEXT_INVALIDATED");
    }
    try {
      return await chrome.runtime.sendMessage(payload);
    } catch (err) {
      if (isInvalidatedError(err)) {
        throw new Error("EXTENSION_CONTEXT_INVALIDATED");
      }
      throw err;
    }
  }

  function ensureToastHost() {
    let host = document.getElementById("flow-dl-toast-host");
    if (!host) {
      host = document.createElement("div");
      host.id = "flow-dl-toast-host";
      document.documentElement.appendChild(host);
    }
    return host;
  }

  function removeCard(key) {
    const entry = toastCards.get(key);
    if (!entry) return;
    if (entry.autoHideTimer) clearTimeout(entry.autoHideTimer);
    entry.el.remove();
    toastCards.delete(key);
    syncKeepalive();
  }

  function upsertCard(
    key,
    { service, title, statusText, progress, isError, isDone, taskId, needsCookies, needsReload, retryPayload }
  ) {
    const host = ensureToastHost();
    let entry = toastCards.get(key);
    if (!entry) {
      const card = document.createElement("div");
      card.className = "flow-toast-card";

      const top = document.createElement("div");
      top.className = "flow-toast-top";

      const titleEl = document.createElement("div");
      titleEl.className = "flow-toast-title";

      const closeBtn = document.createElement("button");
      closeBtn.className = "flow-toast-close";
      closeBtn.type = "button";
      closeBtn.textContent = "×";
      closeBtn.addEventListener("click", () => removeCard(key));

      top.append(titleEl, closeBtn);

      const bar = document.createElement("div");
      bar.className = "flow-toast-bar";
      const fill = document.createElement("div");
      fill.className = `flow-toast-fill ${service === "ig" ? "ig" : service === "tt" ? "tt" : ""}`;
      bar.appendChild(fill);

      const meta = document.createElement("div");
      meta.className = "flow-toast-meta";

      const actions = document.createElement("div");
      actions.className = "flow-toast-actions";

      card.append(top, bar, meta, actions);
      host.appendChild(card);

      entry = { el: card, titleEl, fill, meta, actions, autoHideTimer: null, active: false };
      toastCards.set(key, entry);
    }

    entry.active = !isDone && !isError;
    entry.titleEl.textContent = title;
    entry.meta.textContent = statusText;
    entry.meta.className = `flow-toast-meta${isError ? " error" : isDone ? " done" : ""}`;
    entry.fill.style.width = `${Math.round(Math.max(0, Math.min(1, progress || 0)) * 100)}%`;
    entry.fill.className = `flow-toast-fill ${service === "ig" ? "ig" : service === "tt" ? "tt" : ""}${isDone ? " done" : ""}`;

    entry.actions.replaceChildren();
    if (needsReload) {
      const reloadBtn = document.createElement("button");
      reloadBtn.className = "flow-toast-btn";
      reloadBtn.style.background = "#e11d48";
      reloadBtn.style.color = "#ffffff";
      reloadBtn.type = "button";
      reloadBtn.textContent = "Recarregar Aba (F5)";
      reloadBtn.addEventListener("click", () => window.location.reload());
      entry.actions.appendChild(reloadBtn);
    } else if (taskId && !isDone && !isError) {
      const cancelBtn = document.createElement("button");
      cancelBtn.className = "flow-toast-btn";
      cancelBtn.type = "button";
      cancelBtn.textContent = "Cancelar";
      cancelBtn.addEventListener("click", () => {
        sendMessageSafe({ type: "FLOW_CANCEL_TASK", service, taskId }).catch(() => {
          showReloadToast(service);
        });
      });
      entry.actions.appendChild(cancelBtn);
    } else if (taskId && isDone) {
      const saveBtn = document.createElement("button");
      saveBtn.className = "flow-toast-btn";
      saveBtn.type = "button";
      saveBtn.textContent = "Salvar novamente";
      saveBtn.addEventListener("click", () => {
        sendMessageSafe({ type: "FLOW_SAVE_FILE", service, taskId }).catch(() => {
          showReloadToast(service);
        });
      });
      entry.actions.appendChild(saveBtn);
    } else if (isError && needsCookies && retryPayload) {
      const btnLabel = service === "yt" ? "Conectar Sessão YT e Tentar" : "Conectar Sessão IG e Tentar";
      const retryBtn = document.createElement("button");
      retryBtn.className = "flow-toast-btn";
      retryBtn.style.background = service === "yt" ? "#e11d48" : "#e1306c";
      retryBtn.style.color = "#ffffff";
      retryBtn.type = "button";
      retryBtn.textContent = btnLabel;
      retryBtn.addEventListener("click", async () => {
        retryBtn.disabled = true;
        retryBtn.textContent = "Conectando...";
        try {
          const resp = await sendMessageSafe({
            type: "FLOW_RETRY_WITH_COOKIES",
            service: service === "yt" ? "yt" : "ig",
            payload: retryPayload
          });
          if (!resp || !resp.ok) {
            throw new Error((resp && resp.error) || "Falha ao conectar sessão.");
          }
          removeCard(key);
        } catch (err) {
          if (isInvalidatedError(err)) {
            removeCard(key);
            showReloadToast(service);
            return;
          }
          retryBtn.disabled = false;
          retryBtn.textContent = btnLabel;
          entry.meta.textContent = err.message || String(err);
        }
      });
      entry.actions.appendChild(retryBtn);
    } else if (isError && retryPayload) {
      const retryBtn = document.createElement("button");
      retryBtn.className = "flow-toast-btn";
      retryBtn.type = "button";
      retryBtn.textContent = "Tentar Novamente";
      retryBtn.addEventListener("click", () => {
        removeCard(key);
        startDownload(service, retryPayload);
      });
      entry.actions.appendChild(retryBtn);
    }

    if (isDone || isError) {
      if (entry.autoHideTimer) clearTimeout(entry.autoHideTimer);
      const ttl = isError ? (needsCookies || needsReload ? 18000 : 12000) : 7500;
      entry.autoHideTimer = setTimeout(() => removeCard(key), ttl);
    }

    syncKeepalive();
  }

  function showReloadToast(service) {
    upsertCard("flow-context-invalidated", {
      service,
      title: "FlowDownloader — Extensão atualizada",
      statusText: "A extensão foi recarregada. Atualize esta aba para reconectar.",
      progress: 0,
      isError: true,
      needsReload: true
    });
  }

  function formatTaskStatus(task) {
    if (task.status === "Concluído") {
      return task.is_multi_file ? "Concluído! Baixando ZIP no navegador..." : "Concluído! Salvo nos Downloads.";
    }
    if (task.status === "Erro") {
      return task.error_message || "Falha no download.";
    }
    if (task.status === "Cancelado") {
      return "Download cancelado.";
    }
    if (task.status === "Convertendo") {
      return "Convertendo com FFmpeg...";
    }
    if (task.status === "Na fila" || task.status === "Iniciando...") {
      return task.status;
    }
    const pct = Math.round((task.progress || 0) * 100);
    return `${pct}% • ${task.size_text} • ${task.speed_text} • ETA ${task.eta_text}`;
  }

  function onBgMessage(msg) {
    if (msg && msg.type === "FLOW_JOB_UPDATE" && msg.task) {
      const task = msg.task;
      const key = `${msg.service}:${task.task_id}`;
      const label = task.item_label ? `[${task.item_label}] ${task.title}` : task.title;
      upsertCard(key, {
        service: msg.service,
        title: label || task.url,
        statusText: formatTaskStatus(task),
        progress: task.progress,
        isError: task.status === "Erro",
        isDone: task.status === "Concluído",
        taskId: task.task_id,
        needsCookies: Boolean(msg.needsCookies),
        retryPayload: msg.retryPayload || null
      });
    }
  }

  try {
    chrome.runtime.onMessage.addListener(onBgMessage);
    registerCleanup(() => {
      try {
        chrome.runtime.onMessage.removeListener(onBgMessage);
      } catch (_e) {}
    });
  } catch (_e) {}

  async function startDownload(service, payload) {
    if (!isRuntimeValid()) {
      showReloadToast(service);
      return;
    }

    const tempKey = `pending:${Date.now()}:${Math.random()}`;
    upsertCard(tempKey, {
      service,
      title: payload.title || payload.url,
      statusText: "Enviando para o servidor local...",
      progress: 0.05
    });

    try {
      const resp = await sendMessageSafe({
        type: "FLOW_START_DOWNLOAD",
        service,
        payload
      });
      removeCard(tempKey);
      if (!resp || !resp.ok) {
        throw new Error((resp && resp.error) || "Falha ao iniciar download.");
      }
      const task = resp.task;
      upsertCard(`${service}:${task.task_id}`, {
        service,
        title: task.title || payload.url,
        statusText: formatTaskStatus(task),
        progress: task.progress,
        taskId: task.task_id
      });
    } catch (err) {
      removeCard(tempKey);
      if (isInvalidatedError(err)) {
        showReloadToast(service);
        return;
      }
      upsertCard(`err:${Date.now()}`, {
        service,
        title: service === "ig" ? "InstaFlow" : service === "tt" ? "TikFlow" : "TubeFlow",
        statusText: err.message || String(err),
        progress: 0,
        isError: true,
        retryPayload: payload
      });
    }
  }

  window.FlowTabBridge = {
    runtimeId,
    isRuntimeValid,
    registerCleanup,
    startDownload
  };
})();
