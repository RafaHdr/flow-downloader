(() => {
  const bridge = window.FlowTabBridge;
  if (!bridge || !bridge.isRuntimeValid()) return;

  let lastUrl = "";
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
    window.removeEventListener("popstate", syncAll);
    document.querySelectorAll("#flow-tt-dock, .flow-tt-card-bar").forEach((el) => el.remove());
  }

  bridge.registerCleanup(teardown);

  function cleanTikTokHref(href) {
    try {
      const u = new URL(href, location.origin);
      const host = u.hostname === "tiktok.com" || u.hostname === "m.tiktok.com" ? "www.tiktok.com" : u.hostname;
      return `https://${host}${u.pathname}`;
    } catch (_e) {
      return href;
    }
  }

  function isVideoOrProfileRoute(pathname) {
    return (
      /\/video\/\d+/.test(pathname) ||
      /^\/t\/\w+/.test(pathname) ||
      /^\/music\//.test(pathname) ||
      /^\/@[\w.-]+/.test(pathname)
    );
  }

  function triggerTtDownload({ url, mediaType, qualityLabel, title }) {
    window.FlowTabBridge.startDownload("tt", {
      url,
      media_type: mediaType,
      quality_label: qualityLabel,
      embed_metadata: true,
      title: title || url
    });
  }

  function findCardVideoUrl(card) {
    const videoLink = card.querySelector('a[href*="/video/"]');
    if (videoLink) {
      const href = videoLink.getAttribute("href");
      if (href) return cleanTikTokHref(href);
    }

    const xg = card.querySelector('[id^="xgwrapper-"]');
    if (xg && xg.id) {
      const m = xg.id.match(/(\d{15,25})$/);
      if (m) {
        const authorLink = card.querySelector('a[href^="/@"]');
        const authorMatch = authorLink ? (authorLink.getAttribute("href") || "").match(/^\/@[\w.-]+/) : null;
        const author = authorMatch ? authorMatch[0] : "/@tiktok";
        return `https://www.tiktok.com${author}/video/${m[1]}`;
      }
    }

    if (/\/video\/\d+/.test(location.pathname)) {
      return cleanTikTokHref(location.href);
    }
    return null;
  }

  function syncRouteDock() {
    const existing = document.getElementById("flow-tt-dock");
    if (!isVideoOrProfileRoute(location.pathname)) {
      if (existing) existing.remove();
      return;
    }
    if (existing) return;

    const dock = document.createElement("div");
    dock.id = "flow-tt-dock";
    dock.className = "flow-floating-dock";

    const btnNoWm = document.createElement("button");
    btnNoWm.type = "button";
    btnNoWm.className = "flow-dock-btn tt";
    btnNoWm.textContent = "Sem Marca";
    btnNoWm.title = "Baixar vídeo do TikTok sem marca d'água";
    btnNoWm.addEventListener("click", () => {
      const url = cleanTikTokHref(location.href);
      triggerTtDownload({
        url,
        mediaType: "video",
        qualityLabel: "Sem marca d'água (Melhor qualidade)",
        title: document.title.replace(/ \| TikTok$/, "").trim() || url
      });
    });

    const btnH264 = document.createElement("button");
    btnH264.type = "button";
    btnH264.className = "flow-dock-btn";
    btnH264.textContent = "H.264";
    btnH264.title = "Compatível com WhatsApp e Celular (sem marca d'água)";
    btnH264.addEventListener("click", () => {
      const url = cleanTikTokHref(location.href);
      triggerTtDownload({
        url,
        mediaType: "video",
        qualityLabel: "Sem marca d'água (Compatível H.264 / WhatsApp)",
        title: document.title.replace(/ \| TikTok$/, "").trim() || url
      });
    });

    const btnMp3 = document.createElement("button");
    btnMp3.type = "button";
    btnMp3.className = "flow-dock-btn";
    btnMp3.textContent = "MP3";
    btnMp3.addEventListener("click", () => {
      const url = cleanTikTokHref(location.href);
      triggerTtDownload({
        url,
        mediaType: "audio",
        qualityLabel: "MP3 (320 kbps)",
        title: document.title.replace(/ \| TikTok$/, "").trim() || url
      });
    });

    dock.append(btnNoWm, btnH264, btnMp3);
    document.body.appendChild(dock);
  }

  function injectFeedButtons() {
    const selectors = [
      '[data-e2e="recommend-list-item-container"]',
      '[data-e2e="user-post-item"]',
      '[data-e2e="search_video-item"]',
      "article"
    ];
    const cards = document.querySelectorAll(selectors.join(","));

    for (const card of cards) {
      if (card.querySelector(".flow-tt-card-bar")) continue;
      const videoUrl = findCardVideoUrl(card);
      if (!videoUrl) continue;

      const bar = document.createElement("div");
      bar.className = "flow-tt-card-bar";

      const btnNoWm = document.createElement("button");
      btnNoWm.type = "button";
      btnNoWm.className = "flow-tt-mini-btn primary";
      btnNoWm.textContent = "Sem Marca";
      btnNoWm.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        triggerTtDownload({
          url: videoUrl,
          mediaType: "video",
          qualityLabel: "Sem marca d'água (Melhor qualidade)",
          title: videoUrl
        });
      });

      const btnH264 = document.createElement("button");
      btnH264.type = "button";
      btnH264.className = "flow-tt-mini-btn";
      btnH264.textContent = "H.264";
      btnH264.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        triggerTtDownload({
          url: videoUrl,
          mediaType: "video",
          qualityLabel: "Sem marca d'água (Compatível H.264 / WhatsApp)",
          title: videoUrl
        });
      });

      const btnMp3 = document.createElement("button");
      btnMp3.type = "button";
      btnMp3.className = "flow-tt-mini-btn";
      btnMp3.textContent = "MP3";
      btnMp3.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        triggerTtDownload({
          url: videoUrl,
          mediaType: "audio",
          qualityLabel: "MP3 (320 kbps)",
          title: videoUrl
        });
      });

      bar.append(btnNoWm, btnH264, btnMp3);
      card.appendChild(bar);
    }
  }

  function syncAll() {
    if (!bridge.isRuntimeValid()) {
      teardown();
      return;
    }
    if (location.href !== lastUrl) {
      lastUrl = location.href;
      const oldDock = document.getElementById("flow-tt-dock");
      if (oldDock) oldDock.remove();
    }
    syncRouteDock();
    injectFeedButtons();
  }

  window.addEventListener("popstate", syncAll);

  let scheduled = false;
  observer = new MutationObserver(() => {
    if (!bridge.isRuntimeValid()) {
      teardown();
      return;
    }
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      syncAll();
    });
  });

  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
    syncAll();
  }
  timerId = setInterval(syncAll, 900);
})();
