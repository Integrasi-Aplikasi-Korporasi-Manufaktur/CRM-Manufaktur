import { api } from "../api.js";
import {
  avatar, backLink, badge, confirmAction, emptyRow, esc, field, fmtDate, hashParams, icon, infoRow,
  kpiCard, mount, on, openForm, pageHeader, panel, rupiah, rupiahCompact, runAction, toast,
} from "../ui.js";

const QUOTE_TABS = [
  ["", "Semua"],
  ["DRAFT", "Draft"],
  ["SENT", "Terkirim"],
  ["APPROVED", "Disetujui"],
  ["REJECTED", "Ditolak"],
];

// ---------------------------------------------------------------------------
// Daftar quotation
// ---------------------------------------------------------------------------
export async function renderQuotations(container) {
  let activeStatus = "";
  let allList = [];

  const app = mount(container, `
    ${pageHeader("Quotation", "Penawaran harga produk filter dengan harga SCM dan diskon otomatis Keuangan.",
      `<a class="btn btn-primary" href="#/quotations/new">${icon("plus", "w-4 h-4")} Buat quotation</a>`)}

    <div id="kpi-row" class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5"></div>
    <div id="status-tabs" class="flex flex-wrap gap-2 mb-4"></div>

    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Nomor</th><th>Pelanggan</th><th>Sales</th><th class="num">Total</th><th>Status</th><th>Berlaku Sampai</th></tr></thead>
      <tbody id="rows"><tr><td colspan="6" class="text-center text-steel py-10">Memuat…</td></tr></tbody>
    </table></div>`, "overflow-hidden")}
  `);

  const kpiRow = app.querySelector("#kpi-row");
  const tabsEl = app.querySelector("#status-tabs");
  const rows = app.querySelector("#rows");

  function renderKpis(list) {
    const approved = list.filter((q) => q.status === "APPROVED");
    const approvedTotal = approved.reduce((s, q) => s + (q.total || 0), 0);
    const sent = list.filter((q) => q.status === "SENT").length;
    const draft = list.filter((q) => q.status === "DRAFT").length;

    kpiRow.innerHTML = `
      ${kpiCard({ title: "Total Quotation", value: list.length, note: `${draft} masih draft`, iconName: "quotations", tone: "teal" })}
      ${kpiCard({ title: "Nilai Disetujui", value: rupiahCompact(approvedTotal), note: `${approved.length} quotation approved`, iconName: "checkCircle", tone: "emerald" })}
      ${kpiCard({ title: "Menunggu Respon", value: sent, note: "Sudah dikirim ke pelanggan", iconName: "mail", tone: "indigo" })}
      ${kpiCard({ title: "Ditolak", value: list.filter((q) => q.status === "REJECTED").length, note: "Riwayat penawaran ditolak", iconName: "x", tone: "rose" })}
    `;
  }

  function renderTabs(list) {
    const counts = { "": list.length, DRAFT: 0, SENT: 0, APPROVED: 0, REJECTED: 0 };
    list.forEach((q) => { if (counts[q.status] !== undefined) counts[q.status]++; });
    tabsEl.innerHTML = QUOTE_TABS.map(([key, text]) => `
      <button type="button" class="pill-tab ${activeStatus === key ? "active" : ""}" data-status="${key}">
        <span>${text}</span><span class="pill-count">${counts[key]}</span>
      </button>`).join("");
  }

  function renderRows() {
    const filtered = activeStatus ? allList.filter((q) => q.status === activeStatus) : allList;
    rows.innerHTML = filtered.length ? filtered.map((q) => `
      <tr class="clickable" data-id="${q.id}" tabindex="0">
        <td><span class="font-mono font-bold text-petrol-dark bg-petrol-light/70 px-2.5 py-1 rounded-lg text-xs">${esc(q.quotation_number)}</span></td>
        <td>
          <div class="flex items-center gap-2.5">
            ${avatar(q.customer_name || "C", "sm", `cust-${q.customer_id}`)}
            <span class="font-semibold text-ink">${esc(q.customer_name)}</span>
          </div>
        </td>
        <td class="text-sm text-steel">${esc(q.sales_name || `#${q.sales_id}`)}</td>
        <td class="num font-display font-bold text-ink">${rupiah(q.total)}</td>
        <td>${badge("quotation", q.status)}</td>
        <td class="text-sm text-steel whitespace-nowrap">${fmtDate(q.valid_until)}</td>
      </tr>`).join("") : emptyRow(6, "Belum ada quotation dengan status ini.");
  }

  try {
    allList = await api.get("/quotations");
    renderKpis(allList);
    renderTabs(allList);
    renderRows();
  } catch (err) {
    rows.innerHTML = emptyRow(6, `<span class="text-rose-600">${esc(err.message)}</span>`);
  }

  on(tabsEl, "[data-status]", (btn) => {
    activeStatus = btn.dataset.status;
    renderTabs(allList);
    renderRows();
  });
  on(rows, "tr[data-id]", (tr) => { location.hash = `#/quotations/${tr.dataset.id}`; });
  rows.addEventListener("keydown", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (tr && e.key === "Enter") location.hash = `#/quotations/${tr.dataset.id}`;
  });
}

