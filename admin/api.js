const TOKEN_KEY = "homy_admin_token";
const API_KEY_STORAGE = "homy_admin_api_key";

export function getAuthHeader() {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) return { Authorization: `Bearer ${token}` };
  const apiKey = localStorage.getItem(API_KEY_STORAGE);
  if (apiKey) return { "X-API-Key": apiKey };
  return {};
}

export function setSessionToken(token) {
  localStorage.removeItem(API_KEY_STORAGE);
  localStorage.setItem(TOKEN_KEY, token);
}

export function setApiKey(key) {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.setItem(API_KEY_STORAGE, key);
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(API_KEY_STORAGE);
}

export function hasAuth() {
  return Boolean(localStorage.getItem(TOKEN_KEY) || localStorage.getItem(API_KEY_STORAGE));
}

export async function request(path, options = {}) {
  const headers = { ...getAuthHeader(), ...(options.headers || {}) };
  let body = options.body;
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const res = await fetch(path, { ...options, headers, body });
  let json = null;
  try {
    json = await res.json();
  } catch {
    throw new Error(`服务返回异常（HTTP ${res.status}）`);
  }
  if (!res.ok || json.ok === false) {
    const msg = json?.error?.message || `请求失败（HTTP ${res.status}）`;
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return json.data;
}

export const api = {
  login: (password) => request("/api/v1/auth/login", { method: "POST", body: { password } }),
  me: () => request("/api/v1/auth/me"),

  listCategories: () => request("/api/v1/categories"),
  createCategory: (data) => request("/api/v1/categories", { method: "POST", body: data }),
  updateCategory: (id, data) => request(`/api/v1/categories/${id}`, { method: "PATCH", body: data }),
  deleteCategory: (id) => request(`/api/v1/categories/${id}`, { method: "DELETE" }),

  listProducts: (params = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null)).toString();
    return request(`/api/v1/products${qs ? `?${qs}` : ""}`);
  },
  createProduct: (data) => request("/api/v1/products", { method: "POST", body: data }),
  updateProduct: (id, data) => request(`/api/v1/products/${id}`, { method: "PATCH", body: data }),
  setProductStatus: (id, status) => request(`/api/v1/products/${id}/status`, { method: "PATCH", body: { status } }),
  deleteProduct: (id) => request(`/api/v1/products/${id}`, { method: "DELETE" }),

  createVariant: (productId, data) => request(`/api/v1/products/${productId}/variants`, { method: "POST", body: data }),
  updateVariant: (productId, variantId, data) =>
    request(`/api/v1/products/${productId}/variants/${variantId}`, { method: "PATCH", body: data }),
  setVariantStatus: (productId, variantId, status) =>
    request(`/api/v1/products/${productId}/variants/${variantId}/status`, { method: "PATCH", body: { status } }),
  deleteVariant: (productId, variantId) =>
    request(`/api/v1/products/${productId}/variants/${variantId}`, { method: "DELETE" }),

  listMedia: (params = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null)).toString();
    return request(`/api/v1/media${qs ? `?${qs}` : ""}`);
  },
  uploadMedia: (file, title, usageType = "general") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("title", title || "");
    fd.append("usage_type", usageType);
    return request("/api/v1/media", { method: "POST", body: fd });
  },
  updateMedia: (id, data) => request(`/api/v1/media/${id}`, { method: "PATCH", body: data }),
  replaceMediaFile: (id, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request(`/api/v1/media/${id}/file`, { method: "PUT", body: fd });
  },
  deleteMedia: (id) => request(`/api/v1/media/${id}`, { method: "DELETE" }),

  listSlides: () => request("/api/v1/slides"),
  createSlide: (data) => request("/api/v1/slides", { method: "POST", body: data }),
  updateSlide: (id, data) => request(`/api/v1/slides/${id}`, { method: "PATCH", body: data }),
  setSlideMedia: (id, media_id) => request(`/api/v1/slides/${id}/media`, { method: "PUT", body: { media_id } }),
  uploadSlideMedia: (id, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request(`/api/v1/slides/${id}/upload-media`, { method: "POST", body: fd });
  },
  setSlideTexts: (id, data) => request(`/api/v1/slides/${id}/texts`, { method: "PATCH", body: data }),
  deleteSlide: (id) => request(`/api/v1/slides/${id}`, { method: "DELETE" }),

  getScreen: (code = "homy-main-24") => request(`/api/v1/screens/${code}`),
  updateScreen: (code, data) => request(`/api/v1/screens/${code}`, { method: "PATCH", body: data }),

  systemStatus: () => request("/api/v1/system/status"),
  dailyReset: () => request("/api/v1/system/daily-reset", { method: "POST" }),
  listApiKeys: () => request("/api/v1/api-keys"),
  createApiKey: (name, role) => request("/api/v1/api-keys", { method: "POST", body: { name, role } }),
  revokeApiKey: (id) => request(`/api/v1/api-keys/${id}`, { method: "DELETE" }),
  listAuditLogs: () => request("/api/v1/audit-logs?limit=40"),

  aiStatus: () => request("/api/v1/ai/status"),
  aiChat: (messages, attached_media = []) =>
    request("/api/v1/ai/chat", { method: "POST", body: { messages, attached_media } }),
};
