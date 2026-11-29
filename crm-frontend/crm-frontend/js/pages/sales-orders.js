import { api } from "../api.js";
import { getDemoKeys } from "../config.js";
import {
  badge, confirmAction, emptyRow, esc, field, fmtDate, fmtDateTime, infoRow, label, mount, on,
  openForm, options, pageHeader, panel, rupiah, runAction, toast,
} from "../ui.js";

const FLOW = [
  { status: "DRAFT", owner: "CRM" },
  { status: "CONFIRMED", owner: "CRM" },
  { status: "IN_PRODUCTION", owner: "SCM" },
  { status: "READY_TO_SHIP", owner: "SCM" },
  { status: "SHIPPED", owner: "SCM" },
  { status: "COMPLETED", owner: "Keuangan" },
];

// Langkah berikutnya yang boleh dilakukan modul lain (untuk panel simulasi)
const NEXT_BY_PARTNER = {
  CONFIRMED: [["IN_PRODUCTION", "SCM"], ["READY_TO_SHIP", "SCM"]],
  IN_PRODUCTION: [["READY_TO_SHIP", "SCM"]],
  READY_TO_SHIP: [["SHIPPED", "SCM"]],
  SHIPPED: [["PAID", "FINANCE"]],
};

// ---------------------------------------------------------------------------
// Daftar sales order
// ---------------------------------------------------------------------------
export async function renderSalesOrders(container) {
  const app = mount(container, `
    ${pageHeader("Sales Order", "Pesanan resmi dari quotation yang disetujui. Buat pesanan baru dari halaman quotation.")}
    <form id="filters" class="flex flex-wrap gap-3 mb-4">
      <select class="field w-auto" name="status">${options("order", "", { blank: "Semua status" })}</select>
      <select class="field w-auto" name="sync_status">${options("sync", "", { blank: "Semua sinkronisasi" })}</select>
    </form>
    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Nomor</th><th>Pelanggan</th><th>Sales</th><th class="num">Total</th><th>Status</th><th>Sinkronisasi</th><th>Dibuat</th></tr></thead>
      <tbody id="rows"><tr><td colspan="7" class="text-center text-steel py-8">Memuat…</td></tr></tbody>
    </table></div>`)}
  `);
  const form = app.querySelector("#filters");
  const rows = app.querySelector("#rows");

  async function load() {
    try {
      const list = await api.get("/sales-orders", Object.fromEntries(new FormData(form)));
      rows.innerHTML = list.length ? list.map((o) => `
        <tr class="clickable" data-id="${o.id}" tabindex="0">
          <td class="font-semibold">${esc(o.order_number)}</td>
          <td>${esc(o.customer_name)}</td>
          <td>${esc(o.sales_name || `#${o.sales_id}`)}</td>
          <td class="num">${rupiah(o.total_amount)}</td>
          <td>${badge("order", o.status)}</td>
          <td>${badge("sync", o.sync_status)}</td>
          <td class="whitespace-nowrap">${fmtDate(o.created_at)}</td>
        </tr>`).join("") : emptyRow(7, "Belum ada sales order dengan filter ini.");
    } catch (err) {
      rows.innerHTML = emptyRow(7, `<span class="text-danger">${esc(err.message)}</span>`);
    }
  }
  form.addEventListener("change", load);
  on(rows, "tr[data-id]", (tr) => { location.hash = `#/sales-orders/${tr.dataset.id}`; });
  rows.addEventListener("keydown", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (tr && e.key === "Enter") location.hash = `#/sales-orders/${tr.dataset.id}`;
  });
  await load();
}

