import { api } from "../api.js";
import {
  badge, confirmAction, emptyRow, esc, field, fmtDate, infoRow, on, openForm, options,
  mount, pageHeader, panel, rupiah, runAction, toast,
} from "../ui.js";

// ---------------------------------------------------------------------------
// Form
// ---------------------------------------------------------------------------
function customerFields(c = {}) {
  return `
    ${field("Nama perusahaan", `<input class="field" name="name" required value="${esc(c.name)}">`)}
    <div class="grid sm:grid-cols-2 gap-4">
      ${field("Jenis", `<select class="field" name="customer_type">${options("customerType", c.customer_type || "B2B")}</select>`)}
      ${field("Limit kredit (Rp)", `<input class="field" name="credit_limit" type="number" min="0" step="1000" data-type="number" value="${esc(c.credit_limit ?? 0)}">`)}
    </div>
    ${field("Alamat", `<textarea class="field" name="address" rows="2">${esc(c.address)}</textarea>`)}
    <div class="grid sm:grid-cols-2 gap-4">
      ${field("Telepon", `<input class="field" name="phone" value="${esc(c.phone)}">`)}
      ${field("Email", `<input class="field" name="email" type="email" value="${esc(c.email)}">`)}
    </div>`;
}

function contactFields(c = {}) {
  return `
    ${field("Nama", `<input class="field" name="name" required value="${esc(c.name)}">`)}
    ${field("Jabatan", `<input class="field" name="position" value="${esc(c.position)}">`)}
    <div class="grid sm:grid-cols-2 gap-4">
      ${field("Telepon", `<input class="field" name="phone" value="${esc(c.phone)}">`)}
      ${field("Email", `<input class="field" name="email" type="email" value="${esc(c.email)}">`)}
    </div>
    <label class="flex items-center gap-2"><input type="checkbox" name="is_primary" ${c.is_primary ? "checked disabled" : ""}> Jadikan kontak utama</label>`;
}

export function openCustomerForm({ customer, onSaved }) {
  const isEdit = Boolean(customer);
  openForm({
    title: isEdit ? `Ubah ${customer.name}` : "Tambah pelanggan",
    submitText: isEdit ? "Simpan perubahan" : "Tambah pelanggan",
    wide: true,
    body: customerFields(customer) + (isEdit ? "" : `
      <fieldset class="border-t border-line pt-4">
        <legend class="font-semibold pr-2">Kontak utama (PIC)</legend>
        <div class="grid sm:grid-cols-2 gap-4 mt-2">
          ${field("Nama PIC", `<input class="field" name="contact_name">`)}
          ${field("Jabatan", `<input class="field" name="contact_position">`)}
          ${field("Telepon PIC", `<input class="field" name="contact_phone">`)}
          ${field("Email PIC", `<input class="field" name="contact_email" type="email">`)}
        </div>
      </fieldset>`),
    onSubmit: async (v) => {
      if (!v.name) throw new Error("Nama perusahaan wajib diisi");
      const body = {
        name: v.name, customer_type: v.customer_type, credit_limit: v.credit_limit ?? 0,
        address: v.address, phone: v.phone, email: v.email,
      };
      let saved;
      if (isEdit) {
        saved = await api.put(`/customers/${customer.id}`, body);
        toast("Data pelanggan disimpan");
      } else {
        body.contacts = v.contact_name ? [{
          name: v.contact_name, position: v.contact_position, phone: v.contact_phone,
          email: v.contact_email, is_primary: true,
        }] : [];
        saved = await api.post("/customers", body);
        toast(`Pelanggan ${saved.code} ditambahkan`);
      }
      onSaved(saved);
    },
  });
}

