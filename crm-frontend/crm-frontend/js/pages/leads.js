import { api } from "../api.js";
import {
  badge, emptyRow, esc, field, fmtDate, mount, on, openForm, options, pageHeader, panel,
  runAction, toast,
} from "../ui.js";

function salesOptions(sales, selected) {
  return sales.map((s) =>
    `<option value="${s.id}" ${String(selected) === String(s.id) ? "selected" : ""}>${esc(s.name)}</option>`).join("");
}

function leadFields(lead, sales, workload) {
  const l = lead || {};
  const salesWithLoad = sales.map((s) => {
    const load = workload.find((w) => String(w.sales_id) === String(s.id));
    return load ? { ...s, name: `${s.name} (${load.active_customers} customer aktif)` } : s;
  });
  return `
    ${field("Nama perusahaan", `<input class="field" name="company_name" required value="${esc(l.company_name)}">`)}
    <div class="grid sm:grid-cols-2 gap-4">
      ${field("Nama kontak", `<input class="field" name="contact_name" value="${esc(l.contact_name)}">`)}
      ${field("Sumber", `<input class="field" name="source" placeholder="Pameran, referensi, website…" value="${esc(l.source)}">`)}
      ${field("Telepon", `<input class="field" name="phone" value="${esc(l.phone)}">`)}
      ${field("Email", `<input class="field" name="email" type="email" value="${esc(l.email)}">`)}
      ${field("Sales penanggung jawab", `<select class="field" name="sales_id" required>${salesOptions(salesWithLoad, l.sales_id)}</select>`, "Daftar dari modul HRM, beserta jumlah customer yang masih ditangani.")}
    </div>
    ${field("Catatan", `<textarea class="field" name="notes" rows="2">${esc(l.notes)}</textarea>`)}`;
}

function stageActions(l) {
  const btn = (stage, text, cls = "btn-secondary") =>
    `<button class="btn ${cls} btn-sm" data-stage="${stage}" data-id="${l.id}">${text}</button>`;
  if (l.stage === "NEW") return btn("NEGOTIATION", "Mulai negosiasi") + btn("LOST", "Gagal", "btn-danger") + `<button class="btn btn-secondary btn-sm" data-edit="${l.id}">Ubah</button>`;
  if (l.stage === "NEGOTIATION") return btn("WON", "Deal", "btn-primary") + btn("LOST", "Gagal", "btn-danger") + `<button class="btn btn-secondary btn-sm" data-edit="${l.id}">Ubah</button>`;
  if (l.stage === "WON" && !l.customer_id) return `<button class="btn btn-primary btn-sm" data-convert="${l.id}">Jadikan pelanggan</button>`;
  if (l.stage === "WON") {
    return `<a class="btn btn-secondary btn-sm" href="#/customers/${l.customer_id}">Lihat pelanggan</a>
            <a class="btn btn-primary btn-sm" href="#/quotations/new?customer_id=${l.customer_id}&lead_id=${l.id}">Buat quotation</a>`;
  }
  return "";
}

