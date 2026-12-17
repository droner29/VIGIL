export function getApiOrigin(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL || "").trim().replace(/\/+$/, "");
  if (!raw) return "";
  if (raw.startsWith("http://") || raw.startsWith("https://")) {
    return raw;
  }
  return `https://${raw}`;
}

export function getWebSocketUrl(path: string): string {
  const origin = getApiOrigin();
  if (origin) {
    const wsOrigin = origin.replace(/^https:/, "wss:").replace(/^http:/, "ws:");
    return `${wsOrigin}${path}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path}`;
}

const API_ORIGIN = getApiOrigin();
const API_BASE = `${API_ORIGIN}/api/v1`;
const V2_API_BASE = `${API_ORIGIN}/api`;

export function getAuthToken(): string | null {
  return localStorage.getItem("vigil_token");
}

export function setAuthToken(token: string | null): void {
  if (token) {
    localStorage.setItem("vigil_token", token);
  } else {
    localStorage.removeItem("vigil_token");
  }
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function _request<T = any>(
  base: string,
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getAuthToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${base}${path}`, {
    ...options,
    credentials: "include",
    headers,
  });

  if (!res.ok) {
    let errBody: any = null;
    try {
      errBody = await res.json();
    } catch {
      errBody = await res.text();
    }
    const msg =
      typeof errBody?.detail === "string"
        ? errBody.detail
        : errBody?.detail?.message || errBody?.message || `HTTP ${res.status}`;
    throw new ApiError(msg, res.status, errBody?.detail);
  }

  if (res.status === 204) {
    return {} as T;
  }
  return res.json() as Promise<T>;
}

export function apiRequest<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  return _request<T>(API_BASE, path, options);
}

export function v2Request<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  return _request<T>(V2_API_BASE, path, options);
}
