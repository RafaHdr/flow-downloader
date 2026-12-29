(() => {
  const FALLBACK_OPTIONS = {
    yt: {
      video_qualities: ["Melhor disponível", "4K (2160p)", "Full HD (1080p)", "HD (720p)", "SD (480p)"],
      audio_formats: ["MP3 (320 kbps)", "MP3 (192 kbps)", "M4A (AAC)", "FLAC (Lossless)", "WAV (Sem perda)"]
    },
    ig: {
      video_qualities: [
        "Melhor qualidade (Original MP4)",
        "Compatível H.264 (WhatsApp / Celular)",
        "HD (720p)",
        "SD (480p)"
      ],
      photo_formats: [
        "Melhor qualidade (JPG Original)",
        "Original (Manter JPG/WEBP/PNG)",
        "PNG (Sem perda)"
      ],
      audio_formats: ["MP3 (320 kbps)", "MP3 (192 kbps)", "M4A (AAC)", "WAV (Sem perda)"]
    },
    tt: {
      video_qualities: [
        "Sem marca d'água (Melhor qualidade)",
        "Sem marca d'água (Compatível H.264 / WhatsApp)",
        "HD 720p (Sem marca d'água)",
        "Com marca d'água (Download oficial)"
      ],
      audio_formats: ["MP3 (320 kbps)", "MP3 (192 kbps)", "M4A (AAC)", "WAV (Sem perda)"]
    }
  };

  const state = {
    service: "yt",
    mediaType: "video",
    health: { yt: null, ig: null, tt: null },
    analyzed: null,
    selectedIndices: new Set(),
    activeTabId: null,
    queueTimer: null
  };

  const els = {
    ytStatusPill: document.getElementById("ytStatusPill"),
    igStatusPill: document.getElementById("igStatusPill"),
    ttStatusPill: document.getElementById("ttStatusPill"),
    refreshStatusBtn: document.getElementById("refreshStatusBtn"),
    navBtns: document.querySelectorAll(".nav-btn"),
    tabDownload: document.getElementById("tabDownload"),
    tabQueue: document.getElementById("tabQueue"),
    tabSettings: document.getElementById("tabSettings"),
    svcYtBtn: document.getElementById("svcYtBtn"),
    svcIgBtn: document.getElementById("svcIgBtn"),
    svcTtBtn: document.getElementById("svcTtBtn"),
    urlInput: document.getElementById("urlInput"),
    analyzeBtn: document.getElementById("analyzeBtn"),
    offlineBanner: document.getElementById("offlineBanner"),
    igSessionBar: document.getElementById("igSessionBar"),
    igSessionText: document.getElementById("igSessionText"),
    syncIgCookiesBtn: document.getElementById("syncIgCookiesBtn"),
    clearIgCookiesBtn: document.getElementById("clearIgCookiesBtn"),
    previewBox: document.getElementById("previewBox"),
    previewThumb: document.getElementById("previewThumb"),
    previewTitle: document.getElementById("previewTitle"),
    previewSub: document.getElementById("previewSub"),
    entriesBox: document.getElementById("entriesBox"),
    entriesCount: document.getElementById("entriesCount"),
    entriesAllBtn: document.getElementById("entriesAllBtn"),
    entriesNoneBtn: document.getElementById("entriesNoneBtn"),
    entriesList: document.getElementById("entriesList"),
    modeVideoBtn: document.getElementById("modeVideoBtn"),
    modePhotoBtn: document.getElementById("modePhotoBtn"),
    modeAudioBtn: document.getElementById("modeAudioBtn"),
    qualitySelect: document.getElementById("qualitySelect"),
    playlistCheckRow: document.getElementById("playlistCheckRow"),
    playlistCheck: document.getElementById("playlistCheck"),
    embedCheck: document.getElementById("embedCheck"),
    startDownloadBtn: document.getElementById("startDownloadBtn"),
    queueList: document.getElementById("queueList"),
    ytUrlInput: document.getElementById("ytUrlInput"),
    ytPinInput: document.getElementById("ytPinInput"),
    igUrlInput: document.getElementById("igUrlInput"),
    igPinInput: document.getElementById("igPinInput"),
    ttUrlInput: document.getElementById("ttUrlInput"),
    ttPinInput: document.getElementById("ttPinInput"),
    autoSaveCheck: document.getElementById("autoSaveCheck"),
    saveSettingsBtn: document.getElementById("saveSettingsBtn"),
    settingsSavedMsg: document.getElementById("settingsSavedMsg"),
    popupToast: document.getElementById("popupToast")
  };

  function showToast(msg) {
    els.popupToast.textContent = msg;
    els.popupToast.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => els.popupToast.classList.add("hidden"), 3000);
  }

  function sendBg(msg) {
    return chrome.runtime.sendMessage(msg);
  }

  function switchTab(tabName) {
    els.navBtns.forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
    els.tabDownload.classList.toggle("hidden", tabName !== "download");
    els.tabQueue.classList.toggle("hidden", tabName !== "queue");
    els.tabSettings.classList.toggle("hidden", tabName !== "settings");
    if (tabName === "queue") refreshQueue();
  }

  function updateOfflineBanner() {
    const status = state.health[state.service];
    if (!status) {
      els.offlineBanner.classList.add("hidden");
      return;
    }
    if (!status.online) {
      els.offlineBanner.textContent =
        status.error ||
        "Servidores locais offline (8765/8766/8767). Rode INSTALAR.bat (1ª vez) e INICIAR_SERVIDORES.bat na pasta do projeto.";
      els.offlineBanner.classList.remove("hidden");
    } else if (status.authError) {
      els.offlineBanner.textContent = status.authError;
      els.offlineBanner.classList.remove("hidden");
    } else {
      els.offlineBanner.classList.add("hidden");
    }
  }

  function syncQualityOptions() {
    const svcStatus = state.health[state.service];
    const opts = (svcStatus && svcStatus.options) || FALLBACK_OPTIONS[state.service];
    let list;
    if (state.mediaType === "audio") {
      list = opts.audio_formats || [];
    } else if (state.mediaType === "photo") {
      list = opts.photo_formats || FALLBACK_OPTIONS.ig.photo_formats;
    } else {
      list = opts.video_qualities || [];
    }

    els.qualitySelect.replaceChildren();
    list.forEach((label) => {
      const opt = document.createElement("option");
      opt.value = label;
      opt.textContent = label;
      els.qualitySelect.appendChild(opt);
    });

    if (state.service === "yt" && state.mediaType === "video" && list.includes("Full HD (1080p)")) {
      els.qualitySelect.value = "Full HD (1080p)";
    }
  }

  function updateSessionBar() {
    if (state.service !== "ig" && state.service !== "yt") {
      els.igSessionBar.classList.add("hidden");
      return;
    }
    const svc = state.service;
    const status = state.health[svc];
    if (!status || !status.online) {
      els.igSessionBar.classList.add("hidden");
      return;
    }
    els.igSessionBar.classList.remove("hidden");
    const isYt = svc === "yt";
    const tag = isYt ? "YT" : "IG";
    const configured = Boolean(status.health && status.health.cookies_configured);
    els.syncIgCookiesBtn.classList.toggle("ig", !isYt);
    if (configured) {
      els.igSessionText.textContent = `Sessão ${tag}: Conectada (cookies ativos)`;
      els.igSessionText.style.color = "#4ADE80";
      els.syncIgCookiesBtn.textContent = `Atualizar ${tag}`;
      els.clearIgCookiesBtn.classList.remove("hidden");
    } else {
      els.igSessionText.textContent = `Sessão ${tag}: Anônima (pública)`;
      els.igSessionText.style.color = "#9CA3AF";
      els.syncIgCookiesBtn.textContent = `Conectar Sessão ${tag}`;
      els.clearIgCookiesBtn.classList.add("hidden");
    }
  }

  function setService(svc) {
    state.service = svc;
    els.svcYtBtn.classList.toggle("active", svc === "yt");
    els.svcIgBtn.classList.toggle("active", svc === "ig");
    els.svcTtBtn.classList.toggle("active", svc === "tt");
    els.startDownloadBtn.classList.toggle("ig-theme", svc === "ig");
    els.startDownloadBtn.classList.toggle("tt-theme", svc === "tt");
    els.playlistCheckRow.classList.toggle("hidden", svc !== "yt");
    els.modePhotoBtn.classList.toggle("hidden", svc !== "ig");
    if (svc !== "ig" && state.mediaType === "photo") {
      setMode("video");
    }
    state.analyzed = null;
    state.selectedIndices.clear();
    els.previewBox.classList.add("hidden");
    syncQualityOptions();
    updateOfflineBanner();
    updateSessionBar();
  }

  function setMode(mode) {
    state.mediaType = mode;
    els.modeVideoBtn.classList.toggle("active", mode === "video");
    els.modePhotoBtn.classList.toggle("active", mode === "photo");
    els.modeAudioBtn.classList.toggle("active", mode === "audio");
    syncQualityOptions();
  }

  function renderEntries() {
    const info = state.analyzed;
    if (!info || !info.entries || info.entries.length === 0) {
      els.entriesBox.classList.add("hidden");
      return;
    }
    els.entriesBox.classList.remove("hidden");
    els.entriesCount.textContent = `${state.selectedIndices.size}/${info.entries.length} selecionados`;
    els.entriesList.replaceChildren();

    info.entries.forEach((entry) => {
      const row = document.createElement("label");
      row.className = "entry-item";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = state.selectedIndices.has(entry.index);
      cb.addEventListener("change", () => {
        if (cb.checked) state.selectedIndices.add(entry.index);
        else state.selectedIndices.delete(entry.index);
        els.entriesCount.textContent = `${state.selectedIndices.size}/${info.entries.length} selecionados`;
      });
      const text = document.createElement("span");
      text.textContent = `${String(entry.index).padStart(2, "0")}. ${entry.title}`;
      row.append(cb, text);
      els.entriesList.appendChild(row);
    });
  }

  function renderAnalyzed(info) {
    state.analyzed = info;
    els.previewBox.classList.remove("hidden");
    els.previewTitle.textContent = info.title;
    els.previewSub.textContent = `${info.uploader} • ${info.duration_text}`;
    if (info.thumbnail_url) {
      els.previewThumb.src = info.thumbnail_url;
      els.previewThumb.classList.remove("hidden");
    } else {
      els.previewThumb.classList.add("hidden");
    }
    if (state.service === "yt" && info.is_playlist) {
      els.playlistCheck.checked = true;
    }
    if (state.service === "ig" && info.has_photos && !info.has_videos) {
      setMode("photo");
    }
    state.selectedIndices = new Set((info.entries || []).map((e) => e.index));
    renderEntries();
  }

  async function refreshHealth() {
    const resp = await sendBg({ type: "FLOW_CHECK_HEALTH" });
    if (!resp || !resp.ok) return;
    state.health.yt = resp.yt;
    state.health.ig = resp.ig;
    state.health.tt = resp.tt;

    els.ytStatusPill.textContent = resp.yt.online ? "YT: Online" : "YT: Offline";
    els.ytStatusPill.className = `pill ${resp.yt.online ? "online" : "offline"}`;

    els.igStatusPill.textContent = resp.ig.online ? "IG: Online" : "IG: Offline";
    els.igStatusPill.className = `pill ${resp.ig.online ? "online" : "offline"}`;

    els.ttStatusPill.textContent = resp.tt?.online ? "TT: Online" : "TT: Offline";
    els.ttStatusPill.className = `pill ${resp.tt?.online ? "online" : "offline"}`;

    syncQualityOptions();
    updateOfflineBanner();
    updateSessionBar();
  }

  async function refreshQueue() {
    const services = ["yt", "ig", "tt"].filter((s) => state.health[s]?.online);
    const combined = [];

    for (const svc of services) {
      try {
        const resp = await sendBg({ type: "FLOW_GET_TASKS", service: svc });
        if (resp && resp.ok) {
          for (const t of resp.tasks) {
            combined.push(Object.assign({ _service: svc }, t));
          }
        }
      } catch (_e) {}
    }

    els.queueList.replaceChildren();
    if (!combined.length) {
      const p = document.createElement("p");
      p.className = "empty-msg";
      p.textContent = services.length
        ? "Nenhum download na fila."
        : "Nenhum servidor local conectado.";
      els.queueList.appendChild(p);
      return;
    }

    combined.forEach((task) => {
      const card = document.createElement("div");
      card.className = "q-item";

      const top = document.createElement("div");
      top.className = "q-top";
      const title = document.createElement("div");
      title.className = "q-title";
      const prefix = task._service === "ig" ? "[IG]" : task._service === "tt" ? "[TT]" : "[YT]";
      title.textContent = `${prefix} ${task.item_label ? `[${task.item_label}] ` : ""}${task.title}`;

      const badge = document.createElement("span");
      badge.className = "q-badge";
      badge.textContent = task.status;
      badge.style.color =
        task.status === "Concluído" ? "#4ADE80" : task.status === "Erro" ? "#F87171" : "#38BDF8";
      top.append(title, badge);

      const bar = document.createElement("div");
      bar.className = "q-bar";
      const fill = document.createElement("div");
      fill.className = `q-fill ${task._service === "ig" ? "ig" : task._service === "tt" ? "tt" : ""}${task.status === "Concluído" ? " done" : ""}`;
      fill.style.width = `${Math.round((task.progress || 0) * 100)}%`;
      bar.appendChild(fill);

      const bottom = document.createElement("div");
      bottom.className = "q-bottom";
      const info = document.createElement("span");
      info.className = "muted";
      if (task.status === "Concluído") {
        info.textContent = task.is_multi_file ? `${task.files.length} arquivos (.ZIP)` : "Concluído";
      } else if (task.status === "Erro") {
        info.textContent = task.error_message || "Erro";
      } else {
        const pct = Math.round((task.progress || 0) * 100);
        info.textContent = `${pct}% • ${task.speed_text} • ETA ${task.eta_text}`;
      }

      const actions = document.createElement("div");
      if (task.status === "Concluído" && task.files && task.files.length) {
        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "mini-btn";
        saveBtn.textContent = task.is_multi_file ? "Baixar ZIP" : "Salvar";
        saveBtn.addEventListener("click", () => {
          sendBg({ type: "FLOW_SAVE_FILE", service: task._service, taskId: task.task_id });
        });
        actions.appendChild(saveBtn);
      } else if (
        task.status === "Erro" &&
        (task._service === "yt" || task._service === "ig") &&
        /bot|sign in|confirma[cç][aã]o|cookies|sess[aã]o|login|resposta vazia/i.test(task.error_message || "")
      ) {
        const tag = task._service === "yt" ? "YT" : "IG";
        const authBtn = document.createElement("button");
        authBtn.type = "button";
        authBtn.className = "mini-btn ig";
        authBtn.textContent = `Conectar ${tag} e Tentar`;
        authBtn.addEventListener("click", async () => {
          authBtn.disabled = true;
          authBtn.textContent = "Conectando...";
          try {
            const resp = await sendBg({
              type: "FLOW_RETRY_WITH_COOKIES",
              service: task._service,
              payload: {
                url: task.url,
                media_type: task.media_type || "video",
                quality_label: task.quality_label || (task._service === "yt" ? "Full HD (1080p)" : "Melhor qualidade (Original MP4)"),
                embed_metadata: true,
                download_playlist: Boolean(task.download_playlist),
                title: task.title || task.url
              },
              tabId: state.activeTabId
            });
            if (!resp || !resp.ok) throw new Error(resp?.error || "Falha ao conectar sessão.");
            showToast(`Sessão ${tag} conectada! Baixando novamente...`);
            await refreshHealth();
            await refreshQueue();
          } catch (err) {
            authBtn.disabled = false;
            authBtn.textContent = `Conectar ${tag} e Tentar`;
            showToast(err.message);
          }
        });
        actions.appendChild(authBtn);
      } else if (!["Concluído", "Cancelado", "Erro"].includes(task.status)) {
        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "mini-btn";
        cancelBtn.textContent = "Cancelar";
        cancelBtn.addEventListener("click", async () => {
          await sendBg({ type: "FLOW_CANCEL_TASK", service: task._service, taskId: task.task_id });
          refreshQueue();
        });
        actions.appendChild(cancelBtn);
      }

      bottom.append(info, actions);
      card.append(top, bar, bottom);
      els.queueList.appendChild(card);
    });
  }

  async function loadSettings() {
    const resp = await sendBg({ type: "FLOW_GET_SETTINGS" });
    if (!resp || !resp.ok) return;
    const s = resp.settings;
    els.ytUrlInput.value = s.ytUrl;
    els.ytPinInput.value = s.ytPin;
    els.igUrlInput.value = s.igUrl;
    els.igPinInput.value = s.igPin;
    els.ttUrlInput.value = s.ttUrl;
    els.ttPinInput.value = s.ttPin;
    els.autoSaveCheck.checked = s.autoSaveToBrowser;
  }

  async function detectActiveTab() {
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const tab = tabs && tabs[0];
      if (!tab || !tab.url) return;
      state.activeTabId = tab.id;
      const u = new URL(tab.url);
      if (u.hostname.includes("instagram.com") || u.hostname.includes("instagr.am")) {
        setService("ig");
        els.urlInput.value = tab.url;
      } else if (u.hostname.includes("tiktok.com")) {
        setService("tt");
        els.urlInput.value = tab.url;
      } else if (u.hostname.includes("youtube.com") || u.hostname === "youtu.be") {
        setService("yt");
        els.urlInput.value = tab.url;
        if (u.searchParams.has("list") || u.pathname.startsWith("/playlist")) {
          els.playlistCheck.checked = true;
        }
      }
    } catch (_e) {}
  }

  els.navBtns.forEach((btn) =>
    btn.addEventListener("click", () => switchTab(btn.dataset.tab))
  );
  els.refreshStatusBtn.addEventListener("click", refreshHealth);
  els.syncIgCookiesBtn.addEventListener("click", async () => {
    const svc = state.service === "yt" ? "yt" : "ig";
    const msgType = svc === "yt" ? "FLOW_SYNC_YT_COOKIES" : "FLOW_SYNC_IG_COOKIES";
    const label = svc === "yt" ? "YouTube" : "Instagram";
    els.syncIgCookiesBtn.disabled = true;
    try {
      const resp = await sendBg({ type: msgType });
      if (!resp || !resp.ok) throw new Error(resp?.error || "Falha ao sincronizar cookies.");
      showToast(`Sessão do ${label} conectada!`);
      await refreshHealth();
    } catch (err) {
      showToast(err.message);
    } finally {
      els.syncIgCookiesBtn.disabled = false;
    }
  });
  els.clearIgCookiesBtn.addEventListener("click", async () => {
    const svc = state.service === "yt" ? "yt" : "ig";
    const msgType = svc === "yt" ? "FLOW_CLEAR_YT_COOKIES" : "FLOW_CLEAR_IG_COOKIES";
    await sendBg({ type: msgType });
    showToast("Sessão removida.");
    await refreshHealth();
  });
  els.svcYtBtn.addEventListener("click", () => setService("yt"));
  els.svcIgBtn.addEventListener("click", () => setService("ig"));
  els.svcTtBtn.addEventListener("click", () => setService("tt"));
  els.modeVideoBtn.addEventListener("click", () => setMode("video"));
  els.modePhotoBtn.addEventListener("click", () => setMode("photo"));
  els.modeAudioBtn.addEventListener("click", () => setMode("audio"));
  els.entriesAllBtn.addEventListener("click", () => {
    if (!state.analyzed) return;
    state.selectedIndices = new Set(state.analyzed.entries.map((e) => e.index));
    renderEntries();
  });
  els.entriesNoneBtn.addEventListener("click", () => {
    state.selectedIndices.clear();
    renderEntries();
  });

  els.analyzeBtn.addEventListener("click", async () => {
    const url = els.urlInput.value.trim();
    if (!url) return showToast("Informe uma URL primeiro.");
    els.analyzeBtn.disabled = true;
    els.analyzeBtn.textContent = "...";
    try {
      const resp = await sendBg({ type: "FLOW_ANALYZE", service: state.service, url });
      if (!resp || !resp.ok) throw new Error(resp?.error || "Erro ao analisar");
      renderAnalyzed(resp.data);
      showToast("Analisado!");
    } catch (err) {
      showToast(err.message);
    } finally {
      els.analyzeBtn.disabled = false;
      els.analyzeBtn.textContent = "Analisar";
    }
  });

  els.startDownloadBtn.addEventListener("click", async () => {
    const url = els.urlInput.value.trim();
    if (!url) return showToast("Informe uma URL primeiro.");
    const hasEntries = state.analyzed && state.analyzed.entries && state.analyzed.entries.length > 0;
    const downloadPlaylist = state.service === "yt" && els.playlistCheck.checked;

    const payload = {
      url,
      media_type: state.mediaType,
      quality_label: els.qualitySelect.value,
      embed_metadata: els.embedCheck.checked,
      selected_indices:
        hasEntries && (state.service === "ig" || state.service === "tt" || downloadPlaylist)
          ? Array.from(state.selectedIndices).sort((a, b) => a - b)
          : null,
      title: state.analyzed ? (state.analyzed.playlist_title || state.analyzed.title) : url
    };
    if (state.service === "yt") {
      payload.download_playlist = downloadPlaylist;
    }

    els.startDownloadBtn.disabled = true;
    try {
      const resp = await sendBg({
        type: "FLOW_START_DOWNLOAD",
        service: state.service,
        payload,
        tabId: state.activeTabId
      });
      if (!resp || !resp.ok) throw new Error(resp?.error || "Falha ao enfileirar");
      showToast("Download iniciado!");
      switchTab("queue");
    } catch (err) {
      showToast(err.message);
    } finally {
      els.startDownloadBtn.disabled = false;
    }
  });

  els.saveSettingsBtn.addEventListener("click", async () => {
    const settings = {
      ytUrl: els.ytUrlInput.value.trim() || "http://127.0.0.1:8765",
      ytPin: els.ytPinInput.value.trim(),
      igUrl: els.igUrlInput.value.trim() || "http://127.0.0.1:8766",
      igPin: els.igPinInput.value.trim(),
      ttUrl: els.ttUrlInput.value.trim() || "http://127.0.0.1:8767",
      ttPin: els.ttPinInput.value.trim(),
      autoSaveToBrowser: els.autoSaveCheck.checked
    };

    const origins = [];
    for (const raw of [settings.ytUrl, settings.igUrl, settings.ttUrl]) {
      try {
        const u = new URL(raw);
        if (!["127.0.0.1", "localhost"].includes(u.hostname)) {
          origins.push(`${u.origin}/*`);
        }
      } catch (_e) {}
    }
    if (origins.length && chrome.permissions) {
      try {
        await chrome.permissions.request({ origins });
      } catch (_e) {}
    }

    await sendBg({ type: "FLOW_SAVE_SETTINGS", settings });
    els.settingsSavedMsg.textContent = "Configurações salvas.";
    els.settingsSavedMsg.classList.remove("hidden");
    await refreshHealth();
  });

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg && msg.type === "FLOW_JOB_UPDATE" && !els.tabQueue.classList.contains("hidden")) {
      refreshQueue();
    }
  });

  (async () => {
    await loadSettings();
    await detectActiveTab();
    await refreshHealth();
    state.queueTimer = setInterval(() => {
      if (!els.tabQueue.classList.contains("hidden")) refreshQueue();
    }, 1500);
  })();
})();