export async function renderLeads(container) {
  const sales = await api.get("/sales-staff").catch(() => []);
  const app = mount(container, `
    ${pageHeader("Lead", "Calon pelanggan dari tahap baru sampai deal atau gagal.",
      `<button class="btn btn-primary" id="add">Tambah lead</button>`)}
    <form id="filters" class="flex flex-wrap gap-3 mb-4">
      <input class="field max-w-xs" name="search" placeholder="Cari perusahaan atau kontak">
      <select class="field w-auto" name="stage">${options("lead", "", { blank: "Semua tahap" })}</select>
      <select class="field w-auto" name="sales_id"><option value="">Semua sales</option>${salesOptions(sales)}</select>
    </form>
    ${sales.length ? "" : `<p class="mb-4 text-sm bg-signal-light text-signal rounded p-3">Daftar sales dari HRM tidak bisa dimuat. Lead baru belum bisa ditambahkan.</p>`}
    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Perusahaan</th><th>Sales</th><th>Tahap</th><th>Dibuat</th><th></th></tr></thead>
      <tbody id="rows"><tr><td colspan="5" class="text-center text-steel py-8">Memuat…</td></tr></tbody>
    </table></div>`)}
  `);

  const form = app.querySelector("#filters");
  const rows = app.querySelector("#rows");
  let leads = [];

  async function load() {
    try {
      leads = await api.get("/leads", Object.fromEntries(new FormData(form)));
      rows.innerHTML = leads.length ? leads.map((l) => `
        <tr>
          <td>
            <p class="font-semibold">${esc(l.company_name)}</p>
            <p class="text-sm text-steel">${esc([l.contact_name, l.source].filter(Boolean).join(", ") || "-")}</p>
            ${l.notes ? `<p class="text-sm text-steel mt-1 whitespace-pre-line">${esc(l.notes)}</p>` : ""}
          </td>
          <td>${esc(l.sales_name || `#${l.sales_id}`)}</td>
          <td>${badge("lead", l.stage)}</td>
          <td class="whitespace-nowrap">${fmtDate(l.created_at)}</td>
          <td><div class="flex flex-wrap gap-2 justify-end">${stageActions(l)}</div></td>
        </tr>`).join("") : emptyRow(5, "Belum ada lead. Tambahkan calon pelanggan pertama.");
    } catch (err) {
      rows.innerHTML = emptyRow(5, `<span class="text-danger">${esc(err.message)}</span>`);
    }
  }

  let timer;
  form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 300); });
  form.addEventListener("submit", (e) => { e.preventDefault(); load(); });

  const saveLead = async (lead) => {
    const workload = await api.get("/sales-workload").catch(() => []);
    openForm({
    title: lead ? `Ubah lead ${lead.company_name}` : "Tambah lead",
    submitText: lead ? "Simpan perubahan" : "Tambah lead",
    wide: true,
    body: leadFields(lead, sales, workload),
    onSubmit: async (v) => {
      if (!v.company_name) throw new Error("Nama perusahaan wajib diisi");
      if (!v.sales_id) throw new Error("Pilih sales penanggung jawab");
      if (lead) await api.put(`/leads/${lead.id}`, v);
      else await api.post("/leads", v);
      toast(lead ? "Lead disimpan" : "Lead ditambahkan");
      load();
    },
    });
  };

  app.querySelector("#add").addEventListener("click", () => {
    if (!sales.length) { toast("Daftar sales dari HRM belum tersedia", "error"); return; }
    saveLead(null);
  });
  on(rows, "[data-edit]", (btn) => saveLead(leads.find((l) => l.id === Number(btn.dataset.edit))));

  on(rows, "[data-stage]", (btn) => {
    const lead = leads.find((l) => l.id === Number(btn.dataset.id));
    const stage = btn.dataset.stage;
    const texts = {
      NEGOTIATION: ["Mulai negosiasi", "Catatan negosiasi (opsional)"],
      WON: ["Tandai deal", "Catatan kesepakatan (opsional)"],
      LOST: ["Tandai gagal", "Alasan gagal"],
    };
    openForm({
      title: `${texts[stage][0]}: ${lead.company_name}`,
      submitText: texts[stage][0],
      body: field(texts[stage][1], `<textarea class="field" name="notes" rows="2"></textarea>`) +
        (stage === "WON" || stage === "LOST" ? `<p class="text-sm text-steel">Tahap ini adalah tahap akhir dan tidak bisa diubah lagi.</p>` : ""),
      onSubmit: async (v) => {
        await api.patch(`/leads/${lead.id}/stage`, { stage, notes: v.notes });
        toast(`Lead ${lead.company_name}: ${texts[stage][0].toLowerCase()}`);
        load();
      },
    });
  });

  on(rows, "[data-convert]", async (btn) => {
    const lead = leads.find((l) => l.id === Number(btn.dataset.convert));
    const customers = await runAction(() => api.get("/customers", { is_active: true }));
    if (!customers) return;
    openForm({
      title: `Jadikan pelanggan: ${lead.company_name}`,
      submitText: "Simpan sebagai pelanggan",
      body: `
        <div class="space-y-2">
          <label class="flex items-center gap-2"><input type="radio" name="mode" value="new" checked> Buat pelanggan baru dari data lead</label>
          <label class="flex items-center gap-2"><input type="radio" name="mode" value="existing"> Hubungkan ke pelanggan yang sudah ada</label>
        </div>
        <div data-mode="new" class="space-y-4">
          ${field("Jenis", `<select class="field" name="customer_type">${options("customerType", "B2B")}</select>`)}
          ${field("Limit kredit (Rp)", `<input class="field" name="credit_limit" type="number" min="0" step="1000" data-type="number" value="0">`)}
          ${field("Alamat", `<textarea class="field" name="address" rows="2"></textarea>`)}
          <p class="text-sm text-steel">Nama perusahaan, telepon, dan email diambil dari lead. ${lead.contact_name ? `${esc(lead.contact_name)} menjadi kontak utama.` : ""}</p>
        </div>
        <div data-mode="existing" class="hidden">
          ${field("Pelanggan", `<select class="field" name="existing_customer_id" data-type="number">
            ${customers.map((c) => `<option value="${c.id}">${esc(c.code)} ${esc(c.name)}</option>`).join("")}</select>`)}
        </div>`,
      onOpen: (f) => {
        f.addEventListener("change", (e) => {
          if (e.target.name !== "mode") return;
          f.querySelectorAll("[data-mode]").forEach((el) =>
            el.classList.toggle("hidden", el.dataset.mode !== e.target.value));
        });
      },
      onSubmit: async (v) => {
        const body = v.mode === "existing"
          ? { existing_customer_id: v.existing_customer_id }
          : { customer_type: v.customer_type, credit_limit: v.credit_limit ?? 0, address: v.address };
        const customer = await api.post(`/leads/${lead.id}/convert`, body);
        toast(`${customer.name} tersimpan sebagai pelanggan ${customer.code}`);
        load();
      },
    });
  });

  await load();
}
