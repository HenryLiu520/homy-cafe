import { api, clearAuth, hasAuth, setApiKey, setSessionToken } from "./api.js";

const STATUS_LABEL = {
  available: "在售",
  sold_out: "售罄",
  discontinued: "停售",
};

const SLOT_LABEL = {
  left: "左侧（第1屏）",
  center: "中间（第2屏）",
  right: "右侧（第3屏）",
  any: "混播",
};

const USAGE_LABEL = {
  item: "菜品图",
  slide: "滚动海报",
  general: "通用",
};

const state = {
  tab: "ai",
  categories: [],
  products: [],
  media: [],
  slides: [],
  screen: null,
  productFilters: { q: "", category_id: "", status: "", item_type: "" },
  aiStatus: null,
  aiMessages: [],
  aiAttached: [],
  aiBusy: false,
};

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

let toastTimer = null;
function toast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.color = isError ? "var(--danger)" : "var(--success)";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.textContent = ""; }, 3500);
}

function showModal(html) {
  const root = document.getElementById("modal-root");
  root.innerHTML = `<div class="modal-card">${html}</div>`;
  root.classList.remove("hidden");
  root.onclick = (e) => { if (e.target === root) closeModal(); };
}

function closeModal() {
  const root = document.getElementById("modal-root");
  root.classList.add("hidden");
  root.innerHTML = "";
}

async function refreshCore() {
  const [cats, prods, media, slides, screen] = await Promise.all([
    api.listCategories(),
    api.listProducts(),
    api.listMedia(),
    api.listSlides(),
    api.getScreen("homy-main-24"),
  ]);
  state.categories = cats;
  state.products = prods;
  state.media = media;
  state.slides = slides;
  state.screen = screen;
  updateSidebarBadges();
}

function updateSidebarBadges() {
  const setTxt = (id, v) => {
    const el = document.getElementById(id);
    if (el) el.textContent = String(v);
  };
  setTxt("nav-cnt-products", state.products.length);
  setTxt("nav-cnt-categories", state.categories.length);
  setTxt("nav-cnt-slides", state.slides.length);
  setTxt("nav-cnt-media", state.media.length);

  const statsEl = document.getElementById("topbar-stats");
  if (statsEl) {
    const avail = state.products.filter((p) => p.status === "available").length;
    const sold = state.products.filter((p) => p.status === "sold_out").length;
    const disc = state.products.filter((p) => p.status === "discontinued").length;
    statsEl.innerHTML = `
      <span class="stat-badge">在售 ${avail}</span>
      ${sold > 0 ? `<span class="stat-badge warn">售罄 ${sold}</span>` : ""}
      ${disc > 0 ? `<span class="stat-badge off">停售 ${disc}</span>` : ""}
    `;
  }
}

// ============================================================
// LIVE MINI-SCREEN PREVIEW SCALING & EXPAND MODAL
// ============================================================
function scaleIframeToStage(stageEl, iframeEl) {
  if (!stageEl || !iframeEl) return;
  const w = stageEl.clientWidth;
  if (w > 0) {
    const scale = w / 1920;
    iframeEl.style.transform = `scale(${scale})`;
  }
}

let miniPreviewInited = false;
function initMiniPreview() {
  const stage = document.getElementById("mini-preview-stage");
  const iframe = document.getElementById("mini-preview-iframe");
  if (!stage || !iframe) return;

  const update = () => scaleIframeToStage(stage, iframe);
  requestAnimationFrame(update);
  if (miniPreviewInited) return;
  miniPreviewInited = true;

  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(update).observe(stage);
  }
  window.addEventListener("resize", update);

  const refreshBtn = document.getElementById("btn-preview-refresh");
  if (refreshBtn) {
    refreshBtn.onclick = (e) => {
      e.stopPropagation();
      iframe.src = `/display/?preview_ts=${Date.now()}`;
      toast("预览已刷新");
    };
  }
  const openLarge = () => openLargePreviewModal();
  stage.onclick = openLarge;
  const expandBtn = document.getElementById("btn-preview-expand");
  if (expandBtn) expandBtn.onclick = openLarge;
}

function openLargePreviewModal() {
  const root = document.getElementById("modal-root");
  root.innerHTML = `
    <div class="modal-card modal-preview">
      <div class="row-between" style="margin-bottom:10px;">
        <div class="row">
          <span class="live-dot"></span>
          <strong>27 寸大屏实时预览（16:9 同步）</strong>
        </div>
        <div class="row" style="gap:8px;">
          <a href="/display/" target="_blank" class="btn sm secondary">新窗口全屏打开 ↗</a>
          <button type="button" class="btn sm" id="lp-close">关闭</button>
        </div>
      </div>
      <div id="large-preview-stage" class="large-preview-stage">
        <iframe id="large-preview-iframe" src="/display/?preview_ts=${Date.now()}"></iframe>
      </div>
    </div>
  `;
  root.classList.remove("hidden");
  root.onclick = (e) => { if (e.target === root) closeModal(); };
  document.getElementById("lp-close").onclick = closeModal;
  const st = document.getElementById("large-preview-stage");
  const ifr = document.getElementById("large-preview-iframe");
  requestAnimationFrame(() => scaleIframeToStage(st, ifr));
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(() => scaleIframeToStage(st, ifr)).observe(st);
  }
}

function mediaOptionsHtml(selectedId) {
  return (
    `<option value="">— 不绑定照片 —</option>` +
    state.media
      .map((m) => `<option value="${m.id}" ${Number(selectedId) === m.id ? "selected" : ""}>#${m.id} ${esc(m.title)} (${USAGE_LABEL[m.usage_type] || m.usage_type})</option>`)
      .join("")
  );
}

// ============================================================
// LOGIN & NAVIGATION
// ============================================================
function showLogin() {
  document.getElementById("login-view").classList.remove("hidden");
  document.getElementById("app-view").classList.add("hidden");
}

function showApp() {
  document.getElementById("login-view").classList.add("hidden");
  document.getElementById("app-view").classList.remove("hidden");
}

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errEl = document.getElementById("login-error");
  errEl.textContent = "";
  const pw = document.getElementById("login-password").value.trim();
  const key = document.getElementById("login-apikey").value.trim();
  try {
    if (key) {
      setApiKey(key);
      await api.me();
    } else if (pw) {
      const res = await api.login(pw);
      setSessionToken(res.token);
    } else {
      errEl.textContent = "请输入密码或 API Key";
      return;
    }
    showApp();
    initMiniPreview();
    await refreshCore();
    await switchTab(state.tab);
    connectAdminSSE();
  } catch (err) {
    clearAuth();
    errEl.textContent = err.message;
  }
});

document.getElementById("btn-logout").addEventListener("click", () => {
  clearAuth();
  showLogin();
});

document.getElementById("btn-daily-reset").addEventListener("click", async () => {
  try {
    const res = await api.dailyReset();
    toast(`已刷新：恢复 ${res.reset_products} 个菜品、${res.reset_variants} 个子规格（停售项保留不变）`);
    await switchTab(state.tab);
  } catch (err) {
    toast(err.message, true);
  }
});

