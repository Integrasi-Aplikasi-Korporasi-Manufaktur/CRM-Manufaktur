// Pembungkus fetch: semua panggilan ke backend CRM lewat sini.
import { getApiBase } from "./config.js";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function errorMessage(data, status) {
  const detail = data && data.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // Error validasi 422 dari FastAPI
    return detail
      .map((d) => {
        const field = (d.loc || []).filter((p) => p !== "body" && p !== "query").join(".");
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join("; ");
  }
  return `Permintaan gagal (HTTP ${status})`;
}

export function getApiRoot() {
  return getApiBase().replace(/\/v1$/, "");
}

async function request(method, path, { body, params, headers, fromRoot = false } = {}) {
  const url = new URL((fromRoot ? getApiRoot() : getApiBase()) + path);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, value);
    }
  }

  let response;
  try {
    response = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json", "ngrok-skip-browser-warning": "true", ...(headers || {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(
      `Tidak bisa terhubung ke server CRM (${getApiBase()}). Pastikan backend berjalan dan alamatnya benar di Pengaturan.`,
      0,
    );
  }

  if (response.status === 204) return null;
  const text = await response.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch { data = text; }
  }
  if (!response.ok) throw new ApiError(errorMessage(data, response.status), response.status);
  return data;
}

export const api = {
  get: (path, params) => request("GET", path, { params }),
  post: (path, body, headers) => request("POST", path, { body, headers }),
  postRoot: (path, body, headers) => request("POST", path, { body, headers, fromRoot: true }),
  put: (path, body) => request("PUT", path, { body }),
  patch: (path, body, headers) => request("PATCH", path, { body, headers }),
  del: (path) => request("DELETE", path),
};

export async function checkHealth() {
  const response = await fetch(`${getApiRoot()}/health`, { headers: { "ngrok-skip-browser-warning": "true" } });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}
