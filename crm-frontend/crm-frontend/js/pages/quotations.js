import { api } from "../api.js";
import {
  badge, confirmAction, emptyRow, esc, field, fmtDate, hashParams, infoRow, mount, on, openForm,
  options, pageHeader, panel, rupiah, runAction, toast,
} from "../ui.js";

// ---------------------------------------------------------------------------
// Daftar quotation
// ---------------------------------------------------------------------------
export async function renderQuotations(container) {
  const app = mount(container, `
    ${pageHeader("Quotation", "Penawaran harga untuk pelanggan.",
      `<a class="btn btn-primary" href="#/quotations/new">Buat quotation</a>`)}
    <form id="filters" class="flex flex-wrap gap-3 mb-4">
      <select class="field w-auto" name="status">${options("quotation", "", { blank: "Semua status" })}</select>
    </form>
    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Nomor</th><th>Pelanggan</th><th>Sales</th><th class="num">Total</th><th>Status</th><th>Berlaku sampai</th></tr></thead>
      <tbody id="rows"><tr><td colspan="6" class="text-center text-steel py-8">Memuat…</td></tr></tbody>
    </table></div>`)}
  `);
  const form = app.querySelector("#filters");
  const rows = app.querySelector("#rows");

  async function load() {
    try {
      const list = await api.get("/quotations", Object.fromEntries(new FormData(form)));
      rows.innerHTML = list.length ? list.map((q) => `
        <tr class="clickable" data-id="${q.id}" tabindex="0">
          <td class="font-semibold">${esc(q.quotation_number)}</td>
          <td>${esc(q.customer_name)}</td>
          <td>${esc(q.sales_name || `#${q.sales_id}`)}</td>
          <td class="num">${rupiah(q.total)}</td>
          <td>${badge("quotation", q.status)}</td>
          <td>${fmtDate(q.valid_until)}</td>
        </tr>`).join("") : emptyRow(6, "Belum ada quotation dengan status ini.");
    } catch (err) {
      rows.innerHTML = emptyRow(6, `<span class="text-danger">${esc(err.message)}</span>`);
    }
  }
  form.addEventListener("change", load);
  on(rows, "tr[data-id]", (tr) => { location.hash = `#/quotations/${tr.dataset.id}`; });
  rows.addEventListener("keydown", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (tr && e.key === "Enter") location.hash = `#/quotations/${tr.dataset.id}`;
  });
  await load();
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

  const productOptions = (selected) => `<option value="">Pilih produk</option>` + products.map((p) =>
    `<option value="${p.id}" ${String(selected) === String(p.id) ? "selected" : ""}>${esc(p.name)} (${esc(p.sku || "")})</option>`).join("");

  const itemRow = (item) => `
    <tr class="item-row">
      <td class="min-w-[14rem]">
        <select class="field" name="product_id">${productOptions(item.product_id)}</select>
        <p class="product-info text-sm text-steel mt-1"></p>
      </td>
      <td class="w-24"><input class="field num" name="quantity" type="number" min="1" value="${esc(item.quantity)}"></td>
      <td class="num discount whitespace-nowrap pt-4">-</td>
      <td class="num line-total whitespace-nowrap pt-4">-</td>
      <td class="w-10 pt-3"><button type="button" class="text-danger text-xl leading-none px-2" data-remove aria-label="Hapus baris">&times;</button></td>
    </tr>`;

  const app = mount(container, `
    <a href="${editId ? `#/quotations/${editId}` : "#/quotations"}" class="text-petrol hover:underline">Kembali</a>
    ${pageHeader(existing ? `Ubah ${existing.quotation_number}` : "Buat quotation",
      "Harga diambil dari SCM dan diskon dihitung Keuangan, lalu dikunci di quotation ini.")}
    <form id="q-form" novalidate>
      ${panel(`<div class="p-5 grid md:grid-cols-2 gap-4">
        ${field("Pelanggan", `<select class="field" name="customer_id" ${existing ? "disabled" : ""}>
          <option value="">Pilih pelanggan aktif</option>
          ${customers.map((c) => `<option value="${c.id}" ${customerId === c.id ? "selected" : ""}>${esc(c.code)} ${esc(c.name)}</option>`).join("")}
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
        <div class="md:col-span-2">${field("Catatan", `<textarea class="field" name="notes" rows="2">${esc(existing ? existing.notes : "")}</textarea>`)}</div>
      </div>`, "mb-6")}

      ${panel(`<div class="p-5">
        <h2 class="font-display text-xl font-semibold mb-3">Produk</h2>
        <div class="overflow-x-auto"><table class="data-table">
          <thead><tr><th>Produk</th><th class="num">Jumlah</th><th class="num">Diskon (otomatis)</th><th class="num">Subtotal baris</th><th></th></tr></thead>
          <tbody id="items">${initialItems.map(itemRow).join("")}</tbody>
        </table></div>
        <button type="button" class="btn btn-secondary btn-sm mt-3" id="add-item">Tambah produk</button>
        <p id="discount-note" class="text-sm text-steel mt-3">Pilih pelanggan dan produk untuk melihat diskon.</p>
        <dl class="mt-5 ml-auto max-w-xs space-y-1">
          <div class="flex justify-between"><dt class="text-steel">Subtotal</dt><dd class="num" id="sum-subtotal">Rp0</dd></div>
          <div class="flex justify-between"><dt class="text-steel">Diskon</dt><dd class="num" id="sum-discount">Rp0</dd></div>
          <div class="flex justify-between font-display text-xl font-semibold border-t border-line pt-2"><dt>Total</dt><dd class="num" id="sum-total">Rp0</dd></div>
        </dl>
      </div>`)}

      <p id="form-error" class="hidden mt-4 text-danger bg-danger-light rounded p-3" role="alert"></p>
      <div class="flex justify-end gap-2 mt-6">
        <a class="btn btn-secondary" href="${editId ? `#/quotations/${editId}` : "#/quotations"}">Batal</a>
        <button class="btn btn-primary" type="submit">${existing ? "Simpan perubahan" : "Simpan sebagai draft"}</button>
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

  // Harga dan diskon dihitung backend (SCM + Keuangan); layar hanya menampilkan hasilnya
  let timer;
  let latest = 0;
  function recalc() {
    itemsBody.querySelectorAll(".item-row").forEach((row) => {
      const product = productById[row.querySelector('[name="product_id"]').value];
      row.querySelector(".product-info").textContent = product
        ? `${rupiah(product.price)} per ${product.unit || "unit"}, stok ${product.stock ?? "-"}` +
          (product.stock === 0 ? " (akan diproduksi)" : "")
        : "";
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
        note.textContent = "Pilih pelanggan dan produk untuk melihat diskon.";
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
        app.querySelector("#sum-discount").textContent = rupiah(result.discount_total);
        app.querySelector("#sum-total").textContent = rupiah(result.total);
        note.textContent = {
          KEUANGAN: "Diskon dihitung oleh modul Keuangan.",
          BELUM_TERSEDIA: "Fitur diskon Keuangan belum tersambung, jadi diskon 0%.",
          CONTOH_MOCK: "Mode latihan: diskon memakai angka contoh, bukan aturan Keuangan.",
        }[result.discount_source] || "";
      } catch (err) {
        if (ticket === latest) note.textContent = `Diskon belum bisa dihitung: ${err.message}`;
      }
    }, 400);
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
      <button class="btn btn-primary" data-status="APPROVED">Pelanggan menyetujui</button>`;
  } else if (q.status === "APPROVED") {
    actions = order
      ? `<a class="btn btn-primary" href="#/sales-orders/${order.id}">Lihat sales order ${esc(order.order_number)}</a>`
      : `<button class="btn btn-primary" id="make-order">Buat sales order</button>`;
  }

  const app = mount(container, `
    <a href="#/quotations" class="text-petrol hover:underline">Kembali ke daftar quotation</a>
    ${pageHeader(q.quotation_number, `${badge("quotation", q.status)}`, actions)}

    <div class="grid lg:grid-cols-3 gap-6">
      ${panel(`<div class="p-5"><dl>
        ${infoRow("Pelanggan", `<a class="text-petrol hover:underline" href="#/customers/${q.customer_id}">${esc(q.customer_name)}</a>`)}
        ${infoRow("Sales", esc(q.sales_name || `#${q.sales_id}`))}
        ${infoRow("Berlaku sampai", fmtDate(q.valid_until))}
        ${infoRow("Dibuat", fmtDate(q.created_at))}
        ${q.notes ? infoRow("Catatan", `<span class="whitespace-pre-line">${esc(q.notes)}</span>`) : ""}
      </dl></div>`)}

      ${panel(`<div class="p-5">
        <div class="overflow-x-auto"><table class="data-table">
          <thead><tr><th>Produk</th><th class="num">Harga</th><th class="num">Jumlah</th><th class="num">Diskon</th><th class="num">Subtotal</th></tr></thead>
          <tbody>${q.items.map((i) => `
            <tr><td>${esc(i.product_name)}</td><td class="num">${rupiah(i.unit_price)}</td>
            <td class="num">${i.quantity}</td><td class="num">${i.discount_percent}%</td><td class="num">${rupiah(i.line_total)}</td></tr>`).join("")}
          </tbody>
        </table></div>
        <dl class="mt-4 ml-auto max-w-xs space-y-1">
          <div class="flex justify-between"><dt class="text-steel">Subtotal</dt><dd class="num">${rupiah(q.subtotal)}</dd></div>
          <div class="flex justify-between"><dt class="text-steel">Diskon</dt><dd class="num">${rupiah(q.discount_total)}</dd></div>
          <div class="flex justify-between font-display text-xl font-semibold border-t border-line pt-2"><dt>Total</dt><dd class="num">${rupiah(q.total)}</dd></div>
        </dl>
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
        body: field("Catatan (opsional)", `<textarea class="field" name="notes" rows="2" placeholder="${status === "APPROVED" ? "Misal: disetujui via email 23 Nov" : "Misal: harga terlalu tinggi"}"></textarea>`) +
          `<p class="text-sm text-steel">Status ini tidak bisa diubah lagi.</p>`,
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