const TAB_TITLES = {
  ai: ["✨ AI 店长助手 (DeepSeek)", "像平时聊天一样下达指令：改价、设售罄/停售、加菜、换主打大格、传照片绑定、改滚屏与 Wi-Fi，实时同步大屏"],
  products: ["菜品与套餐", "支持单品、同品不同价子分类、套餐及子类；停售隐藏、售罄显示且每日自动刷新"],
  categories: ["分类管理", "支持设置分类 Emoji、排序，以及每个分类下的主打大格数量与菜品选择"],
  slides: ["顶部三滚屏管理", "支持左/中/右三屏独立轮播；照片与三种文字（角标 / 主标题 / 副标题）严格分开独立编辑"],
  media: ["照片媒体库", "支持照片上传、改名/用途、原地替换、引用数统计与删除"],
  screen: ["屏幕与 Wi-Fi 设置", "修改门店 Wi-Fi 名称/密码、品牌标题、列数、轮播间隔与每日自动刷新时间"],
  system: ["CLI / AI 接入与审计日志", "管理 API Key，查看 CLI 用法、AI Function 工具定义与操作记录"],
};

async function switchTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("hidden", p.id !== `tab-${tab}`));
  const scrollWrap = document.getElementById("content-scroll");
  if (scrollWrap) {
    scrollWrap.classList.toggle("is-fill-mode", tab === "ai");
    scrollWrap.scrollTop = 0;
  }
  const [title, sub] = TAB_TITLES[tab];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;

  try {
    if (tab === "ai") await renderAiTab();
    if (tab === "products") await renderProductsTab();
    if (tab === "categories") await renderCategoriesTab();
    if (tab === "slides") await renderSlidesTab();
    if (tab === "media") await renderMediaTab();
    if (tab === "screen") await renderScreenTab();
    if (tab === "system") await renderSystemTab();
  } catch (err) {
    if (err.status === 401) {
      clearAuth();
      showLogin();
    } else {
      toast(err.message, true);
    }
  }
}

document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));

// ============================================================
// TAB 0: AI STORE MANAGER ASSISTANT (DEEPSEEK)
// ============================================================
function formatAiText(text) {
  return esc(text || "")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\n/g, "<br />");
}

async function renderAiTab() {
  if (!state.aiStatus) {
    try {
      state.aiStatus = await api.aiStatus();
    } catch {
      state.aiStatus = { configured: false };
    }
  }
  const el = document.getElementById("tab-ai");
  const st = state.aiStatus || {};

  const statusHtml = st.configured
    ? `<span class="status-chip status-available">DeepSeek 已连接 · ${esc(st.model)} · ${st.tool_count || 0} 项后台能力</span>`
    : `<span class="status-chip status-discontinued">未配置 DEEPSEEK_API_KEY</span>`;

  const msgsHtml =
    state.aiMessages.length === 0
      ? `
        <div class="ai-welcome">
          <div style="font-size:16px;font-weight:700;margin-bottom:6px;">你好，我是 HOMY 後素 AI 店长助手</div>
          <div class="muted small" style="margin-bottom:12px;">
            你可以直接对我说话管理门店后台，也可以点左下角 <strong>📎 传照片</strong> 后告诉我绑定给哪道菜或哪块滚屏。<br />
            我只执行后台业务操作（改价、上下架、加菜、换图、改滚屏、主打大格、Wi-Fi），所有修改秒级同步 27 寸大屏并记入审计日志。
          </div>
          <div class="row" style="gap:8px;">
            <button type="button" class="btn sm secondary ai-quick" data-q="帮我看看目前有哪些菜品是售罄或停售状态">查售罄 / 停售</button>
            <button type="button" class="btn sm secondary ai-quick" data-q="查看顶部三滚屏现在分别展示什么内容">查顶部三滚屏</button>
            <button type="button" class="btn sm secondary ai-quick" data-q="查看目前每个分类的主打大格配置">查主打大格</button>
            <button type="button" class="btn sm secondary ai-quick" data-q="把冰川美式改成 28 元">示例：改价</button>
          </div>
        </div>`
      : state.aiMessages
          .map((m) => {
            const isUser = m.role === "user";
            const thumbsHtml = (m.media || []).length
              ? `<div class="row" style="margin-bottom:6px;gap:6px;">
                  ${m.media
                    .map(
                      (am) =>
                        `<div class="ai-attach-chip"><img src="${esc(am.thumb_url)}" alt="${esc(am.title)}" /><span>#${am.id} ${esc(am.title)}</span></div>`
                    )
                    .join("")}
                 </div>`
              : "";
            const actionsHtml = (m.actions || []).length
              ? `<div class="ai-actions-box">
                  ${m.actions
                    .map(
                      (a) =>
                        `<span class="ai-action-pill ${a.ok ? "ok" : "err"}">${a.ok ? "✓" : "✗"} ${esc(a.summary || a.tool)}</span>`
                    )
                    .join("")}
                 </div>`
              : "";
            return `
              <div class="ai-msg ${isUser ? "ai-msg-user" : "ai-msg-assistant"}">
                <div class="ai-bubble">
                  ${thumbsHtml}
                  ${actionsHtml}
                  <div class="ai-text">${formatAiText(m.content)}</div>
                </div>
              </div>`;
          })
          .join("") +
        (state.aiBusy
          ? `<div class="ai-msg ai-msg-assistant"><div class="ai-bubble muted">DeepSeek 正在思考并操作后台...</div></div>`
          : "");

  const pendingAttachHtml = state.aiAttached.length
    ? `<div class="ai-pending-bar">
        ${state.aiAttached
          .map(
            (am, idx) => `
          <div class="ai-attach-chip">
            <img src="${esc(am.thumb_url)}" alt="${esc(am.title)}" />
            <span>#${am.id} ${esc(am.title)}</span>
            <button type="button" class="ai-attach-rm" data-rm-attach="${idx}" title="移除">×</button>
          </div>`
          )
          .join("")}
       </div>`
    : "";

  el.innerHTML = `
    <div class="card ai-shell">
      <div class="row-between ai-head">
        <div class="row">${statusHtml}</div>
        <button id="btn-ai-clear" type="button" class="btn sm ghost">清空对话</button>
      </div>
      <div id="ai-log" class="ai-log">${msgsHtml}</div>
      ${pendingAttachHtml}
      <form id="ai-form" class="ai-composer">
        <label class="btn secondary ai-upload-btn" title="上传照片到媒体库并附带给 AI">
          📎 传照片
          <input id="ai-file-input" type="file" accept="image/*" multiple class="hidden" />
        </label>
        <textarea id="ai-input" rows="2" placeholder="像平时说话一样告诉我，例如：「把拿铁改成34元」「把这张照片设为顶部中间滚屏的图」…（Enter 发送，Shift+Enter 换行）" ${state.aiBusy ? "disabled" : ""}></textarea>
        <button id="ai-send-btn" type="submit" class="btn primary" ${state.aiBusy ? "disabled" : ""}>${state.aiBusy ? "处理中..." : "发送"}</button>
      </form>
    </div>
  `;

  const logEl = el.querySelector("#ai-log");
  logEl.scrollTop = logEl.scrollHeight;

  el.querySelector("#btn-ai-clear").onclick = () => {
    state.aiMessages = [];
    state.aiAttached = [];
    renderAiTab();
  };

  el.querySelectorAll(".ai-quick").forEach((b) => {
    b.onclick = () => sendAiMessage(b.dataset.q);
  });

  el.querySelectorAll("[data-rm-attach]").forEach((b) => {
    b.onclick = () => {
      state.aiAttached.splice(Number(b.dataset.rmAttach), 1);
      renderAiTab();
    };
  });

  const uploadFiles = async (files) => {
    for (const file of files) {
      if (!file.type.startsWith("image/")) continue;
      try {
        toast(`正在上传 ${file.name}...`);
        const m = await api.uploadMedia(file, file.name.replace(/\.[^.]+$/, ""), "general");
        state.aiAttached.push({ id: m.id, title: m.title, thumb_url: m.thumb_url, width: m.width, height: m.height });
        toast(`已入库照片 #${m.id}（${m.width}×${m.height}，绑定时将自动按目标位置比例裁剪）`);
      } catch (err) {
        toast(`上传失败: ${err.message}`, true);
      }
    }
    renderAiTab();
  };

  el.querySelector("#ai-file-input").onchange = async (e) => {
    const files = Array.from(e.target.files || []);
    if (files.length) await uploadFiles(files);
  };

  const inputEl = el.querySelector("#ai-input");
  inputEl.addEventListener("paste", async (e) => {
    const items = Array.from(e.clipboardData?.items || []);
    const imgs = items.filter((it) => it.type.startsWith("image/")).map((it) => it.getAsFile()).filter(Boolean);
    if (imgs.length) {
      e.preventDefault();
      await uploadFiles(imgs);
    }
  });
  inputEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      el.querySelector("#ai-form").requestSubmit();
    }
  });

  el.querySelector("#ai-form").onsubmit = async (e) => {
    e.preventDefault();
    const text = inputEl.value.trim();
    if (!text && state.aiAttached.length === 0) return;
    await sendAiMessage(text || "我刚上传了照片，请帮我查看媒体库并等待我的下一步指示。");
  };
}