// ---------------------------------------------------------------------------
// Form buat / ubah quotation
// ---------------------------------------------------------------------------
export async function renderQuotationForm(container, editId = null) {
  const params = hashParams();
  const [customers, sales, products, leads, existing] = await Promise.all([
    api.get("/customers", { is_active: true }),
    api.get("/sales-staff"),
    api.get("/products", { is_active: true }),
    api.get("/leads"),
    editId ? api.get(`/quotations/${editId}`) : Promise.resolve(null),
  ]);
  if (existing && existing.status !== "DRAFT") {
    location.hash = `#/quotations/${editId}`;
    toast("Quotation hanya bisa diubah saat masih Draft", "error");
    return;
  }

  const productById = Object.fromEntries(products.map((p) => [p.id, p]));
  const initialItems = existing
    ? existing.items.map((i) => ({ product_id: i.product_id, quantity: i.quantity }))
    : [{ product_id: "", quantity: 1 }];
  const customerId = existing ? existing.customer_id : Number(params.customer_id) || "";
  const leadId = existing ? existing.lead_id : Number(params.lead_id) || "";
  const salesId = existing ? existing.sales_id : (leads.find((l) => l.id === leadId) || {}).sales_id;

  const productOptions = (selected) => `<option value="">Pilih produk dari SCM…</option>` + products.map((p) =>
    `<option value="${p.id}" ${String(selected) === String(p.id) ? "selected" : ""}>${esc(p.name)} (${esc(p.sku || "")})</option>`).join("");

  const itemRow = (item) => `
    <tr class="item-row">
      <td class="min-w-[15rem]">
        <select class="field" name="product_id">${productOptions(item.product_id)}</select>
        <div class="product-info mt-1.5 flex flex-wrap items-center gap-2 text-xs"></div>
      </td>
      <td class="w-28 align-top"><input class="field num" name="quantity" type="number" min="1" value="${esc(item.quantity)}"></td>
      <td class="num discount whitespace-nowrap font-semibold text-emerald-700 align-top pt-3">-</td>
      <td class="num line-total whitespace-nowrap font-display font-bold text-ink align-top pt-3">-</td>
      <td class="w-10 align-top pt-2">
        <button type="button" class="w-8 h-8 rounded-lg inline-flex items-center justify-center text-rose-500 hover:bg-rose-50 transition-colors" data-remove aria-label="Hapus baris">
          ${icon("x", "w-4 h-4")}
        </button>
      </td>
    </tr>`;

  const app = mount(container, `
    ${backLink(editId ? `#/quotations/${editId}` : "#/quotations", editId ? "Kembali ke detail quotation" : "Kembali ke daftar quotation")}
    ${pageHeader(existing ? `Ubah ${existing.quotation_number}` : "Buat Quotation Baru",
      "Harga & stok diambil langsung dari SCM dan diskon dihitung otomatis oleh Keuangan, lalu dikunci saat disimpan.")}

    <form id="q-form" novalidate>
      ${panel(`<div class="p-5 md:p-6">
        <h2 class="font-display text-base font-bold text-ink mb-4 flex items-center gap-2">
          <span class="w-6 h-6 rounded-lg bg-petrol-light text-petrol inline-flex items-center justify-center text-xs font-extrabold">1</span>
          Informasi Penawaran
        </h2>
        <div class="grid md:grid-cols-2 gap-4">
          ${field("Pelanggan", `<select class="field" name="customer_id" ${existing ? "disabled" : ""}>
            <option value="">Pilih pelanggan aktif</option>
            ${customers.map((c) => `<option value="${c.id}" ${customerId === c.id ? "selected" : ""}>${esc(c.code)} — ${esc(c.name)}</option>`).join("")}
          </select>`, existing ? "Pelanggan tidak bisa diganti setelah quotation dibuat." : "")}
          ${field("Sales penanggung jawab", `<select class="field" name="sales_id">
            <option value="">Pilih sales</option>
            ${sales.map((s) => `<option value="${s.id}" ${String(salesId) === String(s.id) ? "selected" : ""}>${esc(s.name)}</option>`).join("")}
          </select>`)}
          ${field("Lead terkait (opsional)", `<select class="field" name="lead_id" ${existing ? "disabled" : ""}>
            <option value="">Tanpa lead</option>
            ${leads.filter((l) => l.stage !== "LOST").map((l) => `<option value="${l.id}" ${leadId === l.id ? "selected" : ""}>${esc(l.company_name)}</option>`).join("")}
          </select>`)}
          ${field("Berlaku sampai", `<input class="field" type="date" name="valid_until" value="${esc(existing ? existing.valid_until || "" : "")}">`)}
          <div class="md:col-span-2">${field("Catatan", `<textarea class="field" name="notes" rows="2" placeholder="Syarat pengiriman, catatan khusus penawaran…">${esc(existing ? existing.notes : "")}</textarea>`)}</div>
        </div>
      </div>`, "mb-6")}

      ${panel(`<div class="p-5 md:p-6">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-4">
          <h2 class="font-display text-base font-bold text-ink flex items-center gap-2">
            <span class="w-6 h-6 rounded-lg bg-petrol-light text-petrol inline-flex items-center justify-center text-xs font-extrabold">2</span>
            Daftar Produk (Katalog SCM)
          </h2>
          <button type="button" class="btn btn-secondary btn-sm" id="add-item">${icon("plus", "w-3.5 h-3.5")} Tambah produk</button>
        </div>

        <div class="overflow-x-auto"><table class="data-table">
          <thead><tr><th>Produk</th><th class="num">Jumlah</th><th class="num">Diskon Otomatis</th><th class="num">Subtotal Baris</th><th></th></tr></thead>
          <tbody id="items">${initialItems.map(itemRow).join("")}</tbody>
        </table></div>

        <div class="mt-6 pt-5 border-t border-slate-100 grid md:grid-cols-2 gap-5 items-start">
          <div class="rounded-xl bg-slate-50 border border-slate-200/80 p-4 text-xs text-slate-600 flex items-start gap-2.5">
            <span class="text-petrol mt-0.5">${icon("sparkles", "w-4 h-4")}</span>
            <div>
              <p class="font-semibold text-ink">Perhitungan Diskon Otomatis</p>
              <p id="discount-note" class="mt-1 leading-relaxed">Pilih pelanggan dan produk untuk melihat diskon dari Keuangan.</p>
            </div>
          </div>

          <div class="rounded-xl bg-gradient-to-br from-teal-50/90 to-slate-50 border border-petrol/20 p-4 space-y-2">
            <div class="flex justify-between text-sm"><span class="text-steel">Subtotal</span><span class="num font-semibold text-ink" id="sum-subtotal">Rp0</span></div>
            <div class="flex justify-between text-sm"><span class="text-steel">Total Diskon</span><span class="num font-semibold text-emerald-700" id="sum-discount">Rp0</span></div>
            <div class="flex justify-between items-baseline border-t border-petrol/15 pt-2.5 mt-1">
              <span class="font-display font-bold text-ink">Total Penawaran</span>
              <span class="num font-display text-2xl font-extrabold text-petrol-dark" id="sum-total">Rp0</span>
            </div>
          </div>
        </div>
      </div>`)}

      <p id="form-error" class="hidden mt-4 text-rose-700 bg-rose-50 border border-rose-200 rounded-xl p-3.5 text-sm font-medium" role="alert"></p>
      <div class="flex justify-end gap-2 mt-6">
        <a class="btn btn-secondary" href="${editId ? `#/quotations/${editId}` : "#/quotations"}">Batal</a>
        <button class="btn btn-primary" type="submit">${icon("check", "w-4 h-4")} ${existing ? "Simpan perubahan" : "Simpan sebagai draft"}</button>
      </div>
    </form>
  `);

  const form = app.querySelector("#q-form");
  const itemsBody = app.querySelector("#items");

  const customerOf = () => (existing ? existing.customer_id : Number(form.customer_id.value) || 0);
  const readItems = () => [...itemsBody.querySelectorAll(".item-row")]
    .map((row) => ({
      row,
      product_id: row.querySelector('[name="product_id"]').value,
      quantity: Number(row.querySelector('[name="quantity"]').value),
    }))
    .filter((i) => i.product_id);

  let timer;
  let latest = 0;
  function recalc() {
    itemsBody.querySelectorAll(".item-row").forEach((row) => {
      const product = productById[row.querySelector('[name="product_id"]').value];
      const infoEl = row.querySelector(".product-info");
      if (product) {
        const stockBadge = product.stock === 0
          ? `<span class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 ring-1 ring-amber-200 font-semibold">Stok 0 • Akan diproduksi</span>`
          : `<span class="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200 font-semibold">Stok ${product.stock ?? "-"} ${esc(product.unit || "unit")}</span>`;
        infoEl.innerHTML = `<span class="font-semibold text-ink">${rupiah(product.price)}/${esc(product.unit || "unit")}</span>${stockBadge}`;
      } else {
        infoEl.innerHTML = "";
      }
      row.querySelector(".discount").textContent = "-";
      row.querySelector(".line-total").textContent = "-";
    });
    ["subtotal", "discount", "total"].forEach((k) => { app.querySelector(`#sum-${k}`).textContent = "-"; });
    clearTimeout(timer);
    const ticket = ++latest;
    timer = setTimeout(async () => {
      const note = app.querySelector("#discount-note");
      const items = readItems();
      if (!customerOf() || !items.length || items.some((i) => !(i.quantity > 0))) {
        note.textContent = "Pilih pelanggan dan produk untuk melihat diskon dari Keuangan.";
        return;
      }
      note.textContent = "Menghitung diskon…";
      try {
        const result = await api.post("/quotations/preview", {
          customer_id: customerOf(),
          items: items.map(({ product_id, quantity }) => ({ product_id, quantity })),
        });
        if (ticket !== latest) return;
        items.forEach((item) => {
          const line = result.items.find((i) => i.product_id === item.product_id);
          if (!line) return;
          item.row.querySelector(".discount").textContent = `${line.discount_percent}%`;
          item.row.querySelector(".line-total").textContent = rupiah(line.line_total);
        });
        app.querySelector("#sum-subtotal").textContent = rupiah(result.subtotal);
        app.querySelector("#sum-discount").textContent = result.discount_total > 0 ? `- ${rupiah(result.discount_total)}` : rupiah(0);
        app.querySelector("#sum-total").textContent = rupiah(result.total);
        note.textContent = {
          KEUANGAN: "Diskon dihitung langsung oleh modul Keuangan.",
          BELUM_TERSEDIA: "Fitur diskon Keuangan belum tersambung, jadi diskon 0%.",
          CONTOH_MOCK: "Mode tiruan: diskon memakai tier contoh (>=100 pcs: 5%, >=500 pcs: 10%).",
        }[result.discount_source] || "";
      } catch (err) {
        if (ticket === latest) note.textContent = `Diskon belum bisa dihitung: ${err.message}`;
      }
    }, 350);
  }

  itemsBody.addEventListener("input", recalc);
  itemsBody.addEventListener("change", recalc);
  form.customer_id.addEventListener("change", recalc);
  app.querySelector("#add-item").addEventListener("click", () => {
    itemsBody.insertAdjacentHTML("beforeend", itemRow({ product_id: "", quantity: 1 }));
  });
  on(itemsBody, "[data-remove]", (btn) => {
    if (itemsBody.querySelectorAll(".item-row").length === 1) { toast("Minimal satu produk", "warn"); return; }
    btn.closest("tr").remove();
    recalc();
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = app.querySelector("#form-error");
    errorBox.classList.add("hidden");
    const items = readItems().map(({ product_id, quantity }) => ({ product_id, quantity }));

    const fail = (msg) => { errorBox.textContent = msg; errorBox.classList.remove("hidden"); };
    if (!existing && !form.customer_id.value) return fail("Pilih pelanggan");
    if (!form.sales_id.value) return fail("Pilih sales penanggung jawab");
    if (!items.length) return fail("Tambahkan minimal satu produk");

    const body = {
      sales_id: form.sales_id.value,
      valid_until: form.valid_until.value || null,
      notes: form.notes.value.trim() || null,
      items,
    };
    const submit = form.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      let saved;
      if (existing) {
        saved = await api.put(`/quotations/${editId}`, body);
      } else {
        body.customer_id = Number(form.customer_id.value);
        body.lead_id = form.lead_id.value ? Number(form.lead_id.value) : null;
        saved = await api.post("/quotations", body);
      }
      toast(`Quotation ${saved.quotation_number} disimpan`);
      location.hash = `#/quotations/${saved.id}`;
    } catch (err) {
      fail(err.message);
    } finally {
      submit.disabled = false;
    }
  });

  recalc();
}

