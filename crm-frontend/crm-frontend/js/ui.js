// Fungsi bantu tampilan: format angka, label status, modal, notifikasi.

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
// Label & warna status (kode dari backend -> teks Indonesia)
// ---------------------------------------------------------------------------
const TONE = {
  neutral: "bg-[#EEF0EC] text-steel",
  info: "bg-petrol-light text-petrol-dark",
  ok: "bg-ok-light text-ok",
  warn: "bg-signal-light text-signal",
  danger: "bg-danger-light text-danger",
};

export const LABELS = {
  order: {
    DRAFT: ["Draft", "neutral"], CONFIRMED: ["Dikonfirmasi", "info"],
    IN_PRODUCTION: ["Diproduksi", "info"], READY_TO_SHIP: ["Siap kirim", "info"],
    SHIPPED: ["Dikirim", "info"], COMPLETED: ["Selesai", "ok"], CANCELLED: ["Dibatalkan", "danger"],
  },
  quotation: {
    DRAFT: ["Draft", "neutral"], SENT: ["Terkirim", "info"],
    APPROVED: ["Disetujui", "ok"], REJECTED: ["Ditolak", "danger"],
  },
  lead: {
    NEW: ["Baru", "neutral"], NEGOTIATION: ["Negosiasi", "info"],
    WON: ["Deal", "ok"], LOST: ["Gagal", "danger"],
  },
  complaint: {
    OPEN: ["Baru", "warn"], IN_PROGRESS: ["Diproses", "info"],
    REPLACEMENT_SENT: ["Pengganti dikirim", "info"], RESOLVED: ["Selesai", "ok"],
  },
  priority: { LOW: ["Rendah", "neutral"], MEDIUM: ["Sedang", "warn"], HIGH: ["Tinggi", "danger"] },
  category: {
    QUALITY: ["Kualitas produk", "neutral"], DELIVERY: ["Pengiriman", "neutral"],
    SERVICE: ["Pelayanan", "neutral"], OTHER: ["Lainnya", "neutral"],
  },
  decision: {
    DITOLAK: ["Klaim ditolak", "danger"], PENGGANTIAN: ["Barang pengganti", "info"], POTONGAN_HARGA: ["Potongan harga", "info"],
    LAINNYA: ["Lainnya", "neutral"],
  },
  manpower: {
    BELUM_CEK: ["Menunggu cek anggaran", "warn"], PENDING_APPROVAL: ["Menunggu persetujuan anggaran", "warn"],
    FILLED: ["Posisi terisi", "ok"], OPEN: ["Anggaran disetujui, lowongan dibuka", "ok"],
    REJECTED: ["Anggaran ditolak", "danger"], CLOSED: ["Lowongan ditutup", "neutral"],
  },
  sync: { SYNCED: ["Tersinkron", "ok"], PENDING: ["Belum sinkron", "warn"] },
  customerType: { B2B: ["B2B", "neutral"], DISTRIBUTOR: ["Distributor", "neutral"] },
  active: { true: ["Aktif", "ok"], false: ["Nonaktif", "danger"] },
  module: { CRM: ["CRM", "neutral"], SCM: ["SCM", "neutral"], FINANCE: ["Keuangan", "neutral"], HRM: ["HRM", "neutral"] },
};

export function label(kind, value) {
  const entry = LABELS[kind] && LABELS[kind][String(value)];
  return entry ? entry[0] : String(value ?? "-");
}

export function badge(kind, value) {
  const entry = LABELS[kind] && LABELS[kind][String(value)];
  const [text, tone] = entry || [String(value ?? "-"), "neutral"];
  return `<span class="inline-block rounded px-2 py-0.5 text-sm font-medium whitespace-nowrap ${TONE[tone]}">${esc(text)}</span>`;
}

export function options(kind, selected, { blank } = {}) {
  const items = Object.entries(LABELS[kind]).map(
    ([value, [text]]) => `<option value="${esc(value)}" ${String(selected) === value ? "selected" : ""}>${esc(text)}</option>`,
  );
  if (blank !== undefined) items.unshift(`<option value="">${esc(blank)}</option>`);
  return items.join("");
}

