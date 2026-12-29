(() => {
  const state = {
    mediaType: "video",
    options: { video_qualities: [], photo_formats: [], audio_formats: [] },
    analyzed: null,
    selectedIndices: new Set(),
    expandedFiles: new Set(),
    pin: localStorage.getItem("instaflow_pin") || "",
    deferredPrompt: null,
    pollTimer: null
  };

  const els = {
    envStatus: document.getElementById("envStatus"),
    installBtn: document.getElementById("installBtn"),
    pinResetBtn: document.getElementById("pinResetBtn"),
    urlInput: document.getElementById("urlInput"),
    pasteBtn: document.getElementById("pasteBtn"),
    analyzeBtn: document.getElementById("analyzeBtn"),
    downloadBtn: document.getElementById("downloadBtn"),
    previewCard: document.getElementById("previewCard"),
    previewThumb: document.getElementById("previewThumb"),
    previewTitle: document.getElementById("previewTitle"),
    previewMeta: document.getElementById("previewMeta"),
    previewDetails: document.getElementById("previewDetails"),
    collectionCard: document.getElementById("collectionCard"),
    collectionHeading: document.getElementById("collectionHeading"),
    collectionSubheading: document.getElementById("collectionSubheading"),
    selectAllBtn: document.getElementById("selectAllBtn"),
    deselectAllBtn: document.getElementById("deselectAllBtn"),
    collectionList: document.getElementById("collectionList"),
    modeVideoBtn: document.getElementById("modeVideoBtn"),
    modePhotoBtn: document.getElementById("modePhotoBtn"),
    modeAudioBtn: document.getElementById("modeAudioBtn"),
    qualitySelect: document.getElementById("qualitySelect"),
    embedMetadataToggle: document.getElementById("embedMetadataToggle"),
    queueTitle: document.getElementById("queueTitle"),
    queueList: document.getElementById("queueList"),
    refreshBtn: document.getElementById("refreshBtn"),
    pinModal: document.getElementById("pinModal"),
    pinInput: document.getElementById("pinInput"),
    pinSubmitBtn: document.getElementById("pinSubmitBtn"),
    pinError: document.getElementById("pinError"),
    toast: document.getElementById("toast")
  };

  function showToast(msg) {
    els.toast.textContent = msg;
    els.toast.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => els.toast.classList.add("hidden"), 3200);
  }

  function withPinQuery(url) {
    if (!state.pin) return url;
    const sep = url.includes("?") ? "&" : "?";
    return `${url}${sep}pin=${encodeURIComponent(state.pin)}`;
  }

  async function apiFetch(path, opts = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    if (state.pin) headers["X-Instaflow-Pin"] = state.pin;
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    if (res.status === 401) {
      els.pinModal.classList.remove("hidden");
      throw new Error("PIN necessário");
    }
    if (!res.ok) {
      let detail = `Erro ${res.status}`;
      try {
        const body = await res.json();
        if (body && body.detail) detail = body.detail;
      } catch (_e) {}
      throw new Error(detail);
    }
    return res.json();
  }

  function syncQualitySelect() {
    let list;
    if (state.mediaType === "audio") {
      list = state.options.audio_formats || [];
    } else if (state.mediaType === "photo") {
      list = state.options.photo_formats || ["Melhor qualidade (JPG Original)"];
    } else {
      list = state.options.video_qualities || [];
    }
    els.qualitySelect.replaceChildren();
    list.forEach((label) => {
      const opt = document.createElement("option");
      opt.value = label;
      opt.textContent = label;
      els.qualitySelect.appendChild(opt);
    });
  }

  function setMode(mode) {
    state.mediaType = mode;
    els.modeVideoBtn.classList.toggle("active", mode === "video");
    els.modePhotoBtn.classList.toggle("active", mode === "photo");
    els.modeAudioBtn.classList.toggle("active", mode === "audio");
    syncQualitySelect();
  }

  function renderCollection() {
    const info = state.analyzed;
    if (!info || !info.entries || info.entries.length === 0) {
      els.collectionCard.classList.add("hidden");
      return;
    }
    els.collectionCard.classList.remove("hidden");
    els.collectionHeading.textContent = `Itens encontrados (${info.entries.length})`;
    els.collectionSubheading.textContent = `${state.selectedIndices.size} de ${info.entries.length} selecionados`;

    els.collectionList.replaceChildren();
    info.entries.forEach((entry) => {
      const row = document.createElement("label");
      row.className = "collection-item";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = state.selectedIndices.has(entry.index);
      cb.addEventListener("change", () => {
        if (cb.checked) state.selectedIndices.add(entry.index);
        else state.selectedIndices.delete(entry.index);
        els.collectionSubheading.textContent = `${state.selectedIndices.size} de ${info.entries.length} selecionados`;
      });
      const titleSpan = document.createElement("span");
      titleSpan.className = "collection-item-title";
      titleSpan.textContent = `${String(entry.index).padStart(2, "0")}. ${entry.title}`;
      const durSpan = document.createElement("span");
      durSpan.className = "collection-item-dur";
      durSpan.textContent = entry.duration_text || "";
      row.append(cb, titleSpan, durSpan);
      els.collectionList.appendChild(row);
    });
  }

  function renderAnalyzed(info) {
    state.analyzed = info;
    els.previewCard.classList.remove("hidden");
    els.previewTitle.textContent = info.title;
    els.previewMeta.textContent = `@${info.uploader} • ${info.duration_text}`;
    if (info.thumbnail_url) {
      els.previewThumb.src = info.thumbnail_url;
      els.previewThumb.classList.remove("hidden");
    } else {
      els.previewThumb.classList.add("hidden");
    }
    let postLabel = "Post de Vídeo";
    if (info.has_photos && !info.has_videos) {
      postLabel = info.is_collection ? `Carrossel (${info.item_count} fotos)` : "Post de Foto";
    } else if (info.has_photos && info.has_videos) {
      postLabel = `Carrossel Misto (${info.item_count} itens)`;
    } else if (info.is_collection) {
      postLabel = `Carrossel (${info.item_count} vídeos)`;
    }
    const labels = {
      reel: "Instagram Reel",
      post: postLabel,
      story: "Story",
      tv: "IGTV",
      profile: `Perfil (${info.item_count} itens recentes)`
    };
    const kindTxt = labels[info.kind] || "Instagram";
    const resTxt = info.available_heights && info.available_heights.length
      ? ` • ${info.available_heights[0]}p`
      : (info.has_photos && !info.has_videos ? " • Imagem HD" : "");
    els.previewDetails.textContent = `${kindTxt}${resTxt}`;
    if (info.has_photos && !info.has_videos) {
      setMode("photo");
    }
    state.selectedIndices = new Set((info.entries || []).map((e) => e.index));
    renderCollection();
  }

  function statusColor(status) {
    if (status === "Concluído") return "var(--success)";
    if (status === "Erro") return "var(--error)";
    if (status === "Convertendo") return "var(--warn)";
    if (status === "Baixando" || status === "Iniciando...") return "var(--info)";
    return "var(--muted)";
  }

  function renderTasks(tasks) {
    els.queueTitle.textContent = `Downloads (${tasks.length})`;
    els.queueList.replaceChildren();
    if (!tasks.length) {
      const p = document.createElement("p");
      p.className = "empty-msg";
      p.textContent = "Nenhum download na fila ainda.";
      els.queueList.appendChild(p);
      return;
    }

    let hasActive = false;
    tasks.forEach((task) => {
      if (!["Concluído", "Cancelado", "Erro"].includes(task.status)) hasActive = true;

      const card = document.createElement("div");
      card.className = "task-card";
      const top = document.createElement("div");
      top.className = "task-top";
      const title = document.createElement("div");
      title.className = "task-title";
      title.textContent = task.item_label ? `[${task.item_label}] ${task.title}` : task.title;
      const badge = document.createElement("span");
      badge.className = "badge";
      badge.style.color = statusColor(task.status);
      badge.textContent = task.status;
      top.append(title, badge);

      const track = document.createElement("div");
      track.className = "progress-track";
      const fill = document.createElement("div");
      fill.className = "progress-fill";
      if (task.status === "Concluído") fill.classList.add("done");
      if (task.status === "Erro") fill.classList.add("err");
      fill.style.width = `${Math.round((task.progress || 0) * 100)}%`;
      track.appendChild(fill);

      const bottom = document.createElement("div");
      bottom.className = "task-bottom";
      const info = document.createElement("span");
      info.className = "muted";
      if (task.status === "Concluído") {
        const count = task.files ? task.files.length : 0;
        info.textContent = count > 1 ? `${count} arquivos prontos` : `Pronto (${task.quality_label})`;
      } else if (task.status === "Erro") {
        info.textContent = task.error_message || "Erro ao baixar.";
        info.style.color = "#FCA5A5";
      } else if (task.status === "Convertendo") {
        info.textContent = "Convertendo com FFmpeg...";
      } else if (task.status === "Na fila" || task.status === "Cancelado") {
        info.textContent = task.status === "Na fila" ? "Aguardando..." : "Cancelado.";
      } else {
        const pct = Math.round((task.progress || 0) * 100);
        info.textContent = `${pct}% • ${task.size_text} • ${task.speed_text} • ETA ${task.eta_text}`;
      }

      const actions = document.createElement("div");
      actions.className = "task-actions";
      if (task.status === "Concluído" && task.files && task.files.length > 0) {
        const dlBtn = document.createElement("a");
        dlBtn.className = "btn btn-sm btn-success";
        dlBtn.href = withPinQuery(`/api/tasks/${encodeURIComponent(task.task_id)}/download`);
        dlBtn.setAttribute("download", "");
        dlBtn.textContent = task.is_multi_file ? "Baixar Tudo (.ZIP)" : "Salvar no Dispositivo";
        actions.appendChild(dlBtn);

        if (task.is_multi_file) {
          const expBtn = document.createElement("button");
          expBtn.className = "btn btn-sm btn-secondary";
          expBtn.type = "button";
          const expanded = state.expandedFiles.has(task.task_id);
          expBtn.textContent = expanded ? "Ocultar Arquivos" : `Arquivos (${task.files.length})`;
          expBtn.addEventListener("click", () => {
            if (state.expandedFiles.has(task.task_id)) state.expandedFiles.delete(task.task_id);
            else state.expandedFiles.add(task.task_id);
            renderTasks(tasks);
          });
          actions.appendChild(expBtn);
        }
      } else if (!["Concluído", "Cancelado", "Erro"].includes(task.status)) {
        const cancelBtn = document.createElement("button");
        cancelBtn.className = "btn btn-sm btn-secondary";
        cancelBtn.type = "button";
        cancelBtn.textContent = "Cancelar";
        cancelBtn.addEventListener("click", async () => {
          await apiFetch(`/api/tasks/${encodeURIComponent(task.task_id)}/cancel`, { method: "POST" });
          refreshTasks();
        });
        actions.appendChild(cancelBtn);
      }

      bottom.append(info, actions);
      card.append(top, track, bottom);

      if (task.is_multi_file && state.expandedFiles.has(task.task_id)) {
        const box = document.createElement("div");
        box.className = "track-downloads";
        task.files.forEach((f) => {
          const row = document.createElement("div");
          row.className = "track-row";
          const name = document.createElement("span");
          name.textContent = f.name;
          const a = document.createElement("a");
          a.className = "btn btn-sm btn-secondary";
          a.href = withPinQuery(`/api/tasks/${encodeURIComponent(task.task_id)}/files/${f.index}`);
          a.setAttribute("download", f.name);
          a.textContent = "Baixar";
          row.append(name, a);
          box.appendChild(row);
        });
        card.appendChild(box);
      }

      els.queueList.appendChild(card);
    });

    clearTimeout(state.pollTimer);
    state.pollTimer = setTimeout(refreshTasks, hasActive ? 900 : 3000);
  }

  async function refreshTasks() {
    try {
      const data = await apiFetch("/api/tasks");
      renderTasks(data.tasks || []);
    } catch (_err) {
      clearTimeout(state.pollTimer);
      state.pollTimer = setTimeout(refreshTasks, 3000);
    }
  }

  async function initApp() {
    try {
      const health = await apiFetch("/api/health");
      if (health.auth_required) els.pinResetBtn.classList.remove("hidden");
      els.envStatus.textContent = health.ffmpeg_ready
        ? "Reels, Fotos, Carrosséis & Áudio MP3"
        : "Aviso: FFmpeg ausente no servidor";
      const opts = await apiFetch("/api/options");
      state.options = opts;
      syncQualitySelect();
      await refreshTasks();
    } catch (err) {
      if (err.message === "PIN necessário") return;
      els.envStatus.textContent = "Erro ao conectar ao servidor.";
    }
  }

  els.pasteBtn.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        els.urlInput.value = text.trim();
        showToast("Link colado!");
      }
    } catch (_err) {
      els.urlInput.focus();
      showToast("Toque e segure no campo para colar.");
    }
  });

  els.analyzeBtn.addEventListener("click", async () => {
    const url = els.urlInput.value.trim();
    if (!url) return showToast("Cole um link do Instagram primeiro.");
    els.analyzeBtn.disabled = true;
    els.analyzeBtn.textContent = "Analisando...";
    try {
      const info = await apiFetch("/api/analyze", { method: "POST", body: JSON.stringify({ url }) });
      renderAnalyzed(info);
      showToast("Link analisado!");
    } catch (err) {
      showToast(err.message);
    } finally {
      els.analyzeBtn.disabled = false;
      els.analyzeBtn.textContent = "Analisar Link";
    }
  });

  els.downloadBtn.addEventListener("click", async () => {
    const url = els.urlInput.value.trim();
    if (!url) return showToast("Cole um link do Instagram primeiro.");
    const hasCollection = state.analyzed && state.analyzed.entries && state.analyzed.entries.length > 0;
    const payload = {
      url,
      media_type: state.mediaType,
      quality_label: els.qualitySelect.value,
      embed_metadata: els.embedMetadataToggle.checked,
      selected_indices: hasCollection ? Array.from(state.selectedIndices).sort((a, b) => a - b) : null,
      title: state.analyzed ? state.analyzed.title : ""
    };
    els.downloadBtn.disabled = true;
    try {
      await apiFetch("/api/downloads", { method: "POST", body: JSON.stringify(payload) });
      showToast("Download adicionado à fila!");
      await refreshTasks();
    } catch (err) {
      showToast(err.message);
    } finally {
      els.downloadBtn.disabled = false;
    }
  });

  els.modeVideoBtn.addEventListener("click", () => setMode("video"));
  els.modePhotoBtn.addEventListener("click", () => setMode("photo"));
  els.modeAudioBtn.addEventListener("click", () => setMode("audio"));
  els.selectAllBtn.addEventListener("click", () => {
    if (!state.analyzed) return;
    state.selectedIndices = new Set(state.analyzed.entries.map((e) => e.index));
    renderCollection();
  });
  els.deselectAllBtn.addEventListener("click", () => {
    state.selectedIndices.clear();
    renderCollection();
  });
  els.refreshBtn.addEventListener("click", refreshTasks);

  els.pinSubmitBtn.addEventListener("click", async () => {
    state.pin = els.pinInput.value.trim();
    localStorage.setItem("instaflow_pin", state.pin);
    els.pinError.classList.add("hidden");
    try {
      await apiFetch("/api/options");
      els.pinModal.classList.add("hidden");
      await initApp();
    } catch (_err) {
      els.pinError.textContent = "PIN incorreto.";
      els.pinError.classList.remove("hidden");
    }
  });
  els.pinResetBtn.addEventListener("click", () => els.pinModal.classList.remove("hidden"));

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    state.deferredPrompt = event;
    els.installBtn.classList.remove("hidden");
  });
  els.installBtn.addEventListener("click", async () => {
    if (!state.deferredPrompt) return;
    state.deferredPrompt.prompt();
    await state.deferredPrompt.userChoice;
    state.deferredPrompt = null;
    els.installBtn.classList.add("hidden");
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  initApp();
})();
