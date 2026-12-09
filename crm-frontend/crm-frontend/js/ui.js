// Fungsi bantu tampilan: ikon SVG, avatar, kartu KPI, label status, modal, notifikasi.

export function esc(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export const rupiah = (n) => "Rp" + Number(n || 0).toLocaleString("id-ID");

export function rupiahCompact(n) {
  const num = Number(n || 0);
  if (Math.abs(num) >= 1_000_000_000) return `Rp${(num / 1_000_000_000).toLocaleString("id-ID", { maximumFractionDigits: 1 })} M`;
  if (Math.abs(num) >= 1_000_000) return `Rp${(num / 1_000_000).toLocaleString("id-ID", { maximumFractionDigits: 1 })} jt`;
  return rupiah(num);
}

export function fmtDateTime(value) {
  if (!value) return "-";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return esc(value);
  return d.toLocaleString("id-ID", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function fmtDate(value) {
  if (!value) return "-";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return esc(value);
  return d.toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
}

// ---------------------------------------------------------------------------
// Ikon SVG ringan (tanpa ketergantungan CDN tambahan)
// ---------------------------------------------------------------------------
const ICONS = {
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  customers: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  leads: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  quotations: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/>',
  orders: '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/>',
  complaints: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  manpower: '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
  arrowLeft: '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
  arrowRight: '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  checkCircle: '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
  wallet: '<path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/><path d="M18 12a2 2 0 0 0 0 4h4v-4z"/>',
  trending: '<polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/>',
  target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
  building: '<path d="M3 21h18M5 21V7l8-4v18M19 21V11l-6-4"/><path d="M9 9v.01M9 12v.01M9 15v.01M9 18v.01"/>',
  phone: '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.58 2.81.7A2 2 0 0 1 22 16.92z"/>',
  mail: '<path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/><polyline points="22,6 12,13 2,6"/>',
  mapPin: '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
  search: '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
  refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
  kanban: '<rect x="3" y="3" width="5" height="18" rx="1"/><rect x="10" y="3" width="5" height="12" rx="1"/><rect x="17" y="3" width="4" height="15" rx="1"/>',
  table: '<rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="3" y1="15" x2="21" y2="15"/><line x1="9" y1="9" x2="9" y2="21"/>',
  sparkles: '<path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  truck: '<rect x="1" y="3" width="15" height="13"/><polygon points="16 8 20 8 23 11 23 16 16 16 16 8"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/>',
  info: '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
  x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
};

export function icon(name, cls = "w-4 h-4") {
  const path = ICONS[name] || ICONS.info;
  return `<svg class="${cls} shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
}

// ---------------------------------------------------------------------------
// Avatar inisial berwarna deterministik
// ---------------------------------------------------------------------------
const AVATAR_TONES = [
  "bg-teal-100 text-teal-800 ring-teal-200/80",
  "bg-indigo-100 text-indigo-800 ring-indigo-200/80",
  "bg-amber-100 text-amber-800 ring-amber-200/80",
  "bg-sky-100 text-sky-800 ring-sky-200/80",
  "bg-emerald-100 text-emerald-800 ring-emerald-200/80",
  "bg-violet-100 text-violet-800 ring-violet-200/80",
  "bg-rose-100 text-rose-800 ring-rose-200/80",
];

export function initials(name) {
  const clean = String(name || "?").replace(/^(PT|CV|UD)\.?\s+/i, "").trim();
  const parts = clean.split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[1][0]).toUpperCase();
}

export function avatar(name, size = "md", seed = "") {
  const str = String(seed || name || "x");
  let hash = 0;
  for (let i = 0; i < str.length; i++) hash = (hash * 31 + str.charCodeAt(i)) >>> 0;
  const tone = AVATAR_TONES[hash % AVATAR_TONES.length];
  const dims = {
    sm: "w-7 h-7 text-[11px]",
    md: "w-9 h-9 text-xs",
    lg: "w-12 h-12 text-sm",
  }[size] || "w-9 h-9 text-xs";
  return `<span class="inline-flex items-center justify-center rounded-xl font-display font-bold ring-1 shrink-0 ${dims} ${tone}">${esc(initials(name))}</span>`;
}

// ---------------------------------------------------------------------------
// Label & warna status (kode dari backend -> teks Indonesia)
// ---------------------------------------------------------------------------
const TONE = {
  neutral: "bg-slate-100 text-slate-700 ring-slate-200/80",
  info: "bg-sky-50 text-sky-800 ring-sky-200/80",
  indigo: "bg-indigo-50 text-indigo-700 ring-indigo-200/80",
  teal: "bg-teal-50 text-teal-800 ring-teal-200/80",
  ok: "bg-emerald-50 text-emerald-800 ring-emerald-200/80",
  warn: "bg-amber-50 text-amber-800 ring-amber-200/80",
  danger: "bg-rose-50 text-rose-700 ring-rose-200/80",
};

const DOT_TONE = {
  neutral: "bg-slate-400",
  info: "bg-sky-500",
  indigo: "bg-indigo-500",
  teal: "bg-teal-500",
  ok: "bg-emerald-500",
  warn: "bg-amber-500",
  danger: "bg-rose-500",
};

export const LABELS = {
  order: {
    DRAFT: ["Draft", "neutral"],
    CONFIRMED: ["Dikonfirmasi", "info"],
    IN_PRODUCTION: ["Diproduksi", "indigo"],
    READY_TO_SHIP: ["Siap kirim", "teal"],
    SHIPPED: ["Dikirim", "warn"],
    COMPLETED: ["Selesai", "ok"],
    CANCELLED: ["Dibatalkan", "danger"],
  },
  quotation: {
    DRAFT: ["Draft", "neutral"],
    SENT: ["Terkirim", "info"],
    APPROVED: ["Disetujui", "ok"],
    REJECTED: ["Ditolak", "danger"],
  },
  lead: {
    NEW: ["Baru", "info"],
    NEGOTIATION: ["Negosiasi", "indigo"],
    WON: ["Deal", "ok"],
    LOST: ["Gagal", "danger"],
  },
  complaint: {
    OPEN: ["Baru", "warn"],
    IN_PROGRESS: ["Diproses", "indigo"],
    REPLACEMENT_SENT: ["Pengganti dikirim", "teal"],
    RESOLVED: ["Selesai", "ok"],
  },
  priority: {
    LOW: ["Rendah", "neutral"],
    MEDIUM: ["Sedang", "warn"],
    HIGH: ["Tinggi", "danger"],
  },
  category: {
    QUALITY: ["Kualitas produk", "indigo"],
    DELIVERY: ["Pengiriman", "info"],
    SERVICE: ["Pelayanan", "teal"],
    OTHER: ["Lainnya", "neutral"],
  },
  decision: {
    DITOLAK: ["Klaim ditolak", "danger"],
    PENGGANTIAN: ["Barang pengganti", "info"],
    POTONGAN_HARGA: ["Potongan harga", "warn"],
    LAINNYA: ["Lainnya", "neutral"],
  },
  manpower: {
    BELUM_CEK: ["Menunggu cek anggaran", "warn"],
    PENDING_APPROVAL: ["Menunggu persetujuan anggaran", "warn"],
    FILLED: ["Posisi terisi", "ok"],
    OPEN: ["Anggaran disetujui, lowongan dibuka", "ok"],
    REJECTED: ["Anggaran ditolak", "danger"],
    CLOSED: ["Lowongan ditutup", "neutral"],
  },
  sync: {
    SYNCED: ["Tersinkron", "ok"],
    PENDING: ["Belum sinkron", "warn"],
    PENDING_APPROVAL: ["Menunggu approval Keuangan", "warn"],
    APPROVED: ["Disetujui Keuangan", "ok"],
    REJECTED: ["Ditolak Keuangan", "danger"],
  },
  customerType: {
    B2B: ["B2B", "indigo"],
    DISTRIBUTOR: ["Distributor", "teal"],
  },
  active: {
    true: ["Aktif", "ok"],
    false: ["Nonaktif", "danger"],
  },
  module: {
    CRM: ["CRM", "teal"],
    SCM: ["SCM", "indigo"],
    FINANCE: ["Keuangan", "ok"],
    HRM: ["HRM", "info"],
  },
};

export function label(kind, value) {
  const entry = LABELS[kind] && LABELS[kind][String(value)];
  return entry ? entry[0] : String(value ?? "-");
}

export function badge(kind, value) {
  const entry = LABELS[kind] && LABELS[kind][String(value)];
  const [text, tone] = entry || [String(value ?? "-"), "neutral"];
  return `<span class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap ring-1 ${TONE[tone] || TONE.neutral}">
    <span class="w-1.5 h-1.5 rounded-full ${DOT_TONE[tone] || DOT_TONE.neutral}"></span>${esc(text)}</span>`;
}

export function options(kind, selected, { blank } = {}) {
  const items = Object.entries(LABELS[kind]).map(
    ([value, [text]]) => `<option value="${esc(value)}" ${String(selected) === value ? "selected" : ""}>${esc(text)}</option>`,
  );
  if (blank !== undefined) items.unshift(`<option value="">${esc(blank)}</option>`);
  return items.join("");
}

// ---------------------------------------------------------------------------
// Kartu KPI & Potongan tampilan umum
// ---------------------------------------------------------------------------
const KPI_ACCENTS = {
  teal: { bar: "from-teal-500 to-cyan-500", iconBg: "bg-teal-50 text-teal-700 ring-teal-200/70" },
  emerald: { bar: "from-emerald-500 to-teal-500", iconBg: "bg-emerald-50 text-emerald-700 ring-emerald-200/70" },
  indigo: { bar: "from-indigo-500 to-blue-500", iconBg: "bg-indigo-50 text-indigo-700 ring-indigo-200/70" },
  amber: { bar: "from-amber-500 to-orange-500", iconBg: "bg-amber-50 text-amber-700 ring-amber-200/70" },
  rose: { bar: "from-rose-500 to-pink-500", iconBg: "bg-rose-50 text-rose-700 ring-rose-200/70" },
  violet: { bar: "from-violet-500 to-purple-500", iconBg: "bg-violet-50 text-violet-700 ring-violet-200/70" },
};

export function kpiCard({ title, value, note = "", iconName = "trending", tone = "teal", extra = "" }) {
  const a = KPI_ACCENTS[tone] || KPI_ACCENTS.teal;
  return `
    <div class="kpi-card">
      <div class="absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${a.bar}"></div>
      <div class="flex items-start justify-between gap-3">
        <div class="min-w-0">
          <p class="text-xs font-semibold uppercase tracking-wider text-steel">${esc(title)}</p>
          <p class="font-display text-2xl font-extrabold text-ink mt-1.5 tabular-nums tracking-tight truncate">${value}</p>
          ${note ? `<p class="text-xs text-steel mt-1">${note}</p>` : ""}
        </div>
        <div class="w-10 h-10 rounded-xl ring-1 flex items-center justify-center shrink-0 ${a.iconBg}">
          ${icon(iconName, "w-5 h-5")}
        </div>
      </div>
      ${extra}
    </div>`;
}

export function donutGauge(percent, { size = 60, stroke = 6, color = "#7C3AED" } = {}) {
  const pct = Math.max(0, Math.min(100, Number(percent) || 0));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const offset = c * (1 - pct / 100);
  return `
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" class="shrink-0 -rotate-90" aria-hidden="true">
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="#E2E8F0" stroke-width="${stroke}"/>
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}"
        stroke-linecap="round" stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}"/>
    </svg>`;
}

export function backLink(href, text) {
  return `<a href="${href}" class="inline-flex items-center gap-1.5 text-sm font-semibold text-petrol hover:text-petrol-dark mb-3 transition-colors">
    ${icon("arrowLeft", "w-4 h-4")}<span>${esc(text)}</span></a>`;
}

export function pageHeader(title, subtitle = "", actions = "") {
  return `
    <div class="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 mb-6">
      <div class="min-w-0">
        <h1 class="font-display text-2xl sm:text-3xl font-extrabold text-ink tracking-tight leading-tight">${esc(title)}</h1>
        ${subtitle ? `<p class="text-sm sm:text-[0.95rem] text-steel mt-1.5">${subtitle}</p>` : ""}
      </div>
      ${actions ? `<div class="flex flex-wrap items-center gap-2 shrink-0">${actions}</div>` : ""}
    </div>`;
}

export function panel(content, extra = "") {
  return `<section class="min-w-0 surface-card ${extra}">${content}</section>`;
}

export function loadingBlock(text = "Memuat data…") {
  return `
    <div class="py-16 flex flex-col items-center justify-center gap-3 text-steel">
      <div class="w-9 h-9 rounded-full border-[3px] border-petrol/20 border-t-petrol animate-spin"></div>
      <p class="text-sm font-medium">${esc(text)}</p>
    </div>`;
}

export function errorBlock(message, retry = true) {
  return `
    <div class="rounded-2xl border border-rose-200 bg-rose-50/90 text-rose-800 p-5 flex items-start gap-3.5 shadow-sm">
      <div class="w-10 h-10 rounded-xl bg-rose-100 text-rose-600 flex items-center justify-center shrink-0">
        ${icon("complaints", "w-5 h-5")}
      </div>
      <div class="min-w-0">
        <p class="font-display font-bold text-base">Data tidak bisa dimuat</p>
        <p class="text-sm mt-1 text-rose-700">${esc(message)}</p>
        ${retry ? `<button class="btn btn-secondary btn-sm mt-3" onclick="window.dispatchEvent(new HashChangeEvent('hashchange'))">${icon("refresh", "w-3.5 h-3.5")} Muat ulang</button>` : ""}
      </div>
    </div>`;
}

export function emptyRow(colspan, text) {
  return `<tr><td colspan="${colspan}" class="text-center text-steel py-12 px-4">
    <div class="inline-flex flex-col items-center gap-2">
      <span class="w-10 h-10 rounded-full bg-slate-100 text-slate-400 flex items-center justify-center">${icon("info", "w-5 h-5")}</span>
      <p class="text-sm">${text}</p>
    </div>
  </td></tr>`;
}

export function infoRow(name, value) {
  return `<div class="py-2.5 grid grid-cols-5 gap-3 border-b border-slate-100 last:border-0 text-sm">
    <dt class="col-span-2 text-steel font-medium">${esc(name)}</dt>
    <dd class="col-span-3 text-ink font-medium break-words">${value}</dd>
  </div>`;
}

// ---------------------------------------------------------------------------
// Notifikasi (Toast dengan ikon & tombol tutup)
// ---------------------------------------------------------------------------
export function toast(message, type = "ok") {
  const area = document.getElementById("toast-area");
  const styles = {
    ok: { wrap: "border-emerald-200 bg-white", iconBg: "bg-emerald-50 text-emerald-600", ic: "checkCircle" },
    error: { wrap: "border-rose-200 bg-white", iconBg: "bg-rose-50 text-rose-600", ic: "complaints" },
    warn: { wrap: "border-amber-200 bg-white", iconBg: "bg-amber-50 text-amber-600", ic: "info" },
  };
  const s = styles[type] || styles.ok;
  const el = document.createElement("div");
  el.className = `toast-item flex items-start gap-3 border ${s.wrap} shadow-xl shadow-slate-900/10 rounded-xl p-3.5 text-sm`;
  el.innerHTML = `
    <span class="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${s.iconBg}">${icon(s.ic, "w-4 h-4")}</span>
    <p class="flex-1 text-ink font-medium leading-snug pt-0.5">${esc(message)}</p>
    <button type="button" class="text-slate-400 hover:text-slate-700 p-0.5" aria-label="Tutup">${icon("x", "w-4 h-4")}</button>`;
  el.querySelector("button").addEventListener("click", () => el.remove());
  area.appendChild(el);
  setTimeout(() => el.remove(), type === "error" ? 7000 : 4200);
}

// ---------------------------------------------------------------------------
// Modal berisi form
// ---------------------------------------------------------------------------
const modal = () => document.getElementById("modal");
let lastFocus = null;

export function closeModal() {
  modal().classList.add("hidden");
  document.getElementById("modal-body").innerHTML = "";
  if (lastFocus) lastFocus.focus();
}

document.addEventListener("click", (e) => {
  if (e.target.closest("[data-close]")) closeModal();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !modal().classList.contains("hidden")) closeModal();
});

export function openForm({ title, body, submitText = "Simpan", onSubmit, onOpen, wide = false }) {
  lastFocus = document.activeElement;
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-panel").classList.toggle("max-w-2xl", wide);
  document.getElementById("modal-panel").classList.toggle("max-w-lg", !wide);
  document.getElementById("modal-body").innerHTML = `
    <form novalidate>
      <div class="space-y-4">${body}</div>
      <p class="form-error hidden mt-4 text-rose-700 bg-rose-50 border border-rose-200 rounded-xl p-3 text-sm font-medium" role="alert"></p>
      <div class="flex justify-end gap-2 mt-6 pt-4 border-t border-slate-100">
        <button type="button" class="btn btn-secondary" data-close>Batal</button>
        <button type="submit" class="btn btn-primary">${esc(submitText)}</button>
      </div>
    </form>`;
  modal().classList.remove("hidden");
  const form = modal().querySelector("form");
  const errorBox = form.querySelector(".form-error");
  const submit = form.querySelector('button[type="submit"]');
  if (onOpen) onOpen(form);
  const first = form.querySelector("input, select, textarea");
  if (first) first.focus();

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.classList.add("hidden");
    submit.disabled = true;
    try {
      await onSubmit(readForm(form), form);
      closeModal();
    } catch (err) {
      errorBox.textContent = err.message || String(err);
      errorBox.classList.remove("hidden");
    } finally {
      submit.disabled = false;
    }
  });
}

export function confirmAction({ title, message, confirmText = "Lanjutkan", danger = false }) {
  return new Promise((resolve) => {
    let answered = false;
    openForm({
      title,
      body: `<p class="text-slate-600 leading-relaxed">${message}</p>`,
      submitText: confirmText,
      onSubmit: async () => { answered = true; resolve(true); },
      onOpen: (form) => {
        if (danger) form.querySelector('button[type="submit"]').className = "btn btn-danger";
        const observer = new MutationObserver(() => {
          if (modal().classList.contains("hidden")) {
            observer.disconnect();
            if (!answered) resolve(false);
          }
        });
        observer.observe(modal(), { attributes: true, attributeFilter: ["class"] });
      },
    });
  });
}

export function readForm(form) {
  const values = {};
  for (const el of form.querySelectorAll("[name]")) {
    if (el.type === "checkbox") { values[el.name] = el.checked; continue; }
    if (el.type === "radio") { if (el.checked) values[el.name] = el.value; continue; }
    let value = el.value.trim();
    if (el.dataset.type === "number") value = value === "" ? null : Number(value);
    else if (value === "") value = null;
    values[el.name] = value;
  }
  return values;
}

export function field(labelText, inputHtml, hint = "") {
  return `<label class="block">
    <span class="label">${esc(labelText)}</span>
    ${inputHtml}
    ${hint ? `<span class="block text-xs text-steel mt-1.5 leading-relaxed">${hint}</span>` : ""}
  </label>`;
}

export function hashParams() {
  const query = window.location.hash.split("?")[1] || "";
  return Object.fromEntries(new URLSearchParams(query));
}

export function on(root, selector, handler) {
  root.addEventListener("click", (e) => {
    const target = e.target.closest(selector);
    if (target && root.contains(target)) handler(target, e);
  });
}

export async function runAction(fn, successMessage) {
  try {
    const result = await fn();
    if (successMessage) toast(successMessage, "ok");
    return result;
  } catch (err) {
    toast(err.message || String(err), "error");
    return undefined;
  }
}

export function mount(container, html = "") {
  const view = document.createElement("div");
  view.className = "page-enter";
  view.innerHTML = html;
  container.replaceChildren(view);
  return view;
}