// ---------------------------------------------------------------------------
// Jalur status (lini produksi)
// ---------------------------------------------------------------------------
function statusTrack(order) {
  const reached = new Set(order.status_history.map((h) => h.to_status));
  const currentIndex = FLOW.findIndex((f) => f.status === order.status);
  return `
    <ol class="track" aria-label="Alur status pesanan">
      ${FLOW.map((step, i) => {
        let state = "";
        if (i < currentIndex) state = reached.has(step.status) ? "done" : "done skipped";
        if (i === currentIndex) state = "current";
        const when = order.status_history.find((h) => h.to_status === step.status);
        return `
          <li class="track-stop ${state}" ${i === currentIndex ? 'aria-current="step"' : ""}>
            <span class="track-dot"></span>
            <p class="font-semibold leading-tight ${i > currentIndex ? "text-steel" : ""}">${esc(label("order", step.status))}</p>
            <p class="track-owner">${i < currentIndex && !reached.has(step.status) ? "Dilewati (stok tersedia)" : `Oleh ${step.owner}`}</p>
            ${when ? `<p class="track-owner">${fmtDateTime(when.changed_at)}</p>` : ""}
          </li>`;
      }).join("")}
    </ol>`;
}

// ---------------------------------------------------------------------------
// Detail sales order
// ---------------------------------------------------------------------------
export async function renderSalesOrderDetail(container, id) {
  const [o, complaints] = await Promise.all([
    api.get(`/sales-orders/${id}`),
    api.get("/complaints", { sales_order_id: id }),
  ]);
  const reload = () => renderSalesOrderDetail(container, id).catch((err) => toast(err.message, "error"));
  const keys = getDemoKeys();
  const nextSteps = NEXT_BY_PARTNER[o.status] || [];

  const app = mount(container, `
    <a href="#/sales-orders" class="text-petrol hover:underline">Kembali ke daftar sales order</a>
    ${pageHeader(o.order_number, `${badge("order", o.status)} &nbsp; ${badge("sync", o.sync_status)}`, `
      ${o.status === "DRAFT" ? `<button class="btn btn-primary" id="confirm">Konfirmasi pesanan</button>` : ""}
      ${o.production_request_id && ["CONFIRMED", "IN_PRODUCTION", "READY_TO_SHIP"].includes(o.status)
        ? `<button class="btn btn-secondary" id="sync-scm">Baca status dari SCM</button>` : ""}
      ${["CONFIRMED", "IN_PRODUCTION", "READY_TO_SHIP"].includes(o.status) && !(o.advance_amount > 0)
        ? `<button class="btn btn-secondary" id="advance">Catat DP</button>` : ""}
      <button class="btn btn-secondary" id="complaint">Catat komplain</button>`)}

    ${panel(`<div class="p-5 md:p-6">${statusTrack(o)}</div>`, "mb-6")}

    ${o.sync_status === "PENDING" ? `
      <div class="mb-6 border border-signal/40 bg-signal-light rounded-md p-4 flex flex-col sm:flex-row sm:items-center gap-3 justify-between">
        <div>
          <p class="font-semibold text-signal">Data belum terkirim ke modul lain</p>
          <p class="text-sm mt-1">${esc(o.sync_error || "Ada pengiriman yang gagal.")}</p>
        </div>
        <button class="btn btn-primary" id="retry">Kirim ulang</button>
      </div>` : ""}

    ${o.dp_pending && o.status === "CONFIRMED" ? `
      <div class="mb-6 border border-signal/40 bg-signal-light rounded-md p-4">
        <p class="font-semibold text-signal">Menunggu DP sebelum produksi</p>
        <p class="text-sm mt-1">DP ${rupiah(o.dp_amount_required)} (30% dari total sebelum PPN) wajib untuk pelanggan baru atau pesanan di atas Rp50 juta. Pesanan dikirim ke SCM setelah DP tercatat di Keuangan.</p>
      </div>` : ""}

    ${o.status === "DRAFT" ? `<p class="mb-6 text-steel">Konfirmasi pesanan akan meminta Keuangan mengecek sisa limit kredit pelanggan, lalu mengirim perintah produksi ke SCM.</p>` : ""}

    <div class="grid lg:grid-cols-3 gap-6">
      ${panel(`<div class="p-5">
        <h2 class="font-display text-xl font-semibold mb-2">Informasi</h2>
        <dl>
          ${infoRow("Pelanggan", `<a class="text-petrol hover:underline" href="#/customers/${o.customer_id}">${esc(o.customer_name)}</a>`)}
          ${infoRow("Sales", esc(o.sales_name || `#${o.sales_id}`))}
          ${infoRow("Dari quotation", `<a class="text-petrol hover:underline" href="#/quotations/${o.quotation_id}">Lihat quotation</a>`)}
          ${infoRow("Termin pembayaran", `${o.payment_term_days} hari`)}
          ${infoRow("Tanggal dibutuhkan", esc(o.required_date || "-"))}
          ${infoRow("Pesanan di SCM", esc(o.production_request_id || "-"))}
          ${infoRow("Status di SCM", esc(o.production_status || "-"))}
          ${infoRow("No. pengiriman", esc(o.shipment_no || "-"))}
          ${infoRow("Invoice", esc(o.invoice_number || o.invoice_id || "-"))}
          ${infoRow("Status pembayaran", esc(o.payment_status || "-"))}
          ${infoRow("Total invoice (+PPN)", o.invoice_total == null ? "-" : rupiah(o.invoice_total))}
          ${infoRow("Sisa tagihan", o.outstanding_amount == null ? "-" : rupiah(o.outstanding_amount))}
          ${infoRow("Jatuh tempo", esc(o.invoice_due_date || "-"))}
          ${infoRow("DP diterima", o.advance_amount > 0
            ? `${rupiah(o.advance_amount)} (${esc(o.advance_reference || "belum terkirim ke Keuangan")})` : "-")}
          ${infoRow("Dikonfirmasi", fmtDateTime(o.confirmed_at))}
          ${infoRow("Lunas", fmtDateTime(o.completed_at))}
        </dl>
      </div>`)}

      ${panel(`<div class="p-5">
        <h2 class="font-display text-xl font-semibold mb-2">Barang dipesan</h2>
        <div class="overflow-x-auto"><table class="data-table">
          <thead><tr><th>Produk</th><th class="num">Harga</th><th class="num">Jumlah</th><th class="num">Diskon</th><th class="num">Subtotal</th></tr></thead>
          <tbody>${o.items.map((i) => `
            <tr><td>${esc(i.product_name)}</td><td class="num">${rupiah(i.unit_price)}</td><td class="num">${i.quantity}</td>
            <td class="num">${i.discount_percent}%</td><td class="num">${rupiah(i.line_total)}</td></tr>`).join("")}
          </tbody>
          <tfoot><tr><td colspan="4" class="font-display text-lg font-semibold">Total</td>
            <td class="num font-display text-lg font-semibold">${rupiah(o.total_amount)}</td></tr></tfoot>
        </table></div>
      </div>`, "lg:col-span-2")}
    </div>

    <div class="grid lg:grid-cols-2 gap-6 mt-6">
      ${panel(`<div class="p-5">
        <h2 class="font-display text-xl font-semibold mb-3">Riwayat status</h2>
        <ol class="space-y-3">${[...o.status_history].reverse().map((h) => `
          <li class="border-l-2 border-petrol/40 pl-3">
            <p><span class="font-semibold">${esc(label("order", h.to_status))}</span>
              <span class="text-steel">oleh ${esc(label("module", h.changed_by))}</span></p>
            <p class="text-sm text-steel">${fmtDateTime(h.changed_at)}</p>
            ${h.note ? `<p class="text-sm mt-0.5">${esc(h.note)}</p>` : ""}
          </li>`).join("")}</ol>
      </div>`)}

      ${panel(`<div class="p-5">
        <h2 class="font-display text-xl font-semibold mb-3">Komplain pesanan ini</h2>
        ${complaints.length ? `<ul class="divide-y divide-line">${complaints.map((c) => `
          <li class="py-2 flex justify-between gap-3">
            <div><p class="font-semibold">${esc(c.complaint_number)}</p>
              <p class="text-sm text-steel">${esc(label("category", c.category))}: ${esc(c.description)}</p></div>
            <div class="text-right">${badge("complaint", c.status)}</div>
          </li>`).join("")}</ul>
          <a href="#/complaints" class="inline-block mt-3 text-petrol font-semibold hover:underline">Kelola di halaman komplain</a>`
          : `<p class="text-steel">Belum ada komplain untuk pesanan ini.</p>`}
      </div>`)}
    </div>

    ${nextSteps.length ? `
      <details class="mt-6 border border-dashed border-steel/50 rounded-md bg-white">
        <summary class="cursor-pointer px-5 py-3 font-semibold">Simulasi modul lain (untuk demo)</summary>
        <div class="px-5 pb-5">
          <p class="text-sm text-steel mb-3">Di sistem asli, langkah ini dilakukan oleh aplikasi SCM atau Keuangan dengan memanggil
            <code>PATCH /v1/sales-orders/${o.id}/status</code> beserta header X-API-Key. Tombol ini mengirim permintaan yang sama.</p>
          <div class="flex flex-wrap gap-2">
            ${nextSteps.map(([status, module]) => `
              <button class="btn btn-secondary" data-sim="${status}" data-module="${module}">
                ${status === "PAID" ? "Keuangan: kirim pembayaran lunas" : `SCM: ubah ke ${esc(label("order", status))}`}
              </button>`).join("")}
          </div>
          ${o.status === "READY_TO_SHIP" ? `<p class="text-sm text-steel mt-3">Saat status menjadi Dikirim, CRM otomatis meminta Keuangan menerbitkan invoice.</p>` : ""}
        </div>
      </details>` : ""}
  `);

  const confirmBtn = app.querySelector("#confirm");
  if (confirmBtn) confirmBtn.addEventListener("click", async () => {
    const ok = await confirmAction({
      title: "Konfirmasi pesanan?",
      message: `Keuangan akan mengecek sisa limit kredit ${esc(o.customer_name)} untuk pesanan ${rupiah(o.total_amount)}. Jika lolos, perintah produksi dikirim ke SCM (setelah DP, bila wajib).`,
      confirmText: "Konfirmasi pesanan",
    });
    if (!ok) return;
    confirmBtn.disabled = true;
    const result = await runAction(() => api.post(`/sales-orders/${id}/confirm`));
    if (result) {
      if (result.dp_pending) {
        toast(`Pesanan dikonfirmasi. Belum dikirim ke SCM: catat DP ${rupiah(result.dp_amount_required)} dulu`, "warn");
      } else {
        toast(result.sync_status === "PENDING"
          ? "Pesanan dikonfirmasi, tetapi perintah produksi belum terkirim ke SCM"
          : "Pesanan dikonfirmasi dan perintah produksi terkirim ke SCM",
        result.sync_status === "PENDING" ? "warn" : "ok");
      }
    }
    reload();
  });

  const retry = app.querySelector("#retry");
  if (retry) retry.addEventListener("click", async () => {
    retry.disabled = true;
    const result = await runAction(() => api.post(`/sales-orders/${id}/retry-sync`));
    if (result) {
      toast(result.sync_status === "SYNCED" ? "Data berhasil dikirim ulang" : "Masih gagal terkirim. Coba lagi nanti",
        result.sync_status === "SYNCED" ? "ok" : "warn");
    }
    reload();
  });

  const syncScm = app.querySelector("#sync-scm");
  if (syncScm) syncScm.addEventListener("click", async () => {
    syncScm.disabled = true;
    const result = await runAction(() => api.post(`/sales-orders/${id}/sync-scm`));
    if (result) {
      toast(result.status === o.status ? "Status di SCM belum berubah" : `Status diperbarui dari SCM: ${label("order", result.status)}`,
        result.status === o.status ? "warn" : "ok");
    }
    reload();
  });

  const advanceBtn = app.querySelector("#advance");
  if (advanceBtn) advanceBtn.addEventListener("click", () => {
    openForm({
      title: `Catat DP untuk ${o.order_number}`,
      submitText: "Catat DP",
      body: o.dp_required
        ? field("Nilai DP (Rp)", `<input class="field" name="amount" type="number" data-type="number" value="${o.dp_amount_required}" readonly>`,
          "Otomatis 30% dari total pesanan sebelum PPN. Isi setelah pembayaran DP diterima.")
        : field("Nilai DP (Rp)", `<input class="field" name="amount" type="number" min="1" max="${o.total_amount}" step="1000" data-type="number" required>`,
          `Pesanan ini tidak wajib DP. Maksimal ${rupiah(o.total_amount)}. Satu pesanan satu DP.`),
      onSubmit: async (v) => {
        if (!v.amount || v.amount < 1) throw new Error("Isi nilai DP");
        const result = await api.post(`/sales-orders/${id}/advance`, { amount: v.amount });
        toast(result.sync_status === "PENDING" ? "DP tersimpan, tetapi belum terkirim ke Keuangan" : "DP dicatat di Keuangan",
          result.sync_status === "PENDING" ? "warn" : "ok");
        reload();
      },
    });
  });

  app.querySelector("#complaint").addEventListener("click", () => openComplaintForm(o, reload));

  on(app, '[data-sim="PAID"]', async (btn) => {
    if (!o.invoice_number) { toast("Invoice belum terbit. Gunakan Kirim ulang dulu", "warn"); return; }
    btn.disabled = true;
    const body = { status: "PAID", sales_order_id: o.order_number, outstanding_minor: 0 };
    if (o.outstanding_amount != null) body.paid_minor = o.outstanding_amount;
    await runAction(() => api.post(`/invoices/${o.invoice_number}/payment-callback`, body,
      { "X-API-Key": keys.FINANCE }), "Pembayaran lunas diterima, pesanan selesai");
    reload();
  });

  on(app, '[data-sim]:not([data-sim="PAID"])', (btn) => {
    const status = btn.dataset.sim;
    const module = btn.dataset.module;
    openForm({
      title: `Simulasi ${module === "SCM" ? "SCM" : "Keuangan"}: ${label("order", status)}`,
      submitText: "Kirim perubahan status",
      body: field("Catatan (opsional)", `<input class="field" name="note" placeholder="${status === "SHIPPED" ? "Misal: dikirim via ekspedisi" : status === "COMPLETED" ? "Misal: pembayaran diterima" : ""}">`),
      onSubmit: async (v) => {
        const result = await api.patch(`/sales-orders/${id}/status`, { status, note: v.note },
          { "X-API-Key": keys[module] });
        if (status === "SHIPPED") {
          toast(result.invoice_id ? `Dikirim. Invoice ${result.invoice_id} terbit otomatis`
            : "Dikirim, tetapi invoice belum terbit. Gunakan Kirim ulang", result.invoice_id ? "ok" : "warn");
        } else {
          toast(`Status diubah ke ${label("order", status)}`);
        }
        reload();
      },
    });
  });
}