// ---------------------------------------------------------------------------
// Detail quotation
// ---------------------------------------------------------------------------
function quoteSteps(status) {
  const isRejected = status === "REJECTED";
  const steps = [
    { key: "DRAFT", text: "Draft" },
    { key: "SENT", text: "Terkirim" },
    { key: isRejected ? "REJECTED" : "APPROVED", text: isRejected ? "Ditolak" : "Disetujui" },
  ];
  const idx = steps.findIndex((s) => s.key === status);
  return `
    <div class="flex flex-wrap items-center gap-2 mt-4 pt-4 border-t border-slate-100">
      ${steps.map((s, i) => {
        const active = i <= idx;
        const tone = isRejected && i === 2
          ? "bg-rose-100 text-rose-700 border-rose-200"
          : active
            ? "bg-petrol-light text-petrol-dark border-petrol/30"
            : "bg-slate-50 text-slate-400 border-slate-200";
        return `
          <span class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold border ${tone}">
            <span>${i + 1}.</span><span>${s.text}</span>
          </span>
          ${i < steps.length - 1 ? `<span class="text-slate-300">→</span>` : ""}`;
      }).join("")}
    </div>`;
}

export async function renderQuotationDetail(container, id) {
  const q = await api.get(`/quotations/${id}`);
  let order = null;
  if (q.status === "APPROVED") {
    const orders = await api.get("/sales-orders", { customer_id: q.customer_id });
    order = orders.find((o) => o.quotation_id === q.id) || null;
  }
  const reload = () => renderQuotationDetail(container, id).catch((err) => toast(err.message, "error"));

  let actions = "";
  if (q.status === "DRAFT") {
    actions = `
      <button class="btn btn-danger" id="delete">Hapus</button>
      <a class="btn btn-secondary" href="#/quotations/${q.id}/edit">Ubah</a>
      <button class="btn btn-primary" data-status="SENT">Kirim ke pelanggan</button>`;
  } else if (q.status === "SENT") {
    actions = `
      <button class="btn btn-danger" data-status="REJECTED">Pelanggan menolak</button>
      <button class="btn btn-primary" data-status="APPROVED">${icon("check", "w-4 h-4")} Pelanggan menyetujui</button>`;
  } else if (q.status === "APPROVED") {
    actions = order
      ? `<a class="btn btn-primary" href="#/sales-orders/${order.id}">${icon("orders", "w-4 h-4")} Lihat ${esc(order.order_number)}</a>`
      : `<button class="btn btn-primary" id="make-order">${icon("plus", "w-4 h-4")} Buat sales order</button>`;
  }

  const app = mount(container, `
    ${backLink("#/quotations", "Kembali ke daftar quotation")}

    <section class="surface-card p-5 md:p-6 mb-6">
      <div class="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div class="flex flex-wrap items-center gap-2.5">
            <h1 class="font-display text-2xl font-extrabold text-ink font-mono">${esc(q.quotation_number)}</h1>
            ${badge("quotation", q.status)}
          </div>
          <p class="text-sm text-steel mt-1">Penawaran untuk <a class="text-petrol font-semibold hover:underline" href="#/customers/${q.customer_id}">${esc(q.customer_name)}</a></p>
        </div>
        <div class="flex flex-wrap gap-2">${actions}</div>
      </div>
      ${quoteSteps(q.status)}
    </section>

    <div class="grid lg:grid-cols-3 gap-6">
      ${panel(`<div class="p-5 md:p-6">
        <h2 class="font-display text-lg font-bold text-ink mb-3">Ringkasan Dokumen</h2>
        <dl>
          ${infoRow("Pelanggan", `<a class="text-petrol font-semibold hover:underline" href="#/customers/${q.customer_id}">${esc(q.customer_name)}</a>`)}
          ${infoRow("Sales", esc(q.sales_name || `#${q.sales_id}`))}
          ${infoRow("Berlaku sampai", fmtDate(q.valid_until))}
          ${infoRow("Dibuat", fmtDate(q.created_at))}
          ${q.notes ? infoRow("Catatan", `<span class="whitespace-pre-line">${esc(q.notes)}</span>`) : ""}
        </dl>
      </div>`)}

      ${panel(`<div class="p-5 md:p-6">
        <h2 class="font-display text-lg font-bold text-ink mb-3">Rincian Produk &amp; Harga</h2>
        <div class="overflow-x-auto"><table class="data-table">
          <thead><tr><th>Produk</th><th class="num">Harga</th><th class="num">Jumlah</th><th class="num">Diskon</th><th class="num">Subtotal</th></tr></thead>
          <tbody>${q.items.map((i) => `
            <tr>
              <td class="font-semibold text-ink">${esc(i.product_name)}</td>
              <td class="num text-steel">${rupiah(i.unit_price)}</td>
              <td class="num font-semibold">${i.quantity}</td>
              <td class="num">${i.discount_percent ? `<span class="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-xs font-bold">${i.discount_percent}%</span>` : `<span class="text-steel">0%</span>`}</td>
              <td class="num font-display font-bold text-ink">${rupiah(i.line_total)}</td>
            </tr>`).join("")}
          </tbody>
        </table></div>

        <div class="mt-5 ml-auto max-w-xs rounded-xl bg-slate-50 border border-slate-200/80 p-4 space-y-1.5 text-sm">
          <div class="flex justify-between"><span class="text-steel">Subtotal</span><span class="num font-semibold">${rupiah(q.subtotal)}</span></div>
          <div class="flex justify-between"><span class="text-steel">Diskon</span><span class="num font-semibold text-emerald-700">${q.discount_total ? `- ${rupiah(q.discount_total)}` : rupiah(0)}</span></div>
          <div class="flex justify-between items-baseline border-t border-slate-200 pt-2 mt-1">
            <span class="font-display font-bold text-ink">Total</span>
            <span class="num font-display text-xl font-extrabold text-petrol-dark">${rupiah(q.total)}</span>
          </div>
        </div>
      </div>`, "lg:col-span-2")}
    </div>
  `);

  const statusText = { SENT: "dikirim ke pelanggan", APPROVED: "disetujui", REJECTED: "ditolak" };
  on(app, "[data-status]", async (btn) => {
    const status = btn.dataset.status;
    if (status === "REJECTED" || status === "APPROVED") {
      openForm({
        title: status === "APPROVED" ? "Pelanggan menyetujui quotation" : "Pelanggan menolak quotation",
        submitText: status === "APPROVED" ? "Tandai disetujui" : "Tandai ditolak",
        body: field("Catatan (opsional)", `<textarea class="field" name="notes" rows="2" placeholder="${status === "APPROVED" ? "Misal: disetujui via email" : "Misal: harga terlalu tinggi"}"></textarea>`) +
          `<p class="text-xs text-steel">Status ini tidak bisa diubah lagi.</p>`,
        onSubmit: async (v) => {
          await api.patch(`/quotations/${id}/status`, { status, notes: v.notes });
          toast(`Quotation ${statusText[status]}`);
          reload();
        },
      });
      return;
    }
    const ok = await confirmAction({
      title: "Kirim quotation ke pelanggan?",
      message: "Setelah dikirim, isi quotation tidak bisa diubah lagi.",
      confirmText: "Kirim ke pelanggan",
    });
    if (!ok) return;
    await runAction(() => api.patch(`/quotations/${id}/status`, { status }), `Quotation ${statusText[status]}`);
    reload();
  });

  const del = app.querySelector("#delete");
  if (del) del.addEventListener("click", async () => {
    const ok = await confirmAction({
      title: "Hapus quotation?", message: `${esc(q.quotation_number)} akan dihapus permanen.`,
      confirmText: "Hapus quotation", danger: true,
    });
    if (!ok) return;
    const done = await runAction(() => api.del(`/quotations/${id}`), "Quotation dihapus");
    if (done !== undefined) location.hash = "#/quotations";
  });

  const makeOrder = app.querySelector("#make-order");
  if (makeOrder) makeOrder.addEventListener("click", async () => {
    makeOrder.disabled = true;
    const so = await runAction(() => api.post("/sales-orders", { quotation_id: q.id }), "Sales order dibuat");
    makeOrder.disabled = false;
    if (so) location.hash = `#/sales-orders/${so.id}`;
  });
}
