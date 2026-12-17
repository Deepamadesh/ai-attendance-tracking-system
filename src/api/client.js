/** Centralized API client with Bearer token authentication and configurable Backend URL. */

const TOKEN_KEY = 'smartattend_token';
const USER_KEY = 'smartattend_user';
const API_URL_KEY = 'smartattend_api_url';

export function getApiBaseUrl() {
  const saved = (localStorage.getItem(API_URL_KEY) || '').trim();
  const envUrl = (import.meta.env.VITE_API_URL || '').trim();
  return (saved || envUrl).replace(/\/+$/, '');
}

export function setApiBaseUrl(url) {
  const cleaned = (url || '').trim().replace(/\/+$/, '');
  if (cleaned) {
    localStorage.setItem(API_URL_KEY, cleaned);
  } else {
    localStorage.removeItem(API_URL_KEY);
  }
}

function resolveApiUrl(path) {
  if (/^https?:\/\//i.test(path)) return path;
  const base = getApiBaseUrl();
  return base ? `${base}${path}` : path;
}

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function storeAuth(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export async function apiRequest(path, options = {}) {
  const token = getStoredToken();
  const headers = { ...(options.headers || {}) };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData;
  if (!isFormData && options.body && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  let res;
  try {
    res = await fetch(resolveApiUrl(path), {
      ...options,
      headers,
      credentials: getApiBaseUrl() ? 'omit' : 'include',
    });
  } catch {
    const target = getApiBaseUrl() || 'local backend (/api)';
    throw new Error(`Cannot reach SmartAttend backend (${target}). Start python backend/app.py or configure Backend Server URL.`);
  }

  const contentType = res.headers.get('content-type') || '';
  const isJson = contentType.includes('application/json');
  const data = isJson ? await res.json() : await res.text();

  if (!res.ok || !isJson) {
    const target = getApiBaseUrl() || 'local backend (/api)';
    const msg =
      (data && data.error) ||
      (!isJson
        ? `Backend API not reachable at ${target}. Start python backend/app.py and enter its public URL in "Configure Backend Server URL".`
        : `Request failed (${res.status})`);
    const err = new Error(msg);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

export async function downloadAuthenticatedFile(path, fallbackFilename) {
  const token = getStoredToken();
  const res = await fetch(resolveApiUrl(path), {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    credentials: getApiBaseUrl() ? 'omit' : 'include',
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `Export failed (${res.status})`);
  }
  const blob = await res.blob();
  const disposition = res.headers.get('content-disposition') || '';
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const filename = match ? match[1] : fallbackFilename;

  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function mediaUrl(relPath) {
  if (!relPath) return '';
  const cleaned = relPath.replace(/^\/+/, '');
  const base = getApiBaseUrl();
  const token = getStoredToken();
  const path = `/api/media/${cleaned}`;
  if (base && token) {
    return `${base}${path}?token=${encodeURIComponent(token)}`;
  }
  return `${base}${path}`;
}