export function openComplaintForm(order, onSaved) {
  openForm({
    title: `Catat komplain untuk ${order.order_number}`,
    submitText: "Simpan komplain",
    body: `
      <div class="grid sm:grid-cols-2 gap-4">
        ${field("Kategori", `<select class="field" name="category">${options("category", "QUALITY")}</select>`, "Komplain kualitas otomatis diteruskan ke SCM.")}
        ${field("Prioritas", `<select class="field" name="priority">${options("priority", "MEDIUM")}</select>`)}
      </div>
      ${field("Nomor lot", `<input class="field" name="lot_no" maxlength="50" placeholder="Misal: LOT-2026-11-014">`, "Wajib untuk komplain kualitas.")}
      ${field("Keluhan pelanggan", `<textarea class="field" name="description" rows="3" required></textarea>`)}`,
    onSubmit: async (v) => {
      if (!v.description || v.description.length < 5) throw new Error("Tuliskan keluhan minimal 5 karakter");
      if (v.category === "QUALITY" && !v.lot_no) throw new Error("Nomor lot wajib untuk komplain kualitas");
      const body = { sales_order_id: order.id, ...v };
      if (!body.lot_no) delete body.lot_no;
      const c = await api.post("/complaints", body);
      if (c.forward_error) toast(`Komplain ${c.complaint_number} tersimpan, tetapi belum terkirim ke SCM`, "warn");
      else if (c.forwarded_to_scm) toast(`Komplain ${c.complaint_number} tersimpan dan diteruskan ke SCM`);
      else toast(`Komplain ${c.complaint_number} tersimpan`);
      onSaved();
    },
  });
}
