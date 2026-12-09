import { api } from "../api.js";
import { getDemoKeys } from "../config.js";
import {
  avatar, backLink, badge, confirmAction, emptyRow, esc, field, fmtDate, fmtDateTime, icon, infoRow,
  kpiCard, label, mount, on, openForm, options, pageHeader, panel, rupiah, rupiahCompact, runAction,
  toast,
} from "../ui.js";

const FLOW = [
  { status: "DRAFT", owner: "CRM" },
  { status: "CONFIRMED", owner: "CRM" },
  { status: "IN_PRODUCTION", owner: "SCM" },
  { status: "READY_TO_SHIP", owner: "SCM" },
  { status: "SHIPPED", owner: "SCM" },
  { status: "COMPLETED", owner: "Keuangan" },
];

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
    ${pageHeader("Sales Order", "Pesanan resmi dari quotation disetujui — terhubung ke SCM (produksi) & Keuangan (DP & invoice).",
      `<a class="btn btn-secondary" href="#/quotations">${icon("quotations", "w-4 h-4")} Ke Quotation</a>`)}

    <div id="kpi-row" class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5"></div>

    <div class="surface-card p-3.5 mb-5">
      <form id="filters" class="flex flex-wrap items-center gap-2.5">
        <select class="field w-auto" name="status">${options("order", "", { blank: "Semua status" })}</select>
        <select class="field w-auto" name="sync_status">${options("sync", "", { blank: "Semua sinkronisasi" })}</select>
      </form>
    </div>

    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Nomor</th><th>Pelanggan</th><th>Sales</th><th class="num">Total</th><th>Status</th><th>Sinkronisasi</th><th>Dibuat</th></tr></thead>
      <tbody id="rows"><tr><td colspan="7" class="text-center text-steel py-10">Memuat…</td></tr></tbody>
    </table></div>`, "overflow-hidden")}
  `);

  const form = app.querySelector("#filters");
  const kpiRow = app.querySelector("#kpi-row");
  const rows = app.querySelector("#rows");

  function renderKpis(list) {
    const totalVal = list.filter((o) => o.status !== "CANCELLED").reduce((s, o) => s + (o.total_amount || 0), 0);
    const active = list.filter((o) => !["COMPLETED", "CANCELLED"].includes(o.status)).length;
    const completed = list.filter((o) => o.status === "COMPLETED").length;
    const pendingSync = list.filter((o) => ["PENDING", "PENDING_APPROVAL"].includes(o.sync_status)).length;

    kpiRow.innerHTML = `
      ${kpiCard({ title: "Total Pesanan", value: list.length, note: `${completed} selesai lunas`, iconName: "orders", tone: "teal" })}
      ${kpiCard({ title: "Nilai Pesanan", value: rupiahCompact(totalVal), note: rupiah(totalVal), iconName: "wallet", tone: "emerald" })}
      ${kpiCard({ title: "Sedang Berjalan", value: active, note: "Menunggu produksi / kirim / bayar", iconName: "truck", tone: "indigo" })}
      ${kpiCard({ title: "Belum Sinkron", value: pendingSync, note: pendingSync ? "Perlu kirim ulang ke partner" : "Semua data tersinkron", iconName: "refresh", tone: pendingSync ? "amber" : "emerald" })}
    `;
  }

  async function load() {
    try {
      const list = await api.get("/sales-orders", Object.fromEntries(new FormData(form)));
      renderKpis(list);
      rows.innerHTML = list.length ? list.map((o) => `
        <tr class="clickable" data-id="${o.id}" tabindex="0">
          <td><span class="font-mono font-bold text-petrol-dark bg-petrol-light/70 px-2.5 py-1 rounded-lg text-xs">${esc(o.order_number)}</span></td>
          <td>
            <div class="flex items-center gap-2.5">
              ${avatar(o.customer_name || "C", "sm", `cust-${o.customer_id}`)}
              <span class="font-semibold text-ink">${esc(o.customer_name)}</span>
            </div>
          </td>
          <td class="text-sm text-steel">${esc(o.sales_name || `#${o.sales_id}`)}</td>
          <td class="num font-display font-bold text-ink">${rupiah(o.total_amount)}</td>
          <td>${badge("order", o.status)}</td>
          <td>${badge("sync", o.sync_status)}</td>
          <td class="whitespace-nowrap text-sm text-steel">${fmtDate(o.created_at)}</td>
        </tr>`).join("") : emptyRow(7, "Belum ada sales order dengan filter ini.");
    } catch (err) {
      rows.innerHTML = emptyRow(7, `<span class="text-rose-600">${esc(err.message)}</span>`);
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
  if (order.status === "CANCELLED") {
    return `
      <div class="rounded-xl bg-rose-50 border border-rose-200 px-4 py-3.5 text-rose-800 flex items-center gap-3">
        <span class="w-9 h-9 rounded-xl bg-rose-100 text-rose-600 flex items-center justify-center shrink-0">${icon("x", "w-5 h-5")}</span>
        <div>
          <p class="font-display font-bold">Pesanan Dibatalkan</p>
          <p class="text-xs text-rose-700 mt-0.5">Pesanan ini dibatalkan oleh CRM pada tahap aman sebelum produksi/invoice.</p>
        </div>
      </div>`;
  }
  const reached = new Set(order.status_history.map((h) => h.to_status));
  const currentIndex = FLOW.findIndex((f) => f.status === order.status);
  return `
    <ol class="track" aria-label="Alur status pesanan">
      ${FLOW.map((step, i) => {
        let state = "";
        let dotContent = String(i + 1);
        if (i < currentIndex) {
          state = reached.has(step.status) ? "done" : "done skipped";
          dotContent = icon("check", "w-3.5 h-3.5");
        } else if (i === currentIndex) {
          state = "current";
          dotContent = order.status === "COMPLETED" ? icon("check", "w-3.5 h-3.5") : String(i + 1);
        }
        const when = order.status_history.find((h) => h.to_status === step.status);
        return `
          <li class="track-stop ${state}" ${i === currentIndex ? 'aria-current="step"' : ""}>
            <span class="track-dot">${dotContent}</span>
            <p class="font-display font-bold text-sm leading-tight ${i > currentIndex ? "text-slate-400" : "text-ink"}">${esc(label("order", step.status))}</p>
            <p class="track-owner">${i < currentIndex && !reached.has(step.status) ? "Dilewati (stok ada)" : `Oleh ${step.owner}`}</p>
            ${when ? `<p class="text-[11px] text-slate-400 mt-0.5">${fmtDateTime(when.changed_at)}</p>` : ""}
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
  const canAdvance = ["CONFIRMED", "IN_PRODUCTION", "READY_TO_SHIP"].includes(o.status) && !(o.advance_amount > 0);

  const moduleDot = { CRM: "bg-teal-500", SCM: "bg-indigo-500", FINANCE: "bg-emerald-500", HRM: "bg-sky-500" };

  const app = mount(container, `
    ${backLink("#/sales-orders", "Kembali ke daftar sales order")}

    <section class="surface-card p-5 md:p-6 mb-6">
      <div class="flex flex-col lg:flex-row lg:items-center justify-between gap-4 mb-6">
        <div>
          <div class="flex flex-wrap items-center gap-2.5">
            <h1 class="font-display text-2xl font-extrabold text-ink font-mono">${esc(o.order_number)}</h1>
            ${badge("order", o.status)}
            ${badge("sync", o.sync_status)}
          </div>
          <p class="text-sm text-steel mt-1">
            Pelanggan: <a class="text-petrol font-semibold hover:underline" href="#/customers/${o.customer_id}">${esc(o.customer_name)}</a>
            • Sales: <span class="font-medium text-ink">${esc(o.sales_name || `#${o.sales_id}`)}</span>
          </p>
        </div>
        <div class="flex flex-wrap gap-2">
          ${o.status === "DRAFT" ? `<button class="btn btn-primary" id="confirm">${icon("check", "w-4 h-4")} Konfirmasi pesanan</button>` : ""}
          ${o.production_request_id && ["CONFIRMED", "IN_PRODUCTION", "READY_TO_SHIP"].includes(o.status)
            ? `<button class="btn btn-secondary" id="sync-scm">${icon("refresh", "w-4 h-4")} Baca status SCM</button>` : ""}
          ${canAdvance ? `<button class="btn btn-secondary" id="advance">${icon("wallet", "w-4 h-4")} Catat DP</button>` : ""}
          <button class="btn btn-secondary" id="complaint">${icon("complaints", "w-4 h-4")} Catat komplain</button>
        </div>
      </div>

      <div class="pt-4 border-t border-slate-100">${statusTrack(o)}</div>
    </section>

    ${o.sync_status === "PENDING" ? `
      <div class="mb-6 rounded-2xl border border-amber-300 bg-amber-50 p-4 md:p-5 flex flex-col sm:flex-row sm:items-center gap-4 justify-between shadow-sm">
        <div class="flex items-start gap-3">
          <span class="w-10 h-10 rounded-xl bg-amber-100 text-amber-700 flex items-center justify-center shrink-0">${icon("complaints", "w-5 h-5")}</span>
          <div>
            <p class="font-display font-bold text-amber-900">Data belum terkirim ke modul lain</p>
            <p class="text-sm text-amber-800 mt-0.5">${esc(o.sync_error || "Ada pengiriman yang gagal.")}</p>
          </div>
        </div>
        <button class="btn btn-primary shrink-0" id="retry">${icon("refresh", "w-4 h-4")} Kirim ulang</button>
      </div>` : ""}

    ${o.sync_status === "PENDING_APPROVAL" ? `
      <div class="mb-6 rounded-2xl border border-amber-300 bg-amber-50 p-4 md:p-5 shadow-sm">
        <p class="font-display font-bold text-amber-900">Menunggu approval Keuangan</p>
        <p class="text-sm text-amber-800 mt-0.5">${esc(o.sync_error || "Permintaan sedang menunggu keputusan approval di Keuangan. Halaman ini diperbarui otomatis setelah diputuskan.")}</p>
      </div>` : ""}

    ${o.dp_pending && o.status === "CONFIRMED" ? `
      <div class="mb-6 rounded-2xl border border-amber-300 bg-gradient-to-r from-amber-50 to-orange-50/70 p-4 md:p-5 flex flex-col sm:flex-row sm:items-center gap-4 justify-between shadow-sm">
        <div class="flex items-start gap-3">
          <span class="w-10 h-10 rounded-xl bg-amber-100 text-amber-700 flex items-center justify-center shrink-0">${icon("wallet", "w-5 h-5")}</span>
          <div>
            <p class="font-display font-bold text-amber-900">Menunggu DP 30% sebelum produksi dimulai</p>
            <p class="text-sm text-amber-800 mt-0.5">DP wajib <strong>${rupiah(o.dp_amount_required)}</strong> (30% sebelum PPN) untuk pelanggan baru atau pesanan &gt; Rp50 juta. Perintah produksi otomatis dikirim ke SCM setelah DP tercatat di Keuangan.</p>
          </div>
        </div>
        ${canAdvance ? `<button class="btn btn-primary shrink-0" data-open-advance>${icon("wallet", "w-4 h-4")} Catat DP sekarang</button>` : ""}
      </div>` : ""}

    ${o.status === "DRAFT" ? `
      <div class="mb-6 rounded-xl bg-sky-50 border border-sky-200 px-4 py-3 text-sm text-sky-900 flex items-center gap-2.5">
        ${icon("info", "w-4 h-4 text-sky-600")}
        <span>Konfirmasi pesanan akan meminta <strong>Keuangan</strong> mengecek sisa limit kredit pelanggan, lalu mengirim perintah produksi ke <strong>SCM</strong> (setelah DP jika wajib).</span>
      </div>` : ""}

    <!-- 3 Kartu Ringkasan Finansial -->
    <div class="grid sm:grid-cols-3 gap-4 mb-6">
      ${kpiCard({
        title: "Nilai Pesanan (Sebelum PPN)",
        value: rupiah(o.total_amount),
        note: `Termin ${o.payment_term_days} hari`,
        iconName: "orders",
        tone: "teal",
      })}
      ${kpiCard({
        title: "Total Invoice (+PPN 11%)",
        value: o.invoice_total == null ? "-" : rupiah(o.invoice_total),
        note: o.invoice_number ? `${o.invoice_number} • Jatuh tempo ${o.invoice_due_date || "-"}` : "Terbit otomatis saat status Dikirim",
        iconName: "quotations",
        tone: o.invoice_number ? "indigo" : "amber",
      })}
      ${kpiCard({
        title: o.outstanding_amount != null ? "Sisa Tagihan" : "DP Tercatat",
        value: o.outstanding_amount != null ? rupiah(o.outstanding_amount) : (o.advance_amount > 0 ? rupiah(o.advance_amount) : "Rp0"),
        note: o.payment_status
          ? `Status bayar: ${o.payment_status}`
          : (o.advance_amount > 0 ? `Ref: ${o.advance_reference || "belum terkirim"}` : (o.dp_required ? `Wajib DP ${rupiah(o.dp_amount_required)}` : "Tidak wajib DP")),
        iconName: "wallet",
        tone: o.payment_status === "PAID" ? "emerald" : (o.dp_pending ? "amber" : "violet"),
      })}
    </div>

    <div class="grid lg:grid-cols-3 gap-6">
      ${panel(`<div class="p-5 md:p-6">
        <h2 class="font-display text-lg font-bold text-ink mb-3">Detail Integrasi</h2>
        <dl>
          ${infoRow("Dari quotation", `<a class="text-petrol font-semibold hover:underline" href="#/quotations/${o.quotation_id}">Lihat quotation →</a>`)}
          ${infoRow("Tanggal dibutuhkan", esc(o.required_date || "-"))}
          ${infoRow("Ref. SCM", esc(o.production_request_id || "-"))}
          ${infoRow("Status di SCM", esc(o.production_status || "-"))}
          ${infoRow("No. pengiriman", esc(o.shipment_no || "-"))}
          ${infoRow("No. invoice", esc(o.invoice_number || o.invoice_id || "-"))}
          ${infoRow("Status bayar", esc(o.payment_status || "-"))}
          ${infoRow("DP diterima", o.advance_amount > 0
            ? `${rupiah(o.advance_amount)} <span class="text-xs text-steel">(${esc(o.advance_reference || "pending")})</span>` : "-")}
          ${infoRow("Dikonfirmasi", fmtDateTime(o.confirmed_at))}
          ${infoRow("Lunas", fmtDateTime(o.completed_at))}
        </dl>
      </div>`)}

      ${panel(`<div class="p-5 md:p-6">
        <h2 class="font-display text-lg font-bold text-ink mb-3">Barang Dipesan</h2>
        <div class="overflow-x-auto"><table class="data-table">
          <thead><tr><th>Produk</th><th class="num">Harga</th><th class="num">Jumlah</th><th class="num">Diskon</th><th class="num">Subtotal</th></tr></thead>
          <tbody>${o.items.map((i) => `
            <tr>
              <td class="font-semibold text-ink">${esc(i.product_name)}</td>
              <td class="num text-steel">${rupiah(i.unit_price)}</td>
              <td class="num font-semibold">${i.quantity}</td>
              <td class="num">${i.discount_percent}%</td>
              <td class="num font-display font-bold text-ink">${rupiah(i.line_total)}</td>
            </tr>`).join("")}
          </tbody>
          <tfoot><tr class="bg-slate-50/90"><td colspan="4" class="px-4 py-3 font-display font-bold text-ink">Total Pesanan</td>
            <td class="num px-4 py-3 font-display text-lg font-extrabold text-petrol-dark">${rupiah(o.total_amount)}</td></tr></tfoot>
        </table></div>
      </div>`, "lg:col-span-2")}
    </div>

    <div class="grid lg:grid-cols-2 gap-6 mt-6">
      ${panel(`<div class="p-5 md:p-6">
        <h2 class="font-display text-lg font-bold text-ink mb-4">Riwayat Status (Jejak Audit)</h2>
        <ol class="relative border-l-2 border-slate-200 ml-2.5 space-y-4">
          ${[...o.status_history].reverse().map((h) => `
            <li class="pl-5 relative">
              <span class="absolute -left-[7px] top-1.5 w-3 h-3 rounded-full ring-4 ring-white ${moduleDot[h.changed_by] || "bg-slate-400"}"></span>
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-semibold text-sm text-ink">${esc(label("order", h.to_status))}</span>
                ${badge("module", h.changed_by)}
              </div>
              <p class="text-xs text-steel mt-0.5">${fmtDateTime(h.changed_at)}</p>
              ${h.note ? `<p class="text-xs text-slate-600 mt-1 bg-slate-50 rounded-lg px-2.5 py-1.5 border border-slate-100">${esc(h.note)}</p>` : ""}
            </li>`).join("")}
        </ol>
      </div>`)}

      ${panel(`<div class="p-5 md:p-6">
        <div class="flex items-center justify-between mb-4">
          <h2 class="font-display text-lg font-bold text-ink">Komplain Pesanan Ini</h2>
          <span class="text-xs font-semibold text-steel">${complaints.length} komplain</span>
        </div>
        ${complaints.length ? `<div class="space-y-3">${complaints.map((c) => `
          <div class="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 flex justify-between gap-3">
            <div class="min-w-0">
              <p class="font-mono font-bold text-sm text-ink">${esc(c.complaint_number)}</p>
              <p class="text-xs text-steel mt-0.5">${esc(label("category", c.category))}: ${esc(c.description)}</p>
            </div>
            <div class="shrink-0">${badge("complaint", c.status)}</div>
          </div>`).join("")}</div>
          <a href="#/complaints" class="inline-flex items-center gap-1 mt-4 text-sm text-petrol font-semibold hover:underline">Kelola di halaman komplain ${icon("arrowRight", "w-4 h-4")}</a>`
          : `<div class="py-8 text-center text-steel">
              <span class="w-10 h-10 rounded-full bg-emerald-50 text-emerald-500 inline-flex items-center justify-center mb-2">${icon("checkCircle", "w-5 h-5")}</span>
              <p class="text-sm">Belum ada komplain untuk pesanan ini.</p>
            </div>`}
      </div>`)}
    </div>

    ${nextSteps.length ? `
      <details class="mt-6 rounded-2xl border-2 border-dashed border-petrol/35 bg-gradient-to-r from-petrol-light/40 to-indigo-50/40 overflow-hidden" open>
        <summary class="cursor-pointer px-5 py-3.5 font-display font-bold text-sm text-petrol-dark flex items-center gap-2 select-none">
          ${icon("sparkles", "w-4 h-4 text-petrol")}
          <span>Panel Simulasi Modul Lain (Mode Demo / Latihan)</span>
        </summary>
        <div class="px-5 pb-5 pt-1">
          <p class="text-xs text-slate-600 mb-3 leading-relaxed">Di sistem asli, langkah ini dilakukan oleh aplikasi <strong>${o.status === "SHIPPED" ? "Keuangan" : "SCM"}</strong> dengan memanggil
            <code class="px-1.5 py-0.5 rounded bg-white border border-slate-200 text-petrol-dark font-mono">${o.status === "SHIPPED"
              ? `POST /api/v1/external/invoices/${esc(o.invoice_number || "{invoice_no}")}/payment-callback`
              : `PATCH /v1/sales-orders/${o.id}/status`}</code> beserta header <code class="px-1.5 py-0.5 rounded bg-white border border-slate-200 font-mono">X-API-Key</code>.</p>
          <div class="flex flex-wrap gap-2">
            ${nextSteps.map(([status, module]) => `
              <button class="btn ${status === "PAID" ? "btn-primary" : "btn-secondary"}" data-sim="${status}" data-module="${module}">
                ${status === "PAID"
                  ? `${icon("wallet", "w-4 h-4")} Keuangan: kirim pembayaran lunas`
                  : `${icon("truck", "w-4 h-4")} SCM: ubah ke ${esc(label("order", status))}`}
              </button>`).join("")}
          </div>
          ${o.status === "READY_TO_SHIP" ? `<p class="text-xs text-steel mt-3">Saat status menjadi <strong>Dikirim</strong>, CRM otomatis meminta Keuangan menerbitkan invoice (+PPN 11%).</p>` : ""}
        </div>
      </details>` : ""}
  `);

  const openAdvanceModal = () => {
    openForm({
      title: `Catat DP untuk ${o.order_number}`,
      submitText: "Catat DP",
      body: o.dp_required
        ? field("Nilai DP (Rp)", `<input class="field" name="amount" type="number" data-type="number" value="${o.dp_amount_required}" readonly>`,
          "Otomatis 30% dari total pesanan sebelum PPN. Catat setelah pembayaran DP diterima.")
        : field("Nilai DP (Rp)", `<input class="field" name="amount" type="number" min="1" max="${o.total_amount}" step="1000" data-type="number" required>`,
          `Pesanan ini tidak wajib DP. Maksimal ${rupiah(o.total_amount)}. Satu pesanan satu DP.`),
      onSubmit: async (v) => {
        if (!v.amount || v.amount < 1) throw new Error("Isi nilai DP");
        const result = await api.post(`/sales-orders/${id}/advance`, { amount: v.amount });
        toast(result.sync_status === "PENDING_APPROVAL" || result.pending_approval ? "DP menunggu approval Keuangan"
          : result.sync_status === "PENDING" ? "DP tersimpan, tetapi belum terkirim ke Keuangan" : "DP dicatat di Keuangan",
          result.sync_status === "PENDING_APPROVAL" || result.pending_approval || result.sync_status === "PENDING" ? "warn" : "ok");
        reload();
      },
    });
  };

  const confirmBtn = app.querySelector("#confirm");
  if (confirmBtn) confirmBtn.addEventListener("click", async () => {
    const ok = await confirmAction({
      title: "Konfirmasi pesanan?",
      message: `Keuangan akan mengecek sisa limit kredit <strong>${esc(o.customer_name)}</strong> untuk pesanan <strong>${rupiah(o.total_amount)}</strong>. Jika lolos, perintah produksi dikirim ke SCM (setelah DP, bila wajib).`,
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
  if (advanceBtn) advanceBtn.addEventListener("click", openAdvanceModal);
  on(app, "[data-open-advance]", openAdvanceModal);

  app.querySelector("#complaint").addEventListener("click", () => openComplaintForm(o, reload));

  on(app, '[data-sim="PAID"]', async (btn) => {
    if (!o.invoice_number) { toast("Invoice belum terbit. Gunakan Kirim ulang dulu", "warn"); return; }
    btn.disabled = true;
    const body = { status: "PAID", sales_order_id: o.order_number, outstanding_minor: 0 };
    if (o.outstanding_amount != null) body.paid_minor = o.outstanding_amount;
    await runAction(() => api.postRoot(`/api/v1/external/invoices/${encodeURIComponent(o.invoice_number)}/payment-callback`, body,
      { "X-API-Key": keys.FINANCE }), "Pembayaran lunas diterima, pesanan selesai");
    reload();
  });

  on(app, '[data-sim]:not([data-sim="PAID"])', (btn) => {
    const status = btn.dataset.sim;
    const module = btn.dataset.module;
    openForm({
      title: `Simulasi ${module === "SCM" ? "SCM" : "Keuangan"}: ${label("order", status)}`,
      submitText: "Kirim perubahan status",
      body: field("Catatan (opsional)", `<input class="field" name="note" placeholder="${status === "SHIPPED" ? "Misal: dikirim via ekspedisi" : ""}">`),
      onSubmit: async (v) => {
        const result = await api.patch(`/sales-orders/${id}/status`, { status, note: v.note },
          { "X-API-Key": keys[module] });
        if (status === "SHIPPED") {
          toast(result.sync_status === "PENDING_APPROVAL" ? "Dikirim. Invoice menunggu approval Keuangan"
            : result.invoice_id ? `Dikirim. Invoice ${result.invoice_id} terbit otomatis`
            : "Dikirim, tetapi invoice belum terbit. Gunakan Kirim ulang", result.invoice_id && result.sync_status !== "PENDING_APPROVAL" ? "ok" : "warn");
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