// ---------------------------------------------------------------------------
// Potongan tampilan umum
// ---------------------------------------------------------------------------
export function pageHeader(title, subtitle = "", actions = "") {
  return `
    <div class="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3 mb-6">
      <div>
        <h1 class="font-display text-3xl font-semibold leading-tight">${esc(title)}</h1>
        ${subtitle ? `<p class="text-steel mt-1">${subtitle}</p>` : ""}
      </div>
      ${actions ? `<div class="flex flex-wrap gap-2">${actions}</div>` : ""}
    </div>`;
}

export function panel(content, extra = "") {
  return `<section class="min-w-0 bg-white border border-line rounded-md ${extra}">${content}</section>`;
}

export function loadingBlock(text = "Memuat data…") {
  return `<p class="text-steel py-10 text-center">${esc(text)}</p>`;
}

export function errorBlock(message, retry = true) {
  return `
    <div class="border border-danger/30 bg-danger-light text-danger rounded-md p-4">
      <p class="font-semibold">Data tidak bisa dimuat</p>
      <p class="mt-1">${esc(message)}</p>
      ${retry ? `<button class="btn btn-secondary btn-sm mt-3" onclick="window.dispatchEvent(new HashChangeEvent('hashchange'))">Muat ulang</button>` : ""}
    </div>`;
}

export function emptyRow(colspan, text) {
  return `<tr><td colspan="${colspan}" class="text-center text-steel py-10">${text}</td></tr>`;
}

export function infoRow(name, value) {
  return `<div class="py-2 grid grid-cols-5 gap-3 border-b border-[#ECEEEA] last:border-0">
    <dt class="col-span-2 text-steel">${esc(name)}</dt>
    <dd class="col-span-3 break-words">${value}</dd>
  </div>`;
}

// ---------------------------------------------------------------------------
// Notifikasi
// ---------------------------------------------------------------------------
export function toast(message, type = "ok") {
  const area = document.getElementById("toast-area");
  const tones = {
    ok: "border-ok bg-white",
    error: "border-danger bg-white",
    warn: "border-signal bg-white",
  };
  const el = document.createElement("div");
  el.className = `border-l-4 ${tones[type] || tones.ok} shadow-lg rounded px-4 py-3 text-sm`;
  el.textContent = message;
  area.appendChild(el);
  setTimeout(() => el.remove(), type === "error" ? 7000 : 4000);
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

/**
 * Buka modal berisi form.
 * onSubmit(values, form) dipanggil saat form dikirim; jika melempar error,
 * pesan ditampilkan di modal dan modal tetap terbuka.
 */
export function openForm({ title, body, submitText = "Simpan", onSubmit, onOpen, wide = false }) {
  lastFocus = document.activeElement;
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-panel").classList.toggle("max-w-2xl", wide);
  document.getElementById("modal-panel").classList.toggle("max-w-lg", !wide);
  document.getElementById("modal-body").innerHTML = `
    <form novalidate>
      <div class="space-y-4">${body}</div>
      <p class="form-error hidden mt-4 text-danger bg-danger-light rounded p-3 text-sm" role="alert"></p>
      <div class="flex justify-end gap-2 mt-6">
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

/** Dialog konfirmasi sederhana. Mengembalikan Promise<boolean>. */
export function confirmAction({ title, message, confirmText = "Lanjutkan", danger = false }) {
  return new Promise((resolve) => {
    let answered = false;
    openForm({
      title,
      body: `<p>${message}</p>`,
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

/** Baca isi form. data-type="number" -> angka, data-type="int-or-null", checkbox -> boolean. */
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
    ${hint ? `<span class="block text-sm text-steel mt-1">${hint}</span>` : ""}
  </label>`;
}

/** Ambil parameter dari hash, contoh #/quotations/new?customer_id=3 */
export function hashParams() {
  const query = window.location.hash.split("?")[1] || "";
  return Object.fromEntries(new URLSearchParams(query));
}

/** Pasang event klik dengan delegasi. */
export function on(root, selector, handler) {
  root.addEventListener("click", (e) => {
    const target = e.target.closest(selector);
    if (target && root.contains(target)) handler(target, e);
  });
}

/** Jalankan aksi API dengan notifikasi berhasil/gagal. */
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

/**
 * Ganti isi container dengan elemen baru dan kembalikan elemen itu.
 * Event listener dipasang ke elemen baru ini, sehingga saat halaman dirender
 * ulang, listener lama ikut terbuang (tidak dobel).
 */
export function mount(container, html = "") {
  const view = document.createElement("div");
  view.innerHTML = html;
  container.replaceChildren(view);
  return view;
}
