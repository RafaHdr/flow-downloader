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
    document.querySelectorAll("#flow-ig-dock, .flow-ig-card-bar").forEach((el) => el.remove());
  }

  bridge.registerCleanup(teardown);

  function isDirectMediaRoute(pathname) {
    return /^\/(reel|reels|p|tv|stories)\//.test(pathname);
  }

  function cleanInstagramHref(href) {
    try {
      const u = new URL(href, location.origin);
      return `${u.origin}${u.pathname}`;
    } catch (_e) {
      return href;
    }
  }

  function pickLargestSrcsetUrl(srcset) {
    if (!srcset) return null;
    let bestUrl = null;
    let bestW = -1;
    for (const part of srcset.split(",")) {
      const tokens = part.trim().split(/\s+/);
      if (!tokens[0]) continue;
      const wStr = tokens[1] || "";
      const w = parseInt(wStr.replace(/\D/g, ""), 10) || 0;
      if (w >= bestW) {
        bestW = w;
        bestUrl = tokens[0];
      }
    }
    return bestUrl;
  }

  function isContentImageUrl(url) {
    if (!url || !url.startsWith("http")) return false;
    if (!/(cdninstagram\.com|fbcdn\.net)/i.test(url)) return false;
    if (/static\.cdninstagram\.com|\/rsrc\.php|profile_pic|s150x150|s100x100|p50x50|p150x150/i.test(url)) {
      return false;
    }
    return true;
  }

  function collectVisibleImageUrls(rootEl) {
    const scope = rootEl || document.querySelector('[role="dialog"]') || document.querySelector("main") || document.body;
    if (!scope) return [];
    const seen = new Set();
    const out = [];
    for (const img of scope.querySelectorAll("img")) {
      const w = Math.max(img.naturalWidth || 0, img.width || 0, img.clientWidth || 0);
      const h = Math.max(img.naturalHeight || 0, img.height || 0, img.clientHeight || 0);
      if (w < 180 || h < 180) continue;
      const alt = (img.getAttribute("alt") || "").toLowerCase();
      if (alt.includes("foto do perfil") || alt.includes("profile picture")) continue;
      const candidate = pickLargestSrcsetUrl(img.getAttribute("srcset")) || img.currentSrc || img.src;
      if (!isContentImageUrl(candidate) || seen.has(candidate)) continue;
      seen.add(candidate);
      out.push(candidate);
    }
    return out;
  }

  function findActiveMediaContainer() {
    return (
      document.querySelector('[role="dialog"] article') ||
      document.querySelector('[role="dialog"]') ||
      document.querySelector("main article") ||
      document.querySelector("main") ||
      document.body
    );
  }

  function triggerIgDownload({ url, mediaType, qualityLabel, title, fallbackImageUrls }) {
    const payload = {
      url,
      media_type: mediaType,
      quality_label: qualityLabel,
      embed_metadata: true,
      title: title || url
    };
    if (Array.isArray(fallbackImageUrls) && fallbackImageUrls.length > 0) {
      payload.fallback_image_urls = fallbackImageUrls;
    }
    bridge.startDownload("ig", payload);
  }

  function syncRouteDock() {
    const existing = document.getElementById("flow-ig-dock");
    if (!isDirectMediaRoute(location.pathname)) {
      if (existing) existing.remove();
      return;
    }

    const isPhotoCapableRoute = /^\/(p|stories)\//.test(location.pathname);
    const activeContainer = findActiveMediaContainer();
    const containerHasVideo = Boolean(activeContainer && activeContainer.querySelector("video"));
    const primaryIsPhoto = isPhotoCapableRoute && !containerHasVideo;
    const expectedModeTag = `${isPhotoCapableRoute ? "1" : "0"}:${primaryIsPhoto ? "p" : "v"}`;

    if (existing && existing.dataset.modeTag === expectedModeTag) return;
    if (existing) existing.remove();

    const dock = document.createElement("div");
    dock.id = "flow-ig-dock";
    dock.className = "flow-floating-dock";
    dock.dataset.modeTag = expectedModeTag;

    const targetUrl = cleanInstagramHref(location.href);

    if (isPhotoCapableRoute) {
      const btnPhoto = document.createElement("button");
      btnPhoto.type = "button";
      btnPhoto.className = `flow-dock-btn${primaryIsPhoto ? " ig" : ""}`;
      btnPhoto.textContent = "Baixar Foto";
      btnPhoto.title = "Baixar foto ou carrossel do Instagram em alta qualidade";
      btnPhoto.addEventListener("click", () => {
        const container = findActiveMediaContainer();
        triggerIgDownload({
          url: cleanInstagramHref(location.href),
          mediaType: "photo",
          qualityLabel: "Melhor qualidade (JPG Original)",
          title: document.title || targetUrl,
          fallbackImageUrls: collectVisibleImageUrls(container)
        });
      });
      dock.appendChild(btnPhoto);
    }

    const btnOrig = document.createElement("button");
    btnOrig.type = "button";
    btnOrig.className = `flow-dock-btn${primaryIsPhoto ? "" : " ig"}`;
    btnOrig.textContent = "Baixar MP4";
    btnOrig.addEventListener("click", () => {
      const container = findActiveMediaContainer();
      triggerIgDownload({
        url: cleanInstagramHref(location.href),
        mediaType: "video",
        qualityLabel: "Melhor qualidade (Original MP4)",
        title: document.title || targetUrl,
        fallbackImageUrls: collectVisibleImageUrls(container)
      });
    });

    const btnH264 = document.createElement("button");
    btnH264.type = "button";
    btnH264.className = "flow-dock-btn";
    btnH264.textContent = "H.264";
    btnH264.title = "Compatível com WhatsApp e Celular";
    btnH264.addEventListener("click", () =>
      triggerIgDownload({
        url: cleanInstagramHref(location.href),
        mediaType: "video",
        qualityLabel: "Compatível H.264 (WhatsApp / Celular)",
        title: document.title || targetUrl
      })
    );

    const btnMp3 = document.createElement("button");
    btnMp3.type = "button";
    btnMp3.className = "flow-dock-btn";
    btnMp3.textContent = "MP3";
    btnMp3.addEventListener("click", () =>
      triggerIgDownload({
        url: cleanInstagramHref(location.href),
        mediaType: "audio",
        qualityLabel: "MP3 (320 kbps)",
        title: document.title || targetUrl
      })
    );

    dock.append(btnOrig, btnH264, btnMp3);
    document.body.appendChild(dock);
  }

  function findArticlePermalink(article) {
    const links = article.querySelectorAll('a[href*="/reel/"], a[href*="/reels/"], a[href*="/p/"], a[href*="/tv/"]');
    for (const a of links) {
      const href = a.getAttribute("href");
      if (href && /^\/([^/]+\/)?(reel|reels|p|tv)\/[^/?#]+/.test(href)) {
        return cleanInstagramHref(href);
      }
    }
    if (isDirectMediaRoute(location.pathname)) {
      return cleanInstagramHref(location.href);
    }
    return null;
  }

  function injectArticleButtons() {
    const articles = document.querySelectorAll("article");
    for (const article of articles) {
      if (article.querySelector(".flow-ig-card-bar")) continue;
      const postUrl = findArticlePermalink(article);
      if (!postUrl) continue;

      const isPostRoute = postUrl.includes("/p/");
      const hasVideo = Boolean(article.querySelector("video")) || postUrl.includes("/reel/") || postUrl.includes("/tv/");
      if (!hasVideo && !isPostRoute) continue;

      const bar = document.createElement("div");
      bar.className = "flow-ig-card-bar";

      const isPhotoPrimary = isPostRoute && !hasVideo;

      if (isPhotoPrimary) {
        const btnFoto = document.createElement("button");
        btnFoto.type = "button";
        btnFoto.className = "flow-ig-mini-btn primary";
        btnFoto.textContent = "Baixar Foto";
        btnFoto.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          triggerIgDownload({
            url: postUrl,
            mediaType: "photo",
            qualityLabel: "Melhor qualidade (JPG Original)",
            title: postUrl,
            fallbackImageUrls: collectVisibleImageUrls(article)
          });
        });

        const btnMp4 = document.createElement("button");
        btnMp4.type = "button";
        btnMp4.className = "flow-ig-mini-btn";
        btnMp4.textContent = "MP4";
        btnMp4.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          triggerIgDownload({
            url: postUrl,
            mediaType: "video",
            qualityLabel: "Melhor qualidade (Original MP4)",
            title: postUrl,
            fallbackImageUrls: collectVisibleImageUrls(article)
          });
        });

        const btnMp3 = document.createElement("button");
        btnMp3.type = "button";
        btnMp3.className = "flow-ig-mini-btn";
        btnMp3.textContent = "MP3";
        btnMp3.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          triggerIgDownload({
            url: postUrl,
            mediaType: "audio",
            qualityLabel: "MP3 (320 kbps)",
            title: postUrl
          });
        });

        bar.append(btnFoto, btnMp4, btnMp3);
      } else {
        const btnMp4 = document.createElement("button");
        btnMp4.type = "button";
        btnMp4.className = "flow-ig-mini-btn primary";
        btnMp4.textContent = "Baixar MP4";
        btnMp4.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          triggerIgDownload({
            url: postUrl,
            mediaType: "video",
            qualityLabel: "Melhor qualidade (Original MP4)",
            title: postUrl,
            fallbackImageUrls: collectVisibleImageUrls(article)
          });
        });

        const btnH264 = document.createElement("button");
        btnH264.type = "button";
        btnH264.className = "flow-ig-mini-btn";
        btnH264.textContent = "H.264";
        btnH264.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          triggerIgDownload({
            url: postUrl,
            mediaType: "video",
            qualityLabel: "Compatível H.264 (WhatsApp / Celular)",
            title: postUrl
          });
        });

        bar.append(btnMp4, btnH264);

        if (isPostRoute) {
          const btnFoto = document.createElement("button");
          btnFoto.type = "button";
          btnFoto.className = "flow-ig-mini-btn";
          btnFoto.textContent = "Foto";
          btnFoto.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            triggerIgDownload({
              url: postUrl,
              mediaType: "photo",
              qualityLabel: "Melhor qualidade (JPG Original)",
              title: postUrl,
              fallbackImageUrls: collectVisibleImageUrls(article)
            });
          });
          bar.appendChild(btnFoto);
        }

        const btnMp3 = document.createElement("button");
        btnMp3.type = "button";
        btnMp3.className = "flow-ig-mini-btn";
        btnMp3.textContent = "MP3";
        btnMp3.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          triggerIgDownload({
            url: postUrl,
            mediaType: "audio",
            qualityLabel: "MP3 (320 kbps)",
            title: postUrl
          });
        });
        bar.appendChild(btnMp3);
      }

      const bookmarkBtn = article.querySelector('svg[aria-label*="Salvar"], svg[aria-label*="Save"]');
      const actionSection = bookmarkBtn ? bookmarkBtn.closest("section") : article.querySelector("section");
      if (actionSection && actionSection.parentElement) {
        actionSection.parentElement.insertBefore(bar, actionSection.nextSibling);
      } else {
        article.appendChild(bar);
      }
    }
  }

  function syncAll() {
    if (!bridge.isRuntimeValid()) {
      teardown();
      return;
    }
    if (location.href !== lastUrl) {
      lastUrl = location.href;
      const oldDock = document.getElementById("flow-ig-dock");
      if (oldDock) oldDock.remove();
    }
    syncRouteDock();
    injectArticleButtons();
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