// ---------------------------------------------------------------------------
// Daftar pelanggan
// ---------------------------------------------------------------------------
export async function renderCustomers(app) {
  app.innerHTML = `
    ${pageHeader("Pelanggan", "Perusahaan B2B dan distributor beserta limit kreditnya.",
      `<button class="btn btn-primary" id="add">Tambah pelanggan</button>`)}
    <form id="filters" class="flex flex-wrap gap-3 mb-4">
      <input class="field max-w-xs" name="search" placeholder="Cari nama atau kode">
      <select class="field w-auto" name="is_active">
        <option value="">Semua status</option><option value="true">Aktif</option><option value="false">Nonaktif</option>
      </select>
      <select class="field w-auto" name="customer_type">${options("customerType", "", { blank: "Semua jenis" })}</select>
    </form>
    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Kode</th><th>Nama</th><th>Jenis</th><th>Telepon</th><th class="num">Limit kredit</th><th>Status</th></tr></thead>
      <tbody id="rows"><tr><td colspan="6" class="text-center text-steel py-8">Memuat…</td></tr></tbody>
    </table></div>`)}
  `;

  const form = app.querySelector("#filters");
  const rows = app.querySelector("#rows");

  async function load() {
    const v = Object.fromEntries(new FormData(form));
    try {
      const list = await api.get("/customers", v);
      rows.innerHTML = list.length ? list.map((c) => `
        <tr class="clickable" data-id="${c.id}" tabindex="0">
          <td class="text-steel">${esc(c.code)}</td>
          <td class="font-semibold">${esc(c.name)}</td>
          <td>${badge("customerType", c.customer_type)}</td>
          <td>${esc(c.phone || "-")}</td>
          <td class="num">${rupiah(c.credit_limit)}</td>
          <td>${badge("active", c.is_active)}</td>
        </tr>`).join("") : emptyRow(6, "Tidak ada pelanggan yang cocok dengan filter.");
    } catch (err) {
      rows.innerHTML = emptyRow(6, `<span class="text-danger">${esc(err.message)}</span>`);
    }
  }

  let timer;
  form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 300); });
  form.addEventListener("submit", (e) => { e.preventDefault(); load(); });
  on(rows, "tr[data-id]", (tr) => { location.hash = `#/customers/${tr.dataset.id}`; });
  rows.addEventListener("keydown", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (tr && e.key === "Enter") location.hash = `#/customers/${tr.dataset.id}`;
  });
  app.querySelector("#add").addEventListener("click", () =>
    openCustomerForm({ onSaved: (c) => { location.hash = `#/customers/${c.id}`; } }));

  await load();
}