async function sendAiMessage(text) {
  if (state.aiBusy) return;
  const attached = [...state.aiAttached];
  state.aiAttached = [];
  state.aiMessages.push({ role: "user", content: text, media: attached });
  state.aiBusy = true;
  renderAiTab();

  try {
    const apiMsgs = state.aiMessages.map((m) => ({ role: m.role, content: m.content }));
    const res = await api.aiChat(apiMsgs, attached);
    state.aiMessages.push({
      role: "assistant",
      content: res.reply,
      actions: res.actions || [],
    });
    if ((res.actions || []).length > 0) {
      toast(`AI 已执行 ${res.actions.length} 项后台操作并同步大屏`);
    }
  } catch (err) {
    state.aiMessages.push({
      role: "assistant",
      content: `执行出错：${err.message}`,
      actions: [],
    });
    toast(err.message, true);
  } finally {
    state.aiBusy = false;
    renderAiTab();
  }
}

// ============================================================
// TAB 1: PRODUCTS, VARIANTS & COMBOS
// ============================================================
async function renderProductsTab() {
  state.categories = await api.listCategories();
  state.media = await api.listMedia();
  state.products = await api.listProducts(state.productFilters);

  const el = document.getElementById("tab-products");
  el.innerHTML = `
    <div class="card">
      <div class="row-between">
        <div class="row">
          <input id="pf-q" placeholder="搜索菜品/套餐名称..." value="${esc(state.productFilters.q)}" />
          <select id="pf-cat">
            <option value="">全部分类</option>
            ${state.categories.map((c) => `<option value="${c.id}" ${String(state.productFilters.category_id) === String(c.id) ? "selected" : ""}>${esc(c.name)}${c.category_type === "combo" ? " [套餐]" : ""}</option>`).join("")}
          </select>
          <select id="pf-status">
            <option value="">全部状态</option>
            <option value="available" ${state.productFilters.status === "available" ? "selected" : ""}>在售</option>
            <option value="sold_out" ${state.productFilters.status === "sold_out" ? "selected" : ""}>售罄</option>
            <option value="discontinued" ${state.productFilters.status === "discontinued" ? "selected" : ""}>停售</option>
          </select>
          <select id="pf-type">
            <option value="">单品 + 套餐</option>
            <option value="single" ${state.productFilters.item_type === "single" ? "selected" : ""}>仅单品</option>
            <option value="combo" ${state.productFilters.item_type === "combo" ? "selected" : ""}>仅套餐</option>
          </select>
        </div>
        <button id="btn-new-product" class="btn primary">+ 新增菜品 / 套餐</button>
      </div>
    </div>

    <div class="table-wrap" style="margin-top:14px;">
      <table>
        <thead>
          <tr>
            <th>照片 / 名称</th>
            <th>分类</th>
            <th>基础价</th>
            <th>子规格 / 套餐子类（同品不同价）</th>
            <th>状态（停售隐藏 / 售罄显示）</th>
            <th style="text-align:right;">操作</th>
          </tr>
        </thead>
        <tbody>
          ${state.products.length === 0 ? `<tr><td colspan="6" class="muted" style="text-align:center;padding:28px;">暂无匹配菜品</td></tr>` : state.products.map((p) => `
            <tr>
              <td>
                <div class="row" style="flex-wrap:nowrap;">
                  ${p.media ? `<img class="thumb" src="${esc(p.media.thumb_url)}" alt="${esc(p.name)}" />` : `<div class="thumb-empty">无图</div>`}
                  <div>
                    <div style="font-weight:600;">
                      ${esc(p.name)}
                      ${p.item_type === "combo" ? `<span class="type-chip">套餐</span>` : ""}
                      ${p.badge ? `<span class="type-chip">${esc(p.badge)}</span>` : ""}
                    </div>
                    ${p.description ? `<div class="small muted">${esc(p.description)}</div>` : ""}
                  </div>
                </div>
              </td>
              <td>${esc(p.category_name)}</td>
              <td class="mono">¥${p.price}</td>
              <td>
                ${p.variants.length === 0 ? `<span class="small muted">无子类</span>` : `
                  <div class="row" style="gap:4px;">
                    ${p.variants.map((v) => `<span class="type-chip mono">${esc(v.name)} ¥${v.price} · ${STATUS_LABEL[v.status]}</span>`).join("")}
                  </div>
                `}
              </td>
              <td>
                <select class="status-sel st-${p.status}" data-pid="${p.id}">
                  <option value="available" ${p.status === "available" ? "selected" : ""}>● 在售</option>
                  <option value="sold_out" ${p.status === "sold_out" ? "selected" : ""}>● 售罄</option>
                  <option value="discontinued" ${p.status === "discontinued" ? "selected" : ""}>● 停售</option>
                </select>
              </td>
              <td style="text-align:right;white-space:nowrap;">
                <button class="btn sm" data-variants-pid="${p.id}">子类/规格</button>
                <button class="btn sm" data-edit-pid="${p.id}">编辑</button>
                <button class="btn sm danger" data-del-pid="${p.id}">删除</button>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>
  `;

  el.querySelector("#pf-q").addEventListener("change", (e) => { state.productFilters.q = e.target.value; renderProductsTab(); });
  el.querySelector("#pf-cat").addEventListener("change", (e) => { state.productFilters.category_id = e.target.value; renderProductsTab(); });
  el.querySelector("#pf-status").addEventListener("change", (e) => { state.productFilters.status = e.target.value; renderProductsTab(); });
  el.querySelector("#pf-type").addEventListener("change", (e) => { state.productFilters.item_type = e.target.value; renderProductsTab(); });

  el.querySelector("#btn-new-product").addEventListener("click", () => openProductModal(null));
  el.querySelectorAll(".status-sel").forEach((sel) => {
    sel.addEventListener("change", async () => {
      await api.setProductStatus(Number(sel.dataset.pid), sel.value);
      toast(`状态已切换为「${STATUS_LABEL[sel.value]}」`);
      renderProductsTab();
    });
  });
  el.querySelectorAll("[data-edit-pid]").forEach((b) => {
    b.addEventListener("click", () => openProductModal(state.products.find((x) => x.id === Number(b.dataset.editPid))));
  });
  el.querySelectorAll("[data-variants-pid]").forEach((b) => {
    b.addEventListener("click", () => openVariantsModal(state.products.find((x) => x.id === Number(b.dataset.variantsPid))));
  });
  el.querySelectorAll("[data-del-pid]").forEach((b) => {
    b.addEventListener("click", async () => {
      const p = state.products.find((x) => x.id === Number(b.dataset.delPid));
      if (!confirm(`确定删除「${p.name}」吗？`)) return;
      try {
        await api.deleteProduct(p.id);
        toast(`已删除「${p.name}」`);
        renderProductsTab();
      } catch (err) {
        toast(err.message, true);
      }
    });
  });
}

function openProductModal(prod) {
  const isEdit = Boolean(prod);
  showModal(`
    <h2 style="margin-top:0;">${isEdit ? `编辑：${esc(prod.name)}` : "新增菜品 / 套餐"}</h2>
    <form id="prod-modal-form" class="stack">
      <div class="grid-2">
        <label class="field">
          <span>名称 *</span>
          <input name="name" required value="${esc(prod?.name || "")}" />
        </label>
        <label class="field">
          <span>所属分类 *</span>
          <select name="category_id" required>
            ${state.categories.map((c) => `<option value="${c.id}" ${prod?.category_id === c.id ? "selected" : ""}>${esc(c.name)}${c.category_type === "combo" ? " [套餐分类]" : ""}</option>`).join("")}
          </select>
        </label>
        <label class="field">
          <span>类型</span>
          <select name="item_type">
            <option value="single" ${prod?.item_type === "single" ? "selected" : ""}>单品</option>
            <option value="combo" ${prod?.item_type === "combo" ? "selected" : ""}>套餐</option>
          </select>
        </label>
        <label class="field">
          <span>基础价（元）*</span>
          <input name="price" type="number" step="0.01" min="0" required value="${esc(prod?.price ?? 0)}" />
        </label>
        <label class="field">
          <span>角标（选填，如 推荐 / 热销）</span>
          <input name="badge" value="${esc(prod?.badge || "")}" />
        </label>
        <label class="field">
          <span>状态</span>
          <select name="status">
            <option value="available" ${prod?.status === "available" ? "selected" : ""}>在售</option>
            <option value="sold_out" ${prod?.status === "sold_out" ? "selected" : ""}>售罄（大屏显示，每日自动恢复）</option>
            <option value="discontinued" ${prod?.status === "discontinued" ? "selected" : ""}>停售（大屏隐藏，不自动恢复）</option>
          </select>
        </label>
        <label class="field">
          <span>绑定照片</span>
          <select name="media_id">${mediaOptionsHtml(prod?.media_id)}</select>
        </label>
        <label class="field">
          <span>排序号（越小越靠前）</span>
          <input name="sort_order" type="number" value="${esc(prod?.sort_order ?? 0)}" />
        </label>
      </div>
      <label class="field">
        <span>简短备注（选填）</span>
        <input name="description" value="${esc(prod?.description || "")}" />
      </label>
      <label class="row small" style="cursor:pointer;">
        <input name="auto_reset_daily" type="checkbox" ${prod ? (prod.auto_reset_daily ? "checked" : "") : "checked"} />
        售罄后参与每日自动刷新恢复为「在售」
      </label>
      <div class="row" style="justify-content:flex-end;margin-top:8px;">
        <button type="button" class="btn" id="m-cancel">取消</button>
        <button type="submit" class="btn primary">保存</button>
      </div>
    </form>
  `);
  document.getElementById("m-cancel").onclick = closeModal;
  document.getElementById("prod-modal-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = {
      name: fd.get("name"),
      category_id: Number(fd.get("category_id")),
      item_type: fd.get("item_type"),
      price: Number(fd.get("price")),
      badge: fd.get("badge"),
      description: fd.get("description"),
      status: fd.get("status"),
      media_id: fd.get("media_id") ? Number(fd.get("media_id")) : null,
      sort_order: Number(fd.get("sort_order") || 0),
      auto_reset_daily: fd.get("auto_reset_daily") === "on",
    };
    try {
      if (isEdit) {
        await api.updateProduct(prod.id, payload);
        toast("菜品已更新");
      } else {
        await api.createProduct(payload);
        toast("菜品已新增");
      }
      closeModal();
      renderProductsTab();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

function openVariantsModal(prod) {
  showModal(`
    <h2 style="margin-top:0;">${esc(prod.name)} · 子规格 / 套餐子类</h2>
    <p class="small muted">示例：咖啡可加「小杯 ¥24」「大杯 ¥28」；套餐可加「美式+可颂 ¥38」「拿铁+可颂 ¥42」。</p>
    <div id="var-list" class="stack" style="margin:12px 0;">
      ${prod.variants.length === 0 ? `<div class="muted small">暂未添加子规格/子类</div>` : prod.variants.map((v) => `
        <div class="variant-row">
          <div>
            <strong>${esc(v.name)}</strong>
            <span class="mono" style="margin-left:8px;">¥${v.price}</span>
            <span class="status-chip status-${v.status}" style="margin-left:8px;">${STATUS_LABEL[v.status]}</span>
          </div>
          <div class="row" style="gap:6px;">
            <select data-vstatus="${v.id}" style="padding:3px 6px;font-size:12px;">
              <option value="available" ${v.status === "available" ? "selected" : ""}>在售</option>
              <option value="sold_out" ${v.status === "sold_out" ? "selected" : ""}>售罄</option>
              <option value="discontinued" ${v.status === "discontinued" ? "selected" : ""}>停售</option>
            </select>
            <button class="btn sm danger" data-vdel="${v.id}">删除</button>
          </div>
        </div>
      `).join("")}
    </div>
    <form id="add-var-form" class="sub-box stack">
      <div style="font-weight:600;font-size:13px;">新增子规格 / 子类</div>
      <div class="grid-3">
        <label class="field">
          <span>名称 *</span>
          <input name="name" required placeholder="如：大杯 / 拿铁+可颂" />
        </label>
        <label class="field">
          <span>价格（元）*</span>
          <input name="price" type="number" step="0.01" min="0" required placeholder="28" />
        </label>
        <label class="field">
          <span>初始状态</span>
          <select name="status">
            <option value="available">在售</option>
            <option value="sold_out">售罄</option>
            <option value="discontinued">停售</option>
          </select>
        </label>
      </div>
      <div class="row" style="justify-content:flex-end;">
        <button type="button" class="btn" id="vm-close">关闭</button>
        <button type="submit" class="btn primary">+ 添加子类</button>
      </div>
    </form>
  `);
  document.getElementById("vm-close").onclick = closeModal;
  document.querySelectorAll("[data-vstatus]").forEach((sel) => {
    sel.onchange = async () => {
      await api.setVariantStatus(prod.id, Number(sel.dataset.vstatus), sel.value);
      toast("子规格状态已更新");
      const updated = (await api.listProducts()).find((x) => x.id === prod.id);
      openVariantsModal(updated);
      renderProductsTab();
    };
  });
  document.querySelectorAll("[data-vdel]").forEach((btn) => {
    btn.onclick = async () => {
      await api.deleteVariant(prod.id, Number(btn.dataset.vdel));
      toast("子规格已删除");
      const updated = (await api.listProducts()).find((x) => x.id === prod.id);
      openVariantsModal(updated);
      renderProductsTab();
    };
  });
  document.getElementById("add-var-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    await api.createVariant(prod.id, {
      name: fd.get("name"),
      price: Number(fd.get("price")),
      status: fd.get("status"),
    });
    toast("子规格已添加");
    const updated = (await api.listProducts()).find((x) => x.id === prod.id);
    openVariantsModal(updated);
    renderProductsTab();
  };
}

// ============================================================
// TAB 2: CATEGORIES (WITH EMOJI & FEATURED BIG CARDS)
// ============================================================
async function renderCategoriesTab() {
  const [cats, prods] = await Promise.all([api.listCategories(), api.listProducts()]);
  state.categories = cats;
  state.products = prods;
  const el = document.getElementById("tab-categories");
  el.innerHTML = `
    <form id="cat-add-form" class="card row">
      <input name="name" required placeholder="新分类名（如：秋季特调 / 早餐套餐）" style="min-width:210px;" />
      <input name="emoji" placeholder="Emoji（如 ☕）" style="width:110px;" />
      <select name="category_type">
        <option value="normal">普通分类</option>
        <option value="combo">套餐分类</option>
      </select>
      <input name="sort_order" type="number" value="0" placeholder="排序" style="width:80px;" />
      <button type="submit" class="btn primary">+ 新增分类</button>
    </form>
    <div class="table-wrap" style="margin-top:14px;">
      <table>
        <thead>
          <tr><th>ID</th><th>分类名称</th><th>Emoji（标题后）</th><th>类型</th><th>排序</th><th>菜品数</th><th>主打大格（静态）</th><th>显示</th><th style="text-align:right;">操作</th></tr>
        </thead>
        <tbody>
          ${state.categories.map((c) => {
            const fc = Number(c.featured_count || 0);
            const fids = c.featured_product_ids || [];
            const featNames = fids
              .map((fid) => state.products.find((p) => p.id === Number(fid))?.name)
              .filter(Boolean);
            return `
            <tr>
              <td class="mono">${c.id}</td>
              <td><input data-cname="${c.id}" value="${esc(c.name)}" style="width:140px;" /></td>
              <td><input data-cemoji="${c.id}" value="${esc(c.emoji || "")}" placeholder="☕" style="width:68px;text-align:center;" /></td>
              <td>
                <select data-ctype="${c.id}">
                  <option value="normal" ${c.category_type === "normal" ? "selected" : ""}>普通分类</option>
                  <option value="combo" ${c.category_type === "combo" ? "selected" : ""}>套餐分类</option>
                </select>
              </td>
              <td><input data-csort="${c.id}" type="number" value="${c.sort_order}" style="width:66px;" /></td>
              <td class="mono">${c.product_count}</td>
              <td>
                <button class="btn sm ${fc > 0 ? "primary" : ""}" data-cfeat="${c.id}">
                  ${fc > 0 ? `${fc} 格${featNames.length ? " · " + esc(featNames.join(" / ")) : ""}` : "设置大格 (0)"}
                </button>
              </td>
              <td><input data-cact="${c.id}" type="checkbox" ${c.is_active ? "checked" : ""} /></td>
              <td style="text-align:right;white-space:nowrap;">
                <button class="btn sm primary" data-csave="${c.id}">保存</button>
                <button class="btn sm danger" data-cdel="${c.id}">删除</button>
              </td>
            </tr>`;
          }).join("")}
        </tbody>
      </table>
    </div>
  `;

  el.querySelector("#cat-add-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    await api.createCategory({
      name: fd.get("name"),
      emoji: fd.get("emoji") || "",
      category_type: fd.get("category_type"),
      sort_order: Number(fd.get("sort_order") || 0),
    });
    toast("分类已新增");
    renderCategoriesTab();
  };
  el.querySelectorAll("[data-csave]").forEach((btn) => {
    btn.onclick = async () => {
      const id = Number(btn.dataset.csave);
      await api.updateCategory(id, {
        name: el.querySelector(`[data-cname="${id}"]`).value,
        emoji: el.querySelector(`[data-cemoji="${id}"]`).value,
        category_type: el.querySelector(`[data-ctype="${id}"]`).value,
        sort_order: Number(el.querySelector(`[data-csort="${id}"]`).value || 0),
        is_active: el.querySelector(`[data-cact="${id}"]`).checked,
      });
      toast("分类已更新");
      renderCategoriesTab();
    };
  });
  el.querySelectorAll("[data-cfeat]").forEach((btn) => {
    btn.onclick = () => {
      const id = Number(btn.dataset.cfeat);
      const cat = state.categories.find((x) => x.id === id);
      if (cat) openCategoryFeaturedModal(cat);
    };
  });
  el.querySelectorAll("[data-cdel]").forEach((btn) => {
    btn.onclick = async () => {
      const id = Number(btn.dataset.cdel);
      if (!confirm("确定删除该分类吗？（需分类下无菜品）")) return;
      try {
        await api.deleteCategory(id);
        toast("分类已删除");
        renderCategoriesTab();
      } catch (err) {
        toast(err.message, true);
      }
    };
  });
}

function openCategoryFeaturedModal(cat) {
  const catProds = state.products.filter((p) => p.category_id === cat.id && p.status !== "discontinued");
  let count = Number(cat.featured_count || 0);
  let selectedIds = [...(cat.featured_product_ids || [])];

  function renderSlotsHtml(n) {
    if (n <= 0) {
      return `<div class="muted small" style="padding:10px 0;">当前为 0 格，该分类全部按普通列表展示。</div>`;
    }
    if (catProds.length === 0) {
      return `<div class="muted small" style="padding:10px 0;">该分类下暂无在售/售罄菜品，请先添加菜品。</div>`;
    }
    return Array.from({ length: n }, (_, idx) => {
      const curId = selectedIds[idx] ?? "";
      return `
        <label class="field">
          <span>第 ${idx + 1} 个主打大格菜品</span>
          <select class="cf-slot-sel" data-slot-idx="${idx}">
            <option value="">— 自动选择该分类推荐/首项 —</option>
            ${catProds.map((p) => `<option value="${p.id}" ${Number(curId) === p.id ? "selected" : ""}>${esc(p.name)}（¥${p.price}${p.variants?.length ? " / 多规格" : ""}${p.badge ? " · " + esc(p.badge) : ""}${p.media ? " · 有图" : ""}）</option>`).join("")}
          </select>
        </label>`;
    }).join("");
  }

  showModal(`
    <h2 style="margin-top:0;">${esc(cat.name)} ${esc(cat.emoji || "")} · 主打大格设置</h2>
    <p class="small muted">大格子样式仿照顶部滚屏（静态展示、不滚动），展示在该分类标题下方，选中的菜品不会在下方列表中重复出现。</p>
    <form id="cf-modal-form" class="stack">
      <label class="field">
        <span>主打大格数量（0 = 不显示大格，最多 6 格）</span>
        <select id="cf-count" name="featured_count">
          ${[0, 1, 2, 3, 4, 5, 6].map((n) => `<option value="${n}" ${count === n ? "selected" : ""}>${n === 0 ? "0 格（关闭）" : `${n} 个大格`}</option>`).join("")}
        </select>
      </label>
      <div id="cf-slots-box" class="sub-box stack">${renderSlotsHtml(count)}</div>
      <div class="row" style="justify-content:flex-end;margin-top:8px;">
        <button type="button" class="btn" id="cf-cancel">取消</button>
        <button type="submit" class="btn primary">保存并同步大屏</button>
      </div>
    </form>
  `);

  document.getElementById("cf-cancel").onclick = closeModal;
  const countSel = document.getElementById("cf-count");
  const slotsBox = document.getElementById("cf-slots-box");

  countSel.onchange = () => {
    // Capture current selections before re-rendering
    slotsBox.querySelectorAll(".cf-slot-sel").forEach((sel) => {
      const idx = Number(sel.dataset.slotIdx);
      selectedIds[idx] = sel.value ? Number(sel.value) : null;
    });
    count = Number(countSel.value);
    slotsBox.innerHTML = renderSlotsHtml(count);
  };

  document.getElementById("cf-modal-form").onsubmit = async (e) => {
    e.preventDefault();
    const n = Number(countSel.value);
    const chosen = [];
    slotsBox.querySelectorAll(".cf-slot-sel").forEach((sel) => {
      if (sel.value) {
        const pid = Number(sel.value);
        if (!chosen.includes(pid)) chosen.push(pid);
      }
    });
    try {
      await api.updateCategory(cat.id, {
        featured_count: n,
        featured_product_ids: n > 0 ? chosen.slice(0, n) : [],
      });
      toast(`「${cat.name}」主打大格已更新`);
      closeModal();
      renderCategoriesTab();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

// ============================================================
// TAB 3: SLIDES (PHOTO & 3 TEXTS STRICTLY SEPARATED)
// ============================================================
async function renderSlidesTab() {
  state.media = await api.listMedia();
  state.slides = await api.listSlides();
  const el = document.getElementById("tab-slides");
  el.innerHTML = `
    <div class="card row-between">
      <div class="small muted">每个滚动页的「照片」与「三种文字（角标 / 主标题 / 副标题）」分别独立保存，互不覆盖。</div>
      <button id="btn-add-slide" class="btn primary">+ 新增滚动页</button>
    </div>
    <div class="stack" style="margin-top:14px;">
      ${state.slides.map((s) => `
        <div class="card">
          <div class="row-between" style="margin-bottom:12px;">
            <div class="row">
              <strong>#${s.id}</strong>
              <select data-sslotsel="${s.id}">
                <option value="left" ${s.slot === "left" ? "selected" : ""}>左侧（第1屏）</option>
                <option value="center" ${s.slot === "center" ? "selected" : ""}>中间（第2屏）</option>
                <option value="right" ${s.slot === "right" ? "selected" : ""}>右侧（第3屏）</option>
                <option value="any" ${s.slot === "any" ? "selected" : ""}>混播</option>
              </select>
              <label class="row small">启用 <input type="checkbox" data-sactive="${s.id}" ${s.is_active ? "checked" : ""} /></label>
              <button class="btn sm" data-smetasave="${s.id}">保存位置/启用</button>
            </div>
            <button class="btn sm danger" data-sdel="${s.id}">删除滚动页</button>
          </div>
          <div class="slide-card-grid">
            <!-- INDEPENDENT PHOTO BOX -->
            <div class="sub-box stack">
              <div style="font-weight:600;font-size:13px;">照片（独立管理）</div>
              ${s.media ? `<img class="slide-preview-img" src="${esc(s.media.webp_url)}" alt="${esc(s.title_text)}" />` : `<div class="slide-preview-img" style="display:flex;align-items:center;justify-content:center;color:var(--muted);">暂未绑定照片</div>`}
              <select data-smedia="${s.id}">${mediaOptionsHtml(s.media_id)}</select>
              <div class="row">
                <button class="btn sm primary" data-smediasave="${s.id}">保存照片绑定</button>
                <label class="btn sm" style="cursor:pointer;">
                  上传新图并绑定
                  <input type="file" accept="image/*" class="hidden" data-smediaupload="${s.id}" />
                </label>
              </div>
            </div>

            <!-- INDEPENDENT 3-TEXTS BOX -->
            <div class="sub-box stack">
              <div style="font-weight:600;font-size:13px;">三种文字（独立管理）</div>
              <label class="field">
                <span>1. 角标文字 (tag_text)</span>
                <input data-stag="${s.id}" value="${esc(s.tag_text)}" placeholder="如：门店活动 / 推荐单品" />
              </label>
              <label class="field">
                <span>2. 主标题文字 (title_text)</span>
                <input data-stitle="${s.id}" value="${esc(s.title_text)}" placeholder="如：工作日早餐组合 · 立减 ¥8" />
              </label>
              <label class="field">
                <span>3. 副标题文字 (subtitle_text)</span>
                <input data-ssub="${s.id}" value="${esc(s.subtitle_text)}" placeholder="如：08:00–10:30 任意意式搭配现烤可颂" />
              </label>
              <div class="row" style="justify-content:flex-end;">
                <button class="btn sm primary" data-stextsave="${s.id}">仅保存三种文字</button>
              </div>
            </div>
          </div>
        </div>
      `).join("")}
    </div>
  `;

  el.querySelector("#btn-add-slide").onclick = async () => {
    await api.createSlide({ slot: "left", tag_text: "新活动", title_text: "新滚动页标题", subtitle_text: "副标题说明" });
    toast("已新增滚动页");
    renderSlidesTab();
  };
  el.querySelectorAll("[data-smetasave]").forEach((btn) => {
    btn.onclick = async () => {
      const id = Number(btn.dataset.smetasave);
      await api.updateSlide(id, {
        slot: el.querySelector(`[data-sslotsel="${id}"]`).value,
        is_active: el.querySelector(`[data-sactive="${id}"]`).checked,
      });
      toast("滚动页位置/状态已保存");
      renderSlidesTab();
    };
  });
  el.querySelectorAll("[data-smediasave]").forEach((btn) => {
    btn.onclick = async () => {
      const id = Number(btn.dataset.smediasave);
      const val = el.querySelector(`[data-smedia="${id}"]`).value;
      await api.setSlideMedia(id, val ? Number(val) : null);
      toast("照片绑定已更新（三种文字未受影响）");
      renderSlidesTab();
    };
  });
  el.querySelectorAll("[data-smediaupload]").forEach((inp) => {
    inp.onchange = async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      await api.uploadSlideMedia(Number(inp.dataset.smediaupload), file);
      toast("已上传并绑定新照片");
      renderSlidesTab();
    };
  });
  el.querySelectorAll("[data-stextsave]").forEach((btn) => {
    btn.onclick = async () => {
      const id = Number(btn.dataset.stextsave);
      await api.setSlideTexts(id, {
        tag_text: el.querySelector(`[data-stag="${id}"]`).value,
        title_text: el.querySelector(`[data-stitle="${id}"]`).value,
        subtitle_text: el.querySelector(`[data-ssub="${id}"]`).value,
      });
      toast("三种文字已独立保存（照片未受影响）");
      renderSlidesTab();
    };
  });
  el.querySelectorAll("[data-sdel]").forEach((btn) => {
    btn.onclick = async () => {
      if (!confirm("确定删除这个滚动页吗？")) return;
      await api.deleteSlide(Number(btn.dataset.sdel));
      toast("滚动页已删除");
      renderSlidesTab();
    };
  });
}

// ============================================================
// TAB 4: MEDIA LIBRARY CRUD
// ============================================================
async function renderMediaTab() {
  state.media = await api.listMedia();
  const el = document.getElementById("tab-media");
  el.innerHTML = `
    <form id="media-upload-form" class="card row">
      <input name="title" placeholder="照片名称（选填）" />
      <select name="usage_type">
        <option value="item">菜品图</option>
        <option value="slide">滚动海报</option>
        <option value="general">通用</option>
      </select>
      <input name="file" type="file" accept="image/*" required />
      <button type="submit" class="btn primary">上传照片（自动生成 WebP 与缩略图）</button>
    </form>
    <div class="media-grid" style="margin-top:14px;">
      ${state.media.length === 0 ? `<div class="card muted">暂无照片，请先上传一张。</div>` : state.media.map((m) => `
        <div class="card stack" style="gap:8px;">
          <img class="media-card-img" src="${esc(m.thumb_url)}" alt="${esc(m.title)}" />
          <div class="row-between small muted">
            <span class="mono">#${m.id} · ${m.width}×${m.height}</span>
            <span>引用 ${m.ref_count} 处</span>
          </div>
          <input data-mtitle="${m.id}" value="${esc(m.title)}" />
          <select data-musage="${m.id}">
            <option value="item" ${m.usage_type === "item" ? "selected" : ""}>菜品图</option>
            <option value="slide" ${m.usage_type === "slide" ? "selected" : ""}>滚动海报</option>
            <option value="general" ${m.usage_type === "general" ? "selected" : ""}>通用</option>
          </select>
          <div class="row" style="justify-content:space-between;">
            <button class="btn sm primary" data-msave="${m.id}">保存信息</button>
            <label class="btn sm" style="cursor:pointer;">
              换图
              <input type="file" accept="image/*" class="hidden" data-mreplace="${m.id}" />
            </label>
            <button class="btn sm danger" data-mdel="${m.id}">删除</button>
          </div>
        </div>
      `).join("")}
    </div>
  `;

  el.querySelector("#media-upload-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const file = fd.get("file");
    if (!file || !file.size) return;
    await api.uploadMedia(file, fd.get("title"), fd.get("usage_type"));
    toast("照片上传成功");
    renderMediaTab();
  };
  el.querySelectorAll("[data-msave]").forEach((btn) => {
    btn.onclick = async () => {
      const id = Number(btn.dataset.msave);
      await api.updateMedia(id, {
        title: el.querySelector(`[data-mtitle="${id}"]`).value,
        usage_type: el.querySelector(`[data-musage="${id}"]`).value,
      });
      toast("照片信息已更新");
      renderMediaTab();
    };
  });
  el.querySelectorAll("[data-mreplace]").forEach((inp) => {
    inp.onchange = async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      await api.replaceMediaFile(Number(inp.dataset.mreplace), file);
      toast("照片文件已原地替换");
      renderMediaTab();
    };
  });
  el.querySelectorAll("[data-mdel]").forEach((btn) => {
    btn.onclick = async () => {
      if (!confirm("删除后关联菜品/滚动页将清空照片引用，确定删除？")) return;
      await api.deleteMedia(Number(btn.dataset.mdel));
      toast("照片已删除");
      renderMediaTab();
    };
  });
}

// ============================================================
// TAB 5: SCREEN & WI-FI SETTINGS
// ============================================================
async function renderScreenTab() {
  state.screen = await api.getScreen("homy-main-24");
  const s = state.screen;
  const el = document.getElementById("tab-screen");
  el.innerHTML = `
    <form id="screen-form" class="card stack" style="max-width:640px;">
      <div class="grid-2">
        <label class="field">
          <span>门店 Wi-Fi 名称 (wifi_ssid)</span>
          <input name="wifi_ssid" value="${esc(s.wifi_ssid)}" />
        </label>
        <label class="field">
          <span>门店 Wi-Fi 密码 (wifi_password)</span>
          <input name="wifi_password" value="${esc(s.wifi_password)}" />
        </label>
        <label class="field">
          <span>左上角品牌名</span>
          <input name="brand_title" value="${esc(s.brand_title)}" />
        </label>
        <label class="field">
          <span>主题风格</span>
          <select name="theme">
            <option value="espresso-dark" ${s.theme === "espresso-dark" ? "selected" : ""}>深烘暗夜</option>
            <option value="oat-light" ${s.theme === "oat-light" ? "selected" : ""}>燕麦奶油</option>
          </select>
        </label>
        <label class="field">
          <span>菜单列数</span>
          <input name="menu_columns" type="number" min="1" max="8" value="${s.menu_columns}" />
        </label>
        <label class="field">
          <span>顶部滚动间隔（秒）</span>
          <input name="carousel_interval_sec" type="number" min="2" max="120" value="${s.carousel_interval_sec}" />
        </label>
        <label class="field">
          <span>每日售罄自动刷新时间（HH:MM）</span>
          <input name="daily_reset_time" value="${esc(s.daily_reset_time)}" placeholder="04:00" />
        </label>
        <label class="field">
          <span>上次自动刷新日期</span>
          <input disabled value="${esc(s.last_daily_reset_date || "尚未执行")}" />
        </label>
      </div>
      <label class="row small" style="cursor:pointer;">
        <input name="show_item_photos" type="checkbox" ${s.show_item_photos ? "checked" : ""} />
        大屏显示菜品缩略图
      </label>
      <div class="row" style="justify-content:flex-end;">
        <button type="submit" class="btn primary">保存屏幕与 Wi-Fi 设置</button>
      </div>
    </form>
  `;

  el.querySelector("#screen-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    await api.updateScreen("homy-main-24", {
      wifi_ssid: fd.get("wifi_ssid"),
      wifi_password: fd.get("wifi_password"),
      brand_title: fd.get("brand_title"),
      theme: fd.get("theme"),
      menu_columns: Number(fd.get("menu_columns")),
      carousel_interval_sec: Number(fd.get("carousel_interval_sec")),
      daily_reset_time: fd.get("daily_reset_time"),
      show_item_photos: fd.get("show_item_photos") === "on",
    });
    toast("屏幕与 Wi-Fi 设置已保存");
    renderScreenTab();
  };
}

// ============================================================
// TAB 6: CLI / AI INTEGRATION & AUDIT LOGS
// ============================================================
async function renderSystemTab() {
  const [status, keys, logs] = await Promise.all([
    api.systemStatus(),
    api.listApiKeys(),
    api.listAuditLogs(),
  ]);
  const el = document.getElementById("tab-system");
  el.innerHTML = `
    <div class="grid-3">
      <div class="card"><div class="muted small">菜品/套餐总数</div><div style="font-size:24px;font-weight:700;" class="mono">${status.counts.products}</div></div>
      <div class="card"><div class="muted small">当前售罄 / 停售</div><div style="font-size:24px;font-weight:700;" class="mono">${status.counts.products_sold_out} / ${status.counts.products_discontinued}</div></div>
      <div class="card"><div class="muted small">照片库 / 滚动页</div><div style="font-size:24px;font-weight:700;" class="mono">${status.counts.media_assets} / ${status.counts.slides}</div></div>
    </div>

    <div class="card stack" style="margin-top:14px;">
      <div style="font-weight:600;">CLI 直接操控 &amp; AI 工具接入示例</div>
      <pre class="code-box"># 查看状态
./bin/homy --json status
# 修改 Wi-Fi 密码
./bin/homy wifi set --ssid "Homy_Guest" --password "coffee2026"
# 将某菜品标记售罄（大屏显示，明日自动恢复）或停售（大屏隐藏）
./bin/homy product status 3 sold_out
# 独立修改滚动页文字（不动照片）
./bin/homy slide set-texts 1 --title "周末双倍积分"
# AI Function Calling 工具描述接口
curl http://127.0.0.1:8000/api/v1/ai/tools</pre>
    </div>

    <div class="card stack" style="margin-top:14px;">
      <div class="row-between">
        <div style="font-weight:600;">API Key 管理（供 CLI / AI Agent 使用）</div>
        <form id="key-add-form" class="row">
          <input name="name" required placeholder="名称（如：AI助手）" />
          <select name="role">
            <option value="ai_agent">ai_agent</option>
            <option value="cli">cli</option>
            <option value="owner">owner</option>
          </select>
          <button type="submit" class="btn primary sm">+ 生成 Key</button>
        </form>
      </div>
      <div id="new-key-banner" class="hidden sub-box mono small"></div>
      <table>
        <thead><tr><th>名称</th><th>前缀</th><th>角色</th><th>状态</th><th>最近使用</th><th>操作</th></tr></thead>
        <tbody>
          ${keys.map((k) => `
            <tr>
              <td>${esc(k.name)}</td>
              <td class="mono">${esc(k.key_prefix)}...</td>
              <td><span class="type-chip">${esc(k.role)}</span></td>
              <td>${k.is_active ? "启用" : "已吊销"}</td>
              <td class="small muted">${esc(k.last_used_at || "-")}</td>
              <td>${k.is_active ? `<button class="btn sm danger" data-krevoke="${k.id}">吊销</button>` : ""}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>

    <div class="card stack" style="margin-top:14px;">
      <div style="font-weight:600;">最近操作审计日志（网页 / CLI / AI 共用）</div>
      <table>
        <thead><tr><th>时间</th><th>操作者</th><th>动作</th><th>资源</th><th>详情</th></tr></thead>
        <tbody>
          ${logs.map((l) => `
            <tr>
              <td class="small mono">${esc(l.created_at)}</td>
              <td class="small">${esc(l.actor)}</td>
              <td><span class="type-chip">${esc(l.action)}</span></td>
              <td class="mono small">${esc(l.resource_type)}#${esc(l.resource_id)}</td>
              <td class="small mono muted">${esc(JSON.stringify(l.detail))}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>
  `;

  el.querySelector("#key-add-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const created = await api.createApiKey(fd.get("name"), fd.get("role"));
    const banner = el.querySelector("#new-key-banner");
    banner.textContent = `已生成新 API Key（请立即复制保存，仅显示一次）：${created.api_key}`;
    banner.classList.remove("hidden");
    toast("已生成 API Key");
  };
  el.querySelectorAll("[data-krevoke]").forEach((btn) => {
    btn.onclick = async () => {
      await api.revokeApiKey(Number(btn.dataset.krevoke));
      toast("API Key 已吊销");
      renderSystemTab();
    };
  });
}

// ============================================================
// LIVE SSE SYNC FOR MULTI-DEVICE ADMIN
// ============================================================
let adminSse = null;
let adminSseDebounce = null;

function connectAdminSSE() {
  if (adminSse) return;
  try {
    const es = new EventSource("/api/v1/events");
    adminSse = es;
    const onRemoteChange = () => {
      clearTimeout(adminSseDebounce);
      adminSseDebounce = setTimeout(async () => {
        if (!hasAuth()) return;
        try {
          await refreshCore();
        } catch {
          // ignore
        }
        const modalOpen = !document.getElementById("modal-root").classList.contains("hidden");
        if (!modalOpen && state.tab !== "ai") {
          switchTab(state.tab);
        }
      }, 450);
    };
    es.addEventListener("menu.updated", onRemoteChange);
    es.addEventListener("slides.updated", onRemoteChange);
    es.addEventListener("screen.updated", onRemoteChange);
    es.addEventListener("media.updated", onRemoteChange);
    es.addEventListener("daily.reset", onRemoteChange);
    es.onerror = () => {
      es.close();
      adminSse = null;
      setTimeout(() => {
        if (hasAuth()) connectAdminSSE();
      }, 4000);
    };
  } catch {
    // Ignore SSE unavailability
  }
}

// ============================================================
// BOOTSTRAP
// ============================================================
(async function init() {
  if (!hasAuth()) {
    showLogin();
    return;
  }
  try {
    await api.me();
    showApp();
    initMiniPreview();
    await refreshCore();
    await switchTab("ai");
    connectAdminSSE();
  } catch {
    clearAuth();
    showLogin();
  }
})();
