const API_URL = import.meta.env.VITE_API_URL || "";

export function getToken() {
  return localStorage.getItem("mieterstrom-token");
}

export function saveToken(token) {
  if (token) localStorage.setItem("mieterstrom-token", token);
  else localStorage.removeItem("mieterstrom-token");
}

function responseError(payload, status) {
  const detail = payload?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((error) => {
      const parts = error.loc?.filter((part) => part !== "body") || [];
      const message = (error.msg || "Ungültige Eingabe").replace(/^Value error,\s*/, "");
      if (parts[0] === "points" && typeof parts[1] === "number" && parts[2] === "name") {
        return `Messpunkt ${parts[1] + 1}: ${message}`;
      }
      const location = parts.join(".");
      return `${location ? `${location}: ` : ""}${message}`;
    }).join("; ");
  }
  return `Anfrage fehlgeschlagen (${status})`;
}

export async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_URL}/api${path}`, { ...options, headers });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401) saveToken(null);
    throw new Error(responseError(payload, response.status));
  }
  return payload;
}

async function fetchApiFile(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_URL}/api${path}`, { ...options, headers });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    if (response.status === 401) saveToken(null);
    throw new Error(responseError(payload, response.status));
  }
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") || "";
  const filename = disposition.match(/filename="([^"]+)"/i)?.[1]
    || disposition.match(/filename=([^;]+)/i)?.[1]
    || "abrechnung.pdf";
  return { blob, filename };
}

export async function apiFileUrl(path, options = {}) {
  const { blob } = await fetchApiFile(path, options);
  return URL.createObjectURL(blob);
}

export async function downloadApiFile(path, options = {}) {
  const { blob, filename } = await fetchApiFile(path, options);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function dateTime(value) {
  return new Intl.DateTimeFormat("de-DE", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Europe/Berlin",
  }).format(new Date(value));
}
