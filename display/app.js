(() => {
  const params = new URLSearchParams(window.location.search);
  const cfg = window.HOMY_CONFIG || {};
  const API_BASE = (cfg.serverUrl || params.get("api") || "").replace(/\/+$/, "");
  const SCREEN_CODE = cfg.screenCode || params.get("screen") || "homy-main-24";
  const CACHE_KEY = `homy_display_cache_${SCREEN_CODE}`;
  const UI_VERSION = "20261223-17";

  let currentData = null;
  let carouselIdx = 0;
  let carouselTimer = null;
  let carouselIntervalMs = 7000;
  let refreshDebounce = null;
  let sseRetryMs = 2000;
  let sseSource = null;

  document.addEventListener("contextmenu", (e) => e.preventDefault());

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function resolveUrl(relOrAbs) {
    if (!relOrAbs) return "";
    if (/^https?:\/\//i.test(relOrAbs)) return relOrAbs;
    return `${API_BASE}${relOrAbs}`;
  }

  function fallbackCategoryEmoji(name, type) {
    if (type === "combo" || /套餐|两喝/.test(name)) return "✨";
    if (/咖啡|拿铁|美式/.test(name)) return "☕";
    if (/果汁|果饮/.test(name)) return "🍊";
    if (/茶饮|茶/.test(name)) return "🍵";
    if (/无咖啡/.test(name)) return "🍹";
    if (/甜品|烘焙|蛋糕/.test(name)) return "🍰";
    if (/沙拉/.test(name)) return "🥗";
    if (/炖汤|汤/.test(name)) return "🍲";
    if (/下午茶/.test(name)) return "🍑";
    if (/简餐|轻食|三明治|意面/.test(name)) return "🥪";
    return "";
  }

  function categoryLineArt(name) {
    const svg = (inner) =>
      `<svg class="cat-watermark" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
    if (/咖啡|拿铁|美式/.test(name)) {
      // Minimalist coffee cup + saucer + gentle steam + bean
      return svg(`
        <path d="M26 54 H80 V78 C80 92 69 100 53 100 C37 100 26 92 26 78 Z"/>
        <path d="M80 60 H90 C97 60 101 65 101 71 C101 77 97 82 90 82 H80"/>
        <path d="M18 106 H88"/>
        <path d="M40 42 C38 36 44 32 42 25"/>
        <path d="M54 40 C52 33 58 29 56 21"/>
        <path d="M68 42 C66 36 72 32 70 25"/>
        <ellipse cx="94" cy="34" rx="8" ry="11" transform="rotate(-24 94 34)"/>
        <path d="M90 25 C94 31 94 37 98 43"/>
      `);
    }
    if (/无咖啡/.test(name)) {
      // Minimalist iced drink glass + straw + citrus slice
      return svg(`
        <path d="M36 38 H84 L78 104 H42 Z"/>
        <path d="M38 56 C48 52 58 60 68 56 C74 54 79 55 82 57"/>
        <path d="M64 16 L58 68"/>
        <circle cx="82" cy="38" r="14"/>
        <path d="M82 28 V48 M72 38 H92"/>
        <rect x="46" y="70" width="12" height="12" rx="2" transform="rotate(-12 52 76)"/>
        <rect x="61" y="78" width="11" height="11" rx="2" transform="rotate(14 66 83)"/>
      `);
    }
    if (/果汁|果饮/.test(name)) {
      // Minimalist citrus half + leaf
      return svg(`
        <circle cx="62" cy="66" r="34"/>
        <circle cx="62" cy="66" r="26"/>
        <path d="M62 40 V92 M36 66 H88 M44 48 L80 84 M80 48 L44 84"/>
        <path d="M62 32 C64 20 76 14 86 18 C82 28 72 34 62 32 Z"/>
      `);
    }
    if (/茶饮|茶/.test(name)) {
      // Minimalist teapot + leaf
      return svg(`
        <path d="M32 58 C32 46 44 42 58 42 C72 42 84 46 84 58 V76 C84 90 73 98 58 98 C43 98 32 90 32 76 Z"/>
        <path d="M46 42 C46 35 51 32 58 32 C65 32 70 35 70 42"/>
        <path d="M84 54 C96 54 102 60 102 68 C102 76 96 82 84 82"/>
        <path d="M32 62 C22 60 18 52 16 46"/>
        <path d="M48 70 C54 62 66 62 70 70 C64 78 52 78 48 70 Z"/>
      `);
    }
    if (/甜品|烘焙|蛋糕/.test(name)) {
      // Minimalist cake slice
      return svg(`
        <path d="M22 86 L96 86 L96 52 L22 66 Z"/>
        <path d="M22 66 L76 34 L96 52"/>
        <path d="M22 76 H96"/>
        <circle cx="64" cy="40" r="6"/>
        <path d="M64 34 C66 26 72 24 76 26"/>
      `);
    }
    if (/沙拉/.test(name)) {
      // Minimalist salad bowl + botanical leaves
      return svg(`
        <path d="M22 64 H98 C96 88 80 100 60 100 C40 100 24 88 22 64 Z"/>
        <path d="M44 100 H76"/>
        <path d="M42 64 C36 48 44 36 56 36 C56 48 50 58 42 64 Z"/>
        <path d="M62 64 C62 46 74 34 86 38 C84 52 74 60 62 64 Z"/>
        <circle cx="56" cy="54" r="5"/>
      `);
    }
    if (/炖汤|汤/.test(name)) {
      // Minimalist ceramic stew pot + steam
      return svg(`
        <path d="M26 58 H94 V76 C94 92 80 102 60 102 C40 102 26 92 26 76 Z"/>
        <path d="M20 58 H100"/>
        <path d="M34 58 C36 46 46 42 60 42 C74 42 84 46 86 58"/>
        <circle cx="60" cy="38" r="4"/>
        <path d="M46 30 C44 24 49 21 47 15"/>
        <path d="M74 30 C72 24 77 21 75 15"/>
      `);
    }
    if (/下午茶/.test(name)) {
      // Minimalist dessert bowl + osmanthus/blossom
      return svg(`
        <path d="M24 68 H96 C92 88 78 98 60 98 C42 98 28 88 24 68 Z"/>
        <path d="M74 68 L94 34"/>
        <circle cx="48" cy="44" r="5"/>
        <circle cx="60" cy="36" r="4"/>
        <circle cx="68" cy="48" r="4"/>
        <path d="M38 56 C46 50 56 54 64 56"/>
      `);
    }
    if (/简餐|轻食|披萨|三明治/.test(name)) {
      // Minimalist artisan pizza slice
      return svg(`
        <path d="M24 36 C48 24 76 24 98 38 L58 102 Z"/>
        <path d="M30 44 C50 34 72 34 90 45"/>
        <circle cx="56" cy="58" r="6"/>
        <circle cx="70" cy="64" r="5"/>
        <circle cx="58" cy="78" r="5"/>
      `);
    }
    return "";
  }

  function resolveCategoryFeatured(cat) {
    const count = Math.max(0, Number(cat.featured_count || 0));
    const allProds = cat.products || [];
    if (count === 0 || allProds.length === 0) {
      return { featured: [], regular: allProds };
    }
    const prodById = new Map(allProds.map((p) => [p.id, p]));
    const featured = [];
    const seen = new Set();

    for (const id of cat.featured_product_ids || []) {
      const p = prodById.get(Number(id));
      if (p && !seen.has(p.id) && featured.length < count) {
        featured.push(p);
        seen.add(p.id);
      }
    }
    // If user requested more featured slots than explicitly picked, auto-fill from recommended/first items
    if (featured.length < count) {
      const candidates = [
        ...allProds.filter((p) => !seen.has(p.id) && p.badge),
        ...allProds.filter((p) => !seen.has(p.id) && !p.badge),
      ];
      for (const p of candidates) {
        if (featured.length >= count) break;
        featured.push(p);
        seen.add(p.id);
      }
    }
    const regular = allProds.filter((p) => !seen.has(p.id));
    return { featured, regular };
  }

  function setConnStatus(online) {
    const dot = document.getElementById("conn-dot");
    if (!dot) return;
    dot.classList.toggle("offline", !online);
    dot.title = online ? "实时同步中" : "离线缓存模式（正在重连）";
  }

  /**
   * Order-preserving optimal partition of categories into `colCount` columns
   * so left-to-right reading order is preserved and max column height is minimized.
   */
  function partitionCategories(categories, colCount) {
    const n = categories.length;
    const k = Math.max(1, Math.min(colCount, n || 1));
    if (n === 0) return Array.from({ length: colCount }, () => []);

    const weights = categories.map((c) => {
      const { featured, regular } = resolveCategoryFeatured(c);
      const featuredWeight = featured.length * 2.55;
      const itemWeight = regular.reduce((sum, p) => {
        const vList = p.variants || [];
        if (vList.length === 0) return sum + 1.0;
        const samePrice = vList.every((v) => v.price === vList[0].price);
        return sum + (samePrice ? 1.0 + vList.length * 0.62 : 1.75);
      }, 0);
      return 1.65 + featuredWeight + itemWeight;
    });

    // DP: dp[i][j] = min possible max-column-weight splitting first i cats into j cols
    const prefix = [0];
    for (let i = 0; i < n; i++) prefix.push(prefix[i] + weights[i]);

    const dp = Array.from({ length: n + 1 }, () => Array(k + 1).fill(Infinity));
    const split = Array.from({ length: n + 1 }, () => Array(k + 1).fill(0));
    dp[0][0] = 0;

    for (let i = 1; i <= n; i++) {
      for (let j = 1; j <= Math.min(i, k); j++) {
        for (let prev = j - 1; prev < i; prev++) {
          const colW = prefix[i] - prefix[prev];
          const cost = Math.max(dp[prev][j - 1], colW);
          if (cost < dp[i][j]) {
            dp[i][j] = cost;
            split[i][j] = prev;
          }
        }
      }
    }

    const cols = Array.from({ length: k }, () => []);
    let cur = n;
    for (let j = k; j >= 1; j--) {
      const prev = split[cur][j];
      cols[j - 1] = categories.slice(prev, cur);
      cur = prev;
    }
    return cols;
  }

  function renderCarousel() {
    const container = document.getElementById("carousel-pair");
    if (!container || !currentData) return;
    const allPool = currentData.slides?.all || [];
    const leftPool = currentData.slides?.left || [];
    const centerPool = (currentData.slides?.center || []).length
      ? currentData.slides.center
      : allPool;
    const rightPool = currentData.slides?.right || [];

    const leftSlide = leftPool.length ? leftPool[carouselIdx % leftPool.length] : null;
    const centerSlide = centerPool.length ? centerPool[(carouselIdx + 1) % centerPool.length] : null;
    const rightSlide = rightPool.length ? rightPool[carouselIdx % rightPool.length] : null;

    const cards = [
      { slide: leftSlide, slotClass: "slot-left", fallbackTag: "门店活动", fallbackEn: "ACTIVITY" },
      { slide: centerSlide, slotClass: "slot-center", fallbackTag: "招牌主打", fallbackEn: "SPECIAL" },
      { slide: rightSlide, slotClass: "slot-right", fallbackTag: "推荐单品", fallbackEn: "SIGNATURE" },
    ];

    container.innerHTML = cards
      .map(({ slide, slotClass, fallbackTag, fallbackEn }) => {
        if (!slide) {
          return `
            <article class="slide-card ${slotClass}">
              <div class="slide-photo">
                <div class="slide-photo-placeholder">
                  <span>Homy</span>
                  <span class="slide-photo-hint">${fallbackEn}</span>
                </div>
              </div>
              <div class="slide-body">
                <span class="slide-tag">${fallbackTag}</span>
                <div class="slide-title">欢迎光临 Homy</div>
                <div class="slide-subtitle">现烘精品咖啡 · 每日新鲜出品</div>
              </div>
            </article>`;
        }
        const photoUrl = slide.media ? resolveUrl(slide.media.webp_url) : "";
        return `
          <article class="slide-card ${slotClass}">
            <div class="slide-photo">
              ${
                photoUrl
                  ? `<img src="${esc(photoUrl)}" alt="${esc(slide.title_text)}" />`
                  : `<div class="slide-photo-placeholder">
                       <span>${esc(slide.tag_text || "Homy")}</span>
                       <span class="slide-photo-hint">${fallbackEn}</span>
                     </div>`
              }
            </div>
            <div class="slide-body">
              ${slide.tag_text ? `<span class="slide-tag">${esc(slide.tag_text)}</span>` : ""}
              <div class="slide-title">${esc(slide.title_text)}</div>
              ${slide.subtitle_text ? `<div class="slide-subtitle">${esc(slide.subtitle_text)}</div>` : ""}
            </div>
          </article>`;
      })
      .join("");
  }

  function startCarouselTimer(intervalSec) {
    const ms = Math.max(2000, Number(intervalSec || 7) * 1000);
    if (carouselTimer && carouselIntervalMs === ms) return;
    carouselIntervalMs = ms;
    if (carouselTimer) clearInterval(carouselTimer);
    carouselTimer = setInterval(() => {
      carouselIdx += 1;
      renderCarousel();
    }, carouselIntervalMs);
  }

  function renderMenu() {
    const container = document.getElementById("menu-columns");
    if (!container || !currentData) return;

    const screen = currentData.screen || {};
    const showPhotos = Boolean(screen.show_item_photos);
    const colCount = Math.max(1, Math.min(6, Number(screen.menu_columns || 4)));
    document.documentElement.style.setProperty("--menu-cols", String(colCount));

    const categories = (currentData.categories || []).filter((c) => (c.products || []).length > 0);
    const columns = partitionCategories(categories, colCount);

    container.innerHTML = columns
      .map((colCats) => {
        const cardsHtml = colCats
          .map((cat) => {
            const emoji = (cat.emoji !== undefined && cat.emoji !== null && cat.emoji !== "")
              ? cat.emoji
              : fallbackCategoryEmoji(cat.name, cat.category_type);
            const { featured, regular } = resolveCategoryFeatured(cat);

            const featuredHtml = featured.length
              ? `<div class="cat-featured-list">
                  ${featured
                    .map((p, idx) => {
                      const soldOut = p.status === "sold_out";
                      const variants = p.variants || [];
                      const hasVariants = variants.length > 0;
                      const photoUrl = p.media ? resolveUrl(p.media.webp_url || p.media.thumb_url) : "";
                      const tagLabel = soldOut
                        ? "今日售罄"
                        : p.badge
                          ? p.badge
                          : p.item_type === "combo"
                            ? "超值套餐"
                            : "主打推荐";
                      const subHtml = hasVariants
                        ? `<div class="cat-hero-variants">
                            ${variants
                              .map((v) => `<span class="cat-hero-vchip ${v.status === "sold_out" ? "is-sold-out" : ""}">${esc(v.name)} <strong>¥${v.price}</strong></span>`)
                              .join("")}
                           </div>`
                        : p.description
                          ? `<div class="cat-hero-sub">${esc(p.description)}</div>`
                          : "";
                      return `
                        <article class="cat-hero-card ${idx % 2 === 1 ? "alt" : ""} ${soldOut ? "is-sold-out" : ""}">
                          <div class="cat-hero-photo">
                            ${
                              photoUrl
                                ? `<img src="${esc(photoUrl)}" alt="${esc(p.name)}" />`
                                : `<div class="cat-hero-placeholder">
                                     <span>${esc((p.name || "H").slice(0, 2))}</span>
                                   </div>`
                            }
                          </div>
                          <div class="cat-hero-body">
                            <div class="cat-hero-top">
                              <span class="cat-hero-tag">${esc(tagLabel)}</span>
                              ${!hasVariants ? `<span class="cat-hero-price">¥${p.price}</span>` : ""}
                            </div>
                            <div class="cat-hero-title">${esc(p.name)}</div>
                            ${subHtml}
                          </div>
                        </article>`;
                    })
                    .join("")}
                 </div>`
              : "";

            const itemsHtml = regular
              .map((p) => {
                const soldOut = p.status === "sold_out";
                const variants = p.variants || [];
                const hasVariants = variants.length > 0;
                const thumbUrl = p.media ? resolveUrl(p.media.thumb_url) : "";
                const thumbHtml = showPhotos
                  ? thumbUrl
                    ? `<img class="item-thumb" src="${esc(thumbUrl)}" alt="${esc(p.name)}" />`
                    : `<div class="item-thumb-slot">${esc((p.name || "H").slice(0, 1))}</div>`
                  : "";

                const unitHint = p.description && /^\/\S+$/.test(p.description.trim()) ? p.description.trim() : "";
                const allSamePrice = hasVariants && variants.every((v) => v.price === variants[0].price);
                const sharedPrice = allSamePrice ? variants[0].price : p.price;

                const variantsHtml = hasVariants
                  ? allSamePrice
                    ? `<div class="variant-sublist">
                        ${variants
                          .map((v) => {
                            const vSold = v.status === "sold_out";
                            return `<div class="variant-subitem ${vSold ? "is-sold-out" : ""}"><span class="variant-bullet">·</span><span>${esc(v.name)}</span>${vSold ? `<span class="item-sold-tag">售罄</span>` : ""}</div>`;
                          })
                          .join("")}
                       </div>`
                    : `<div class="variant-line">
                        ${variants
                          .map((v) => {
                            const vSold = v.status === "sold_out";
                            return `<span class="variant-chip ${vSold ? "is-sold-out" : ""}">${esc(v.name)} <strong>¥${v.price}</strong>${vSold ? " 售罄" : ""}</span>`;
                          })
                          .join("")}
                       </div>`
                  : "";

                const badgeText = p.badge ? (p.badge === "推荐" ? "★ 推荐" : p.badge) : "";

                return `
                  <div class="item-row ${soldOut ? "is-sold-out" : ""}">
                    ${thumbHtml}
                    <div class="item-main">
                      <div class="item-line">
                        <span class="item-name">${esc(p.name)}</span>
                        ${badgeText && !soldOut ? `<span class="item-badge">${esc(badgeText)}</span>` : ""}
                        ${soldOut ? `<span class="item-sold-tag">售罄</span>` : ""}
                        ${
                          !hasVariants || allSamePrice
                            ? `<span class="dot-leader"></span><span class="item-price">¥${sharedPrice}${unitHint ? `<span class="item-unit">${esc(unitHint)}</span>` : ""}</span>`
                            : ""
                        }
                      </div>
                      ${variantsHtml}
                    </div>
                  </div>`;
              })
              .join("");

            const cardWeight = Number(
              (1.6 + featured.length * 2.6 + regular.reduce((s, p) => s + ((p.variants || []).length > 0 ? 1.7 : 1.0), 0)).toFixed(2)
            );

            return `
              <section class="cat-card" style="flex: ${cardWeight} 1 auto;">
                ${categoryLineArt(cat.name)}
                <div class="cat-header">
                  <span class="cat-title">${esc(cat.name)}</span>
                  ${emoji ? `<span class="cat-emoji" aria-hidden="true">${esc(emoji)}</span>` : ""}
                  ${cat.category_type === "combo" ? `<span class="cat-badge">套餐</span>` : ""}
                </div>
                ${featuredHtml}
                ${regular.length ? `<div class="item-list">${itemsHtml}</div>` : ""}
              </section>`;
          })
          .join("");
        return `<div class="menu-col">${cardsHtml}</div>`;
      })
      .join("");
  }

  function applyData(data) {
    currentData = data;
    const screen = data.screen || {};
    document.body.className = screen.theme === "oat-light" ? "theme-oat-light" : "theme-espresso-dark";

    const brandEl = document.getElementById("brand-title");
    if (brandEl) {
      const rawTitle = (screen.brand_title || "HOMY 後素").trim();
      // Art wordmark split: Latin (Cinzel luxury serif) + Chinese (Ma Shan Zheng calligraphy) + artisan seal
      const m = rawTitle.match(/^([A-Za-z0-9&.\-\s]+?)\s+([^\x00-\x7F].*)$/);
      if (m) {
        const en = m[1].trim();
        const zh = m[2].trim();
        const sealChar = zh.slice(-1);
        brandEl.innerHTML =
          `<span class="brand-en">${esc(en)}</span>` +
          `<span class="brand-sep" aria-hidden="true"></span>` +
          `<span class="brand-zh">${esc(zh)}</span>` +
          `<span class="brand-seal" aria-hidden="true">${esc(sealChar)}</span>`;
      } else {
        const hasZh = /[^\x00-\x7F]/.test(rawTitle);
        brandEl.innerHTML = hasZh
          ? `<span class="brand-zh">${esc(rawTitle)}</span>`
          : `<span class="brand-en">${esc(rawTitle)}</span>`;
      }
    }

    const ssidEl = document.getElementById("wifi-ssid");
    const pwEl = document.getElementById("wifi-password");
    if (ssidEl) ssidEl.textContent = screen.wifi_ssid || "";
    if (pwEl) pwEl.textContent = screen.wifi_password || "";

    renderCarousel();
    renderMenu();
    startCarouselTimer(screen.carousel_interval_sec);
  }

  function loadCache() {
    try {
      const raw = localStorage.getItem(CACHE_KEY);
      if (raw) applyData(JSON.parse(raw));
    } catch {
      // Ignore corrupt cache
    }
  }

  async function fetchDisplayData() {
    try {
      const res = await fetch(`${API_BASE}/api/v1/public/display/${encodeURIComponent(SCREEN_CODE)}`, {
        cache: "no-store",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      if (!json.ok || !json.data) throw new Error("Invalid payload");
      if (json.data.ui_version && json.data.ui_version !== UI_VERSION) {
        window.location.reload();
        return;
      }
      applyData(json.data);
      try {
        localStorage.setItem(CACHE_KEY, JSON.stringify(json.data));
      } catch {
        // Ignore storage quota errors
      }
      setConnStatus(true);
    } catch {
      setConnStatus(false);
    }
  }

  function scheduleRefresh() {
    clearTimeout(refreshDebounce);
    refreshDebounce = setTimeout(fetchDisplayData, 280);
  }

  function connectSSE() {
    if (sseSource) {
      sseSource.close();
      sseSource = null;
    }
    try {
      const es = new EventSource(`${API_BASE}/api/v1/events`);
      sseSource = es;

      const onUpdate = () => scheduleRefresh();
      es.addEventListener("connected", () => {
        sseRetryMs = 2000;
        setConnStatus(true);
        scheduleRefresh();
      });
      es.addEventListener("menu.updated", onUpdate);
      es.addEventListener("slides.updated", onUpdate);
      es.addEventListener("screen.updated", onUpdate);
      es.addEventListener("media.updated", onUpdate);
      es.addEventListener("daily.reset", onUpdate);

      es.onerror = () => {
        setConnStatus(false);
        es.close();
        sseSource = null;
        const wait = sseRetryMs;
        sseRetryMs = Math.min(10000, sseRetryMs * 2);
        setTimeout(connectSSE, wait);
      };
    } catch {
      setConnStatus(false);
      setTimeout(connectSSE, 5000);
    }
  }

  // Prevent display sleep when viewed directly in a browser (Edge / Chrome Wake Lock API)
  let wakeLock = null;
  async function requestWakeLock() {
    if (!("wakeLock" in navigator)) return;
    try {
      wakeLock = await navigator.wakeLock.request("screen");
      wakeLock.addEventListener("release", () => { wakeLock = null; });
    } catch {
      // Ignore if browser/OS rejects Wake Lock
    }
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && !wakeLock) {
      requestWakeLock();
    }
  });

  loadCache();
  fetchDisplayData();
  connectSSE();
  requestWakeLock();
  setInterval(fetchDisplayData, 5 * 60 * 1000);
})();
