// Alamat API backend CRM dan kunci untuk panel simulasi.
//
// Alamat dideteksi otomatis:
// - GitHub Codespaces: https://nama-5500.app.github.dev  -> https://nama-8000.app.github.dev/v1
// - Laptop:            http://localhost:5500             -> http://localhost:8000/v1
// Bisa diganti manual di halaman Pengaturan (disimpan di browser).

function readSaved(key) {
  try { return localStorage.getItem(key) || ""; } catch { return ""; }
}

export function saveSetting(key, value) {
  try {
    if (value) localStorage.setItem(key, value);
    else localStorage.removeItem(key);
  } catch { /* penyimpanan browser tidak tersedia */ }
}

export function detectApiBase() {
  const { protocol, hostname } = window.location;
  const codespace = hostname.match(/^(.*)-\d+\.app\.github\.dev$/);
  if (codespace) return `${protocol}//${codespace[1]}-8000.app.github.dev/v1`;
  return `http://${hostname || "localhost"}:8000/v1`;
}

export function getApiBase() {
  return (readSaved("crm_api_base") || detectApiBase()).replace(/\/+$/, "");
}

// Kunci untuk panel "Simulasi modul lain" (hanya untuk demo, sama dengan .env backend)
export function getDemoKeys() {
  return {
    SCM: readSaved("crm_demo_key_scm") || "scm-dev-key",
    FINANCE: readSaved("crm_demo_key_finance") || "finance-dev-key",
    HRM: readSaved("crm_demo_key_hrm") || "hrm-dev-key",
  };
}
