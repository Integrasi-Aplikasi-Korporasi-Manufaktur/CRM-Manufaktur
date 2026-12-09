import { api } from "../api.js";
import {
  avatar, backLink, badge, confirmAction, emptyRow, esc, field, fmtDate, icon, infoRow, kpiCard,
  mount, on, openForm, options, pageHeader, panel, rupiah, rupiahCompact, runAction, toast,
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
    <label class="flex items-center gap-2 text-sm font-medium text-ink pt-1">
      <input type="checkbox" class="rounded border-slate-300" name="is_primary" ${c.is_primary ? "checked disabled" : ""}> Jadikan kontak utama
    </label>`;
}

export function openCustomerForm({ customer, onSaved }) {
  const isEdit = Boolean(customer);
  openForm({
    title: isEdit ? `Ubah ${customer.name}` : "Tambah pelanggan",
    submitText: isEdit ? "Simpan perubahan" : "Tambah pelanggan",
    wide: true,
    body: customerFields(customer) + (isEdit ? "" : `
      <fieldset class="border-t border-slate-200 pt-4">
        <legend class="font-display font-bold text-sm text-ink pr-2">Kontak utama (PIC)</legend>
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
export async function renderCustomers(container) {
  let viewMode = "cards";
  let lastList = [];

  const app = mount(container, `
    ${pageHeader("Pelanggan", "Direktori perusahaan B2B & distributor beserta limit kredit dan kontak PIC.",
      `<button class="btn btn-primary" id="add">${icon("plus", "w-4 h-4")} Tambah pelanggan</button>`)}

    <div id="kpi-row" class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6"></div>

    <div class="surface-card p-3.5 mb-5 flex flex-col md:flex-row md:items-center justify-between gap-3">
      <form id="filters" class="flex flex-wrap items-center gap-2.5 flex-1">
        <div class="relative flex-1 min-w-[200px] max-w-xs">
          <span class="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none">${icon("search", "w-4 h-4")}</span>
          <input class="field pl-9" name="search" placeholder="Cari nama atau kode…">
        </div>
        <select class="field w-auto" name="is_active">
          <option value="">Semua status</option><option value="true">Aktif</option><option value="false">Nonaktif</option>
        </select>
        <select class="field w-auto" name="customer_type">${options("customerType", "", { blank: "Semua jenis" })}</select>
      </form>
      <div class="view-switch self-start md:self-auto" role="group" aria-label="Tampilan daftar">
        <button type="button" data-view="cards" class="active">${icon("dashboard", "w-3.5 h-3.5")} Kartu</button>
        <button type="button" data-view="table">${icon("table", "w-3.5 h-3.5")} Tabel</button>
      </div>
    </div>

    <div id="list-area"></div>
  `);

  const form = app.querySelector("#filters");
  const kpiRow = app.querySelector("#kpi-row");
  const listArea = app.querySelector("#list-area");

  function renderKpis(list) {
    const activeCount = list.filter((c) => c.is_active).length;
    const b2bCount = list.filter((c) => c.customer_type === "B2B").length;
    const distCount = list.length - b2bCount;
    const totalLimit = list.filter((c) => c.is_active).reduce((sum, c) => sum + (c.credit_limit || 0), 0);

    kpiRow.innerHTML = `
      ${kpiCard({ title: "Total Pelanggan", value: list.length, note: `${list.length - activeCount} nonaktif`, iconName: "customers", tone: "teal" })}
      ${kpiCard({ title: "Pelanggan Aktif", value: activeCount, note: "Bisa dibuatkan quotation", iconName: "checkCircle", tone: "emerald" })}
      ${kpiCard({ title: "Segmen", value: `${b2bCount} / ${distCount}`, note: "B2B vs Distributor", iconName: "building", tone: "indigo" })}
      ${kpiCard({ title: "Total Limit Aktif", value: rupiahCompact(totalLimit), note: rupiah(totalLimit), iconName: "wallet", tone: "violet" })}
    `;
  }

  function renderView() {
    if (!lastList.length) {
      listArea.innerHTML = panel(`<div class="py-14 text-center text-steel">
        <span class="w-12 h-12 rounded-2xl bg-slate-100 text-slate-400 inline-flex items-center justify-center mb-2">${icon("customers", "w-6 h-6")}</span>
        <p class="font-medium text-ink">Tidak ada pelanggan yang cocok</p>
        <p class="text-sm mt-1">Ubah filter pencarian atau tambahkan pelanggan baru.</p>
      </div>`);
      return;
    }

    if (viewMode === "cards") {
      listArea.innerHTML = `
        <div class="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          ${lastList.map((c) => `
            <article class="surface-card p-5 cursor-pointer hover:shadow-card-hover hover:-translate-y-0.5 transition-all flex flex-col justify-between gap-4 ${c.is_active ? "" : "opacity-75"}" data-id="${c.id}" tabindex="0">
              <div>
                <div class="flex items-start justify-between gap-3">
                  <div class="flex items-center gap-3 min-w-0">
                    ${avatar(c.name, "md", c.code)}
                    <div class="min-w-0">
                      <span class="inline-block text-[11px] font-mono font-semibold text-steel bg-slate-100 px-2 py-0.5 rounded">${esc(c.code)}</span>
                      <h3 class="font-display font-bold text-ink mt-1 leading-snug truncate">${esc(c.name)}</h3>
                    </div>
                  </div>
                  ${badge("active", c.is_active)}
                </div>

                <div class="mt-4 space-y-1.5 text-xs text-steel">
                  <p class="flex items-center gap-2">${icon("phone", "w-3.5 h-3.5 text-slate-400")}<span>${esc(c.phone || "Belum ada telepon")}</span></p>
                  <p class="flex items-center gap-2 truncate">${icon("mail", "w-3.5 h-3.5 text-slate-400")}<span class="truncate">${esc(c.email || "Belum ada email")}</span></p>
                </div>
              </div>

              <div class="pt-3.5 border-t border-slate-100 flex items-center justify-between gap-2">
                ${badge("customerType", c.customer_type)}
                <div class="text-right">
                  <p class="text-[11px] text-steel">Limit kredit</p>
                  <p class="font-display font-bold text-sm text-ink tabular-nums">${rupiah(c.credit_limit)}</p>
                </div>
              </div>
            </article>`).join("")}
        </div>`;
      return;
    }

    listArea.innerHTML = panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Pelanggan</th><th>Jenis</th><th>Kontak</th><th class="num">Limit Kredit</th><th>Status</th></tr></thead>
      <tbody>${lastList.map((c) => `
        <tr class="clickable" data-id="${c.id}" tabindex="0">
          <td>
            <div class="flex items-center gap-3">
              ${avatar(c.name, "sm", c.code)}
              <div>
                <p class="font-semibold text-ink">${esc(c.name)}</p>
                <p class="text-xs font-mono text-steel">${esc(c.code)}</p>
              </div>
            </div>
          </td>
          <td>${badge("customerType", c.customer_type)}</td>
          <td class="text-sm text-steel">${esc(c.phone || "-")}${c.email ? `<p class="text-xs">${esc(c.email)}</p>` : ""}</td>
          <td class="num font-semibold text-ink">${rupiah(c.credit_limit)}</td>
          <td>${badge("active", c.is_active)}</td>
        </tr>`).join("")}
      </tbody>
    </table></div>`, "overflow-hidden");
  }

  async function load() {
    const v = Object.fromEntries(new FormData(form));
    listArea.innerHTML = panel(`<p class="text-center text-steel py-10 text-sm">Memuat daftar pelanggan…</p>`);
    try {
      lastList = await api.get("/customers", v);
      renderKpis(lastList);
      renderView();
    } catch (err) {
      listArea.innerHTML = panel(`<p class="text-center text-rose-600 py-10 text-sm">${esc(err.message)}</p>`);
    }
  }

  let timer;
  form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 280); });
  form.addEventListener("change", load);
  form.addEventListener("submit", (e) => { e.preventDefault(); load(); });

  on(app, "[data-view]", (btn) => {
    viewMode = btn.dataset.view;
    app.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("active", b === btn));
    renderView();
  });

  on(listArea, "[data-id]", (el) => { location.hash = `#/customers/${el.dataset.id}`; });
  listArea.addEventListener("keydown", (e) => {
    const el = e.target.closest("[data-id]");
    if (el && e.key === "Enter") location.hash = `#/customers/${el.dataset.id}`;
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
    api.get("/finance/aging", { customer_id: id }).catch(() => null),
  ]);
  const debt = aging && aging.customers[0];
  const debtSummary = !aging
    ? { value: "Offline", note: "Keuangan tidak bisa dihubungi", tone: "amber" }
    : !debt
      ? { value: "Rp0", note: "Bebas piutang di Keuangan", tone: "emerald" }
      : {
          value: rupiah(debt.outstanding_minor),
          note: `Lewat jatuh tempo: ${rupiah(debt.overdue_minor)}`,
          tone: debt.overdue_minor > 0 ? "rose" : "amber",
        };
  const reload = () => renderCustomerDetail(container, id).catch((err) => toast(err.message, "error"));
  const contacts = [...c.contacts].sort((a, b) => (b.is_primary - a.is_primary) || a.id - b.id);

  const app = mount(container, `
    ${backLink("#/customers", "Kembali ke daftar pelanggan")}

    <!-- Profile Header -->
    <section class="surface-card p-5 md:p-6 mb-6">
      <div class="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div class="flex items-center gap-4 min-w-0">
          ${avatar(c.name, "lg", c.code)}
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2 mb-1">
              <span class="text-xs font-mono font-bold px-2 py-0.5 rounded bg-slate-100 text-steel">${esc(c.code)}</span>
              ${badge("customerType", c.customer_type)}
              ${badge("active", c.is_active)}
            </div>
            <h1 class="font-display text-2xl font-extrabold text-ink truncate">${esc(c.name)}</h1>
          </div>
        </div>
        <div class="flex flex-wrap gap-2 shrink-0">
          ${c.is_active ? `<a class="btn btn-primary" href="#/quotations/new?customer_id=${c.id}">${icon("plus", "w-4 h-4")} Buat quotation</a>` : ""}
          <button class="btn btn-secondary" id="edit">Ubah data</button>
          <button class="btn ${c.is_active ? "btn-danger" : "btn-secondary"}" id="toggle">${c.is_active ? "Nonaktifkan" : "Aktifkan kembali"}</button>
        </div>
      </div>

      ${c.is_active ? "" : `
        <div class="mt-4 rounded-xl bg-rose-50 border border-rose-200 px-4 py-3 text-sm text-rose-700 flex items-center gap-2.5">
          ${icon("complaints", "w-4 h-4")}
          <span>Pelanggan nonaktif tidak bisa dibuatkan quotation atau pesanan baru. Riwayat lama tetap aman tersimpan.</span>
        </div>`}
    </section>

    <!-- Ringkasan Finansial & Aktivitas -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
      ${kpiCard({ title: "Limit Kredit", value: rupiah(c.credit_limit), note: "Batas piutang disetujui", iconName: "shield", tone: "teal" })}
      ${kpiCard({ title: "Piutang di Keuangan", value: debtSummary.value, note: debtSummary.note, iconName: "wallet", tone: debtSummary.tone })}
      ${kpiCard({ title: "Quotation", value: quotations.length, note: "Penawaran tercatat", iconName: "quotations", tone: "indigo" })}
      ${kpiCard({ title: "Sales Order", value: orders.length, note: "Pesanan tercatat", iconName: "orders", tone: "violet" })}
    </div>

    <div class="grid lg:grid-cols-5 gap-6">
      ${panel(`<div class="p-5 md:p-6">
        <h2 class="font-display text-lg font-bold text-ink mb-3">Informasi Perusahaan</h2>
        <dl>
          ${infoRow("Telepon", esc(c.phone || "-"))}
          ${infoRow("Email", esc(c.email || "-"))}
          ${infoRow("Alamat", esc(c.address || "-"))}
          ${infoRow("Terdaftar", fmtDate(c.created_at))}
        </dl>
      </div>`, "lg:col-span-2")}

      ${panel(`<div class="p-5 md:p-6">
        <div class="flex items-center justify-between gap-2 mb-4">
          <div>
            <h2 class="font-display text-lg font-bold text-ink">Kontak PIC</h2>
            <p class="text-xs text-steel">Orang yang dihubungi tim sales.</p>
          </div>
          <button class="btn btn-secondary btn-sm" id="add-contact">${icon("plus", "w-3.5 h-3.5")} Tambah kontak</button>
        </div>
        ${contacts.length ? `<div class="space-y-3">${contacts.map((k) => `
          <div class="rounded-xl border ${k.is_primary ? "border-petrol/30 bg-petrol-light/35" : "border-slate-200 bg-slate-50/60"} p-3.5 flex flex-wrap items-start justify-between gap-3">
            <div class="flex items-start gap-3 min-w-0">
              ${avatar(k.name, "sm", `contact-${k.id}`)}
              <div class="min-w-0">
                <div class="flex flex-wrap items-center gap-2">
                  <p class="font-semibold text-sm text-ink">${esc(k.name)}</p>
                  ${k.is_primary ? `<span class="text-[11px] font-bold px-2 py-0.5 rounded-full bg-petrol text-white">Kontak Utama</span>` : ""}
                </div>
                <p class="text-xs text-steel mt-0.5">${esc(k.position || "Jabatan belum diisi")}</p>
                <p class="text-xs text-slate-600 mt-1.5 flex flex-wrap gap-3">
                  ${k.phone ? `<span class="inline-flex items-center gap-1">${icon("phone", "w-3 h-3 text-slate-400")} ${esc(k.phone)}</span>` : ""}
                  ${k.email ? `<span class="inline-flex items-center gap-1">${icon("mail", "w-3 h-3 text-slate-400")} ${esc(k.email)}</span>` : ""}
                  ${!k.phone && !k.email ? "-" : ""}
                </p>
              </div>
            </div>
            <div class="flex flex-wrap gap-1.5">
              ${k.is_primary ? "" : `<button class="btn btn-secondary btn-sm" data-primary="${k.id}">Jadikan utama</button>`}
              <button class="btn btn-secondary btn-sm" data-edit-contact="${k.id}">Ubah</button>
              <button class="btn btn-danger btn-sm" data-del-contact="${k.id}">Hapus</button>
            </div>
          </div>`).join("")}</div>` : `<p class="text-steel text-sm py-6 text-center">Belum ada kontak PIC. Tambahkan agar tim sales tahu siapa yang dihubungi.</p>`}
      </div>`, "lg:col-span-3")}
    </div>

    <div class="grid lg:grid-cols-2 gap-6 mt-6">
      ${panel(`<div class="p-5 md:p-6">
        <div class="flex items-center justify-between mb-3">
          <h2 class="font-display text-lg font-bold text-ink">Riwayat Quotation</h2>
          <span class="text-xs font-semibold text-steel">${quotations.length} dokumen</span>
        </div>
        ${quotations.length ? `<div class="overflow-x-auto"><table class="data-table"><tbody>${quotations.map((q) => `
          <tr class="clickable" onclick="location.hash='#/quotations/${q.id}'">
            <td class="font-mono font-semibold text-petrol-dark">${esc(q.quotation_number)}</td>
            <td class="num font-semibold">${rupiah(q.total)}</td>
            <td class="text-right">${badge("quotation", q.status)}</td>
          </tr>`).join("")}</tbody></table></div>` : `<p class="text-steel text-sm py-4">Belum ada quotation untuk pelanggan ini.</p>`}
      </div>`)}

      ${panel(`<div class="p-5 md:p-6">
        <div class="flex items-center justify-between mb-3">
          <h2 class="font-display text-lg font-bold text-ink">Riwayat Sales Order</h2>
          <span class="text-xs font-semibold text-steel">${orders.length} pesanan</span>
        </div>
        ${orders.length ? `<div class="overflow-x-auto"><table class="data-table"><tbody>${orders.map((o) => `
          <tr class="clickable" onclick="location.hash='#/sales-orders/${o.id}'">
            <td class="font-mono font-semibold text-petrol-dark">${esc(o.order_number)}</td>
            <td class="num font-semibold">${rupiah(o.total_amount)}</td>
            <td class="text-right">${badge("order", o.status)}</td>
          </tr>`).join("")}</tbody></table></div>` : `<p class="text-steel text-sm py-4">Belum ada pesanan untuk pelanggan ini.</p>`}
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