// ---------------------------------------------------------------------------
// Detail pelanggan
// ---------------------------------------------------------------------------
export async function renderCustomerDetail(container, id) {
  const [c, quotations, orders, aging] = await Promise.all([
    api.get(`/customers/${id}`),
    api.get("/quotations", { customer_id: id }),
    api.get("/sales-orders", { customer_id: id }),
    api.get("/finance/aging", { customer_id: id }).catch(() => null),  // halaman tetap tampil jika Keuangan mati
  ]);
  const debt = aging && aging.customers[0];
  const debtText = !aging ? "Keuangan tidak bisa dihubungi"
    : !debt ? "Tidak ada piutang"
      : `${rupiah(debt.outstanding_minor)} (lewat jatuh tempo ${rupiah(debt.overdue_minor)})`;
  const reload = () => renderCustomerDetail(container, id).catch((err) => toast(err.message, "error"));

  const contacts = [...c.contacts].sort((a, b) => (b.is_primary - a.is_primary) || a.id - b.id);

  const app = mount(container, `
    <a href="#/customers" class="text-petrol hover:underline">Kembali ke daftar pelanggan</a>
    ${pageHeader(c.name, `${esc(c.code)} &nbsp; ${badge("customerType", c.customer_type)} &nbsp; ${badge("active", c.is_active)}`, `
      ${c.is_active ? `<a class="btn btn-primary" href="#/quotations/new?customer_id=${c.id}">Buat quotation</a>` : ""}
      <button class="btn btn-secondary" id="edit">Ubah data</button>
      <button class="btn ${c.is_active ? "btn-danger" : "btn-secondary"}" id="toggle">${c.is_active ? "Nonaktifkan" : "Aktifkan kembali"}</button>`)}

    <div class="grid lg:grid-cols-5 gap-6">
      ${panel(`<div class="p-5">
        <h2 class="font-display text-xl font-semibold mb-2">Informasi</h2>
        <dl>
          ${infoRow("Limit kredit", `<span class="font-semibold">${rupiah(c.credit_limit)}</span>`)}
          ${infoRow("Piutang di Keuangan", esc(debtText))}
          ${infoRow("Telepon", esc(c.phone || "-"))}
          ${infoRow("Email", esc(c.email || "-"))}
          ${infoRow("Alamat", esc(c.address || "-"))}
          ${infoRow("Terdaftar", fmtDate(c.created_at))}
        </dl>
        ${c.is_active ? "" : `<p class="mt-4 text-sm bg-danger-light text-danger rounded p-3">Pelanggan nonaktif tidak bisa dibuatkan quotation baru.</p>`}
      </div>`, "lg:col-span-2")}

      ${panel(`<div class="p-5">
        <div class="flex items-center justify-between mb-3">
          <h2 class="font-display text-xl font-semibold">Kontak PIC</h2>
          <button class="btn btn-secondary btn-sm" id="add-contact">Tambah kontak</button>
        </div>
        ${contacts.length ? `<ul class="divide-y divide-line">${contacts.map((k) => `
          <li class="py-3 flex flex-wrap items-start justify-between gap-3">
            <div>
              <p class="font-semibold">${esc(k.name)} ${k.is_primary ? `<span class="ml-1 text-sm font-medium text-petrol">Kontak utama</span>` : ""}</p>
              <p class="text-steel text-sm">${esc(k.position || "Jabatan belum diisi")}</p>
              <p class="text-sm">${esc([k.phone, k.email].filter(Boolean).join(", ") || "-")}</p>
            </div>
            <div class="flex gap-2">
              ${k.is_primary ? "" : `<button class="btn btn-secondary btn-sm" data-primary="${k.id}">Jadikan utama</button>`}
              <button class="btn btn-secondary btn-sm" data-edit-contact="${k.id}">Ubah</button>
              <button class="btn btn-danger btn-sm" data-del-contact="${k.id}">Hapus</button>
            </div>
          </li>`).join("")}</ul>` : `<p class="text-steel py-4">Belum ada kontak. Tambahkan PIC agar tim sales tahu siapa yang dihubungi.</p>`}
      </div>`, "lg:col-span-3")}
    </div>

    <div class="grid lg:grid-cols-2 gap-6 mt-6">
      ${panel(`<div class="p-5">
        <h2 class="font-display text-xl font-semibold mb-3">Quotation</h2>
        ${quotations.length ? `<table class="data-table"><tbody>${quotations.map((q) => `
          <tr class="clickable" onclick="location.hash='#/quotations/${q.id}'">
            <td>${esc(q.quotation_number)}</td><td class="num">${rupiah(q.total)}</td><td>${badge("quotation", q.status)}</td>
          </tr>`).join("")}</tbody></table>` : `<p class="text-steel">Belum ada quotation.</p>`}
      </div>`)}
      ${panel(`<div class="p-5">
        <h2 class="font-display text-xl font-semibold mb-3">Sales order</h2>
        ${orders.length ? `<table class="data-table"><tbody>${orders.map((o) => `
          <tr class="clickable" onclick="location.hash='#/sales-orders/${o.id}'">
            <td>${esc(o.order_number)}</td><td class="num">${rupiah(o.total_amount)}</td><td>${badge("order", o.status)}</td>
          </tr>`).join("")}</tbody></table>` : `<p class="text-steel">Belum ada pesanan.</p>`}
      </div>`)}
    </div>
  `);

  app.querySelector("#edit").addEventListener("click", () => openCustomerForm({ customer: c, onSaved: reload }));

  app.querySelector("#toggle").addEventListener("click", async () => {
    const ok = await confirmAction({
      title: c.is_active ? "Nonaktifkan pelanggan?" : "Aktifkan kembali pelanggan?",
      message: c.is_active
        ? `${esc(c.name)} tidak akan bisa dibuatkan quotation baru. Data lama tetap tersimpan.`
        : `${esc(c.name)} bisa kembali dibuatkan quotation.`,
      confirmText: c.is_active ? "Nonaktifkan" : "Aktifkan",
      danger: c.is_active,
    });
    if (!ok) return;
    await runAction(() => api.patch(`/customers/${id}/status`, { is_active: !c.is_active }),
      c.is_active ? "Pelanggan dinonaktifkan" : "Pelanggan diaktifkan");
    reload();
  });

  app.querySelector("#add-contact").addEventListener("click", () => openForm({
    title: "Tambah kontak",
    body: contactFields(),
    submitText: "Tambah kontak",
    onSubmit: async (v) => {
      if (!v.name) throw new Error("Nama kontak wajib diisi");
      await api.post(`/customers/${id}/contacts`, v);
      toast("Kontak ditambahkan");
      reload();
    },
  }));

  on(app, "[data-edit-contact]", (btn) => {
    const k = contacts.find((x) => x.id === Number(btn.dataset.editContact));
    openForm({
      title: `Ubah kontak ${k.name}`,
      body: contactFields(k),
      onSubmit: async (v) => {
        if (!v.name) throw new Error("Nama kontak wajib diisi");
        const body = { name: v.name, position: v.position, phone: v.phone, email: v.email };
        if (v.is_primary && !k.is_primary) body.is_primary = true;
        await api.put(`/customers/${id}/contacts/${k.id}`, body);
        toast("Kontak disimpan");
        reload();
      },
    });
  });

  on(app, "[data-primary]", async (btn) => {
    await runAction(() => api.put(`/customers/${id}/contacts/${btn.dataset.primary}`, { is_primary: true }),
      "Kontak utama diganti");
    reload();
  });

  on(app, "[data-del-contact]", async (btn) => {
    const k = contacts.find((x) => x.id === Number(btn.dataset.delContact));
    const ok = await confirmAction({
      title: "Hapus kontak?",
      message: `${esc(k.name)} akan dihapus dari daftar kontak.${k.is_primary && contacts.length > 1 ? " Kontak lain akan otomatis menjadi kontak utama." : ""}`,
      confirmText: "Hapus kontak",
      danger: true,
    });
    if (!ok) return;
    await runAction(() => api.del(`/customers/${id}/contacts/${k.id}`), "Kontak dihapus");
    reload();
  });
}
