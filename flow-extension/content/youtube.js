(() => {
  const bridge = window.FlowTabBridge;
  if (!bridge || !bridge.isRuntimeValid()) return;

  const HOST_IS_MUSIC = location.hostname === "music.youtube.com";
  let lastUrl = "";
  let menuOpen = false;
  let timerId = null;
  let observer = null;

  function teardown() {
    if (observer) {
      observer.disconnect();
      observer = null;
    }
    if (timerId !== null) {
      clearInterval(timerId);
      timerId = null;
    }
    window.removeEventListener("yt-navigate-finish", syncForLocation);
    window.removeEventListener("popstate", syncForLocation);
    removeInjectedUi();
  }

  bridge.registerCleanup(teardown);

  function getActiveYouTubeUrl() {
    if (HOST_IS_MUSIC && location.pathname === "/") {
      const barLink = document.querySelector("ytmusic-player-bar a.yt-simple-endpoint[href*='watch?v=']");
      if (barLink && barLink.href) return barLink.href;
    }
    return location.href;
  }

  function hasPlaylistParam(urlStr) {
    try {
      const u = new URL(urlStr);
      return u.searchParams.has("list") || u.pathname.startsWith("/playlist");
    } catch (_e) {
      return false;
    }
  }

  function getTitleHint() {
    if (HOST_IS_MUSIC) {
      const el = document.querySelector("ytmusic-player-bar .title");
      if (el && el.textContent.trim()) return el.textContent.trim();
    }
    const h1 = document.querySelector("#above-the-fold #title h1, ytd-watch-metadata h1");
    if (h1 && h1.textContent.trim()) return h1.textContent.trim();
    return document.title.replace(/ - YouTube( Music)?$/, "").trim();
  }

  function triggerYtDownload({ mediaType, qualityLabel, downloadPlaylist = false }) {
    const url = getActiveYouTubeUrl();
    window.FlowTabBridge.startDownload("yt", {
      url,
      media_type: mediaType,
      quality_label: qualityLabel,
      embed_metadata: true,
      download_playlist: downloadPlaylist,
      title: getTitleHint() || url
    });
  }

  function buildDropdownMenu(isPlaylist) {
    const menu = document.createElement("div");
    menu.className = "flow-dropdown-menu";

    const addSection = (text) => {
      const lbl = document.createElement("div");
      lbl.className = "flow-menu-section";
      lbl.textContent = text;
      menu.appendChild(lbl);
    };

    const addOption = (label, cfg) => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "flow-menu-item";
      item.textContent = label;
      item.addEventListener("click", (e) => {
        e.stopPropagation();
        menu.classList.remove("open");
        menuOpen = false;
        triggerYtDownload(cfg);
      });
      menu.appendChild(item);
    };

    addSection("Vídeo (MP4)");
    addOption("Melhor disponível", { mediaType: "video", qualityLabel: "Melhor disponível" });
    addOption("4K (2160p)", { mediaType: "video", qualityLabel: "4K (2160p)" });
    addOption("Full HD (1080p)", { mediaType: "video", qualityLabel: "Full HD (1080p)" });
    addOption("HD (720p)", { mediaType: "video", qualityLabel: "HD (720p)" });

    addSection("Música (Áudio)");
    addOption("MP3 (320 kbps)", { mediaType: "audio", qualityLabel: "MP3 (320 kbps)" });
    addOption("M4A (AAC)", { mediaType: "audio", qualityLabel: "M4A (AAC)" });
    addOption("FLAC (Lossless)", { mediaType: "audio", qualityLabel: "FLAC (Lossless)" });

    if (isPlaylist) {
      addSection("Playlist Completa");
      addOption("Baixar Playlist Vídeo (1080p)", {
        mediaType: "video",
        qualityLabel: "Full HD (1080p)",
        downloadPlaylist: true
      });
      addOption("Baixar Playlist MP3 (320k)", {
        mediaType: "audio",
        qualityLabel: "MP3 (320 kbps)",
        downloadPlaylist: true
      });
    }

    return menu;
  }

  function removeInjectedUi() {
    document.querySelectorAll(".flow-yt-pill-group, #flow-yt-dock").forEach((el) => el.remove());
    menuOpen = false;
  }

  function renderFloatingDock(isPlaylist, isPlaylistOnly) {
    let dock = document.getElementById("flow-yt-dock");
    if (dock) return;

    dock = document.createElement("div");
    dock.id = "flow-yt-dock";
    dock.className = "flow-floating-dock";

    if (isPlaylistOnly) {
      const btnVid = document.createElement("button");
      btnVid.type = "button";
      btnVid.className = "flow-dock-btn yt";
      btnVid.textContent = "Playlist MP4";
      btnVid.addEventListener("click", () =>
        triggerYtDownload({ mediaType: "video", qualityLabel: "Full HD (1080p)", downloadPlaylist: true })
      );

      const btnAud = document.createElement("button");
      btnAud.type = "button";
      btnAud.className = "flow-dock-btn";
      btnAud.textContent = "Playlist MP3";
      btnAud.addEventListener("click", () =>
        triggerYtDownload({ mediaType: "audio", qualityLabel: "MP3 (320 kbps)", downloadPlaylist: true })
      );

      dock.append(btnVid, btnAud);
    } else {
      const btnVid = document.createElement("button");
      btnVid.type = "button";
      btnVid.className = "flow-dock-btn yt";
      btnVid.textContent = "Baixar MP4";
      btnVid.addEventListener("click", () =>
        triggerYtDownload({ mediaType: "video", qualityLabel: "Full HD (1080p)" })
      );

      const btnAud = document.createElement("button");
      btnAud.type = "button";
      btnAud.className = "flow-dock-btn";
      btnAud.textContent = "MP3 320k";
      btnAud.addEventListener("click", () =>
        triggerYtDownload({ mediaType: "audio", qualityLabel: "MP3 (320 kbps)" })
      );

      dock.append(btnVid, btnAud);
      if (isPlaylist) {
        const btnPl = document.createElement("button");
        btnPl.type = "button";
        btnPl.className = "flow-dock-btn";
        btnPl.textContent = "Playlist";
        btnPl.addEventListener("click", () =>
          triggerYtDownload({ mediaType: "audio", qualityLabel: "MP3 (320 kbps)", downloadPlaylist: true })
        );
        dock.appendChild(btnPl);
      }
    }

    document.body.appendChild(dock);
  }

  function injectWatchButtons() {
    const path = location.pathname;
    const isWatch = path === "/watch";
    const isShorts = path.startsWith("/shorts/");
    const isPlaylistPage = path.startsWith("/playlist");
    const isPlaylist = hasPlaylistParam(location.href);

    if (!isWatch && !isShorts && !isPlaylistPage && !HOST_IS_MUSIC) {
      removeInjectedUi();
      return;
    }

    if (HOST_IS_MUSIC || isShorts || isPlaylistPage) {
      document.querySelectorAll(".flow-yt-pill-group").forEach((el) => el.remove());
      renderFloatingDock(isPlaylist, isPlaylistPage);
      return;
    }

    const actionsHost =
      document.querySelector("#above-the-fold #actions #top-level-buttons-computed") ||
      document.querySelector("ytd-watch-metadata #actions #top-level-buttons-computed") ||
      document.querySelector("#above-the-fold #actions");

    if (!actionsHost) {
      renderFloatingDock(isPlaylist, false);
      return;
    }

    const strayDock = document.getElementById("flow-yt-dock");
    if (strayDock) strayDock.remove();

    if (actionsHost.querySelector(".flow-yt-pill-group")) return;

    const group = document.createElement("div");
    group.className = "flow-yt-pill-group";

    const btnMp4 = document.createElement("button");
    btnMp4.type = "button";
    btnMp4.className = "flow-pill-btn flow-accent-yt";
    btnMp4.textContent = "Baixar MP4";
    btnMp4.title = "Baixar vídeo em 1080p MP4 pelo TubeFlow";
    btnMp4.addEventListener("click", () =>
      triggerYtDownload({ mediaType: "video", qualityLabel: "Full HD (1080p)" })
    );

    const btnMp3 = document.createElement("button");
    btnMp3.type = "button";
    btnMp3.className = "flow-pill-btn";
    btnMp3.textContent = "MP3";
    btnMp3.title = "Baixar áudio MP3 320 kbps";
    btnMp3.addEventListener("click", () =>
      triggerYtDownload({ mediaType: "audio", qualityLabel: "MP3 (320 kbps)" })
    );

    const btnMore = document.createElement("button");
    btnMore.type = "button";
    btnMore.className = "flow-pill-btn flow-icon-btn";
    btnMore.textContent = "▾";
    btnMore.title = "Mais qualidades e playlist";

    const menu = buildDropdownMenu(isPlaylist);
    btnMore.addEventListener("click", (e) => {
      e.stopPropagation();
      menuOpen = !menuOpen;
      menu.classList.toggle("open", menuOpen);
    });

    group.append(btnMp4, btnMp3, btnMore, menu);
    actionsHost.appendChild(group);
  }

  document.addEventListener("click", () => {
    if (!menuOpen) return;
    document.querySelectorAll(".flow-dropdown-menu.open").forEach((m) => m.classList.remove("open"));
    menuOpen = false;
  });

  function syncForLocation() {
    if (!bridge.isRuntimeValid()) {
      teardown();
      return;
    }
    if (location.href !== lastUrl) {
      lastUrl = location.href;
      removeInjectedUi();
    }
    injectWatchButtons();
  }

  window.addEventListener("yt-navigate-finish", syncForLocation);
  window.addEventListener("popstate", syncForLocation);

  let rafPending = false;
  observer = new MutationObserver(() => {
    if (!bridge.isRuntimeValid()) {
      teardown();
      return;
    }
    if (rafPending) return;
    rafPending = true;
    requestAnimationFrame(() => {
      rafPending = false;
      injectWatchButtons();
    });
  });

  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
    syncForLocation();
  }
  timerId = setInterval(syncForLocation, 1000);
})();
