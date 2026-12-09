import { api } from "../api.js";
import {
  avatar, badge, emptyRow, esc, field, fmtDate, icon, mount, on, openForm, options, pageHeader,
  panel, runAction, toast,
} from "../ui.js";

const STAGES = [
  { key: "NEW", title: "Baru", dot: "bg-sky-500", ring: "border-t-sky-500", empty: "Belum ada prospek baru." },
  { key: "NEGOTIATION", title: "Negosiasi", dot: "bg-indigo-500", ring: "border-t-indigo-500", empty: "Tidak ada yang sedang negosiasi." },
  { key: "WON", title: "Deal", dot: "bg-emerald-500", ring: "border-t-emerald-500", empty: "Belum ada lead yang deal." },
  { key: "LOST", title: "Gagal", dot: "bg-rose-500", ring: "border-t-rose-500", empty: "Tidak ada lead gagal." },
];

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
      ${field("Sales penanggung jawab", `<select class="field" name="sales_id" required>${salesOptions(salesWithLoad, l.sales_id)}</select>`, "Daftar dari modul HRM beserta jumlah customer aktif.")}
    </div>
    ${field("Catatan", `<textarea class="field" name="notes" rows="2">${esc(l.notes)}</textarea>`)}`;
}

function stageActions(l) {
  const btn = (stage, text, cls = "btn-secondary") =>
    `<button class="btn ${cls} btn-sm" data-stage="${stage}" data-id="${l.id}">${text}</button>`;
  if (l.stage === "NEW") {
    return btn("NEGOTIATION", "Mulai negosiasi", "btn-primary") +
      btn("LOST", "Gagal", "btn-danger") +
      `<button class="btn btn-secondary btn-sm" data-edit="${l.id}">Ubah</button>`;
  }
  if (l.stage === "NEGOTIATION") {
    return btn("WON", "Deal", "btn-primary") +
      btn("LOST", "Gagal", "btn-danger") +
      `<button class="btn btn-secondary btn-sm" data-edit="${l.id}">Ubah</button>`;
  }
  if (l.stage === "WON" && !l.customer_id) {
    return `<button class="btn btn-primary btn-sm" data-convert="${l.id}">Jadikan pelanggan</button>`;
  }
  if (l.stage === "WON") {
    return `<a class="btn btn-secondary btn-sm" href="#/customers/${l.customer_id}">Pelanggan</a>
            <a class="btn btn-primary btn-sm" href="#/quotations/new?customer_id=${l.customer_id}&lead_id=${l.id}">Buat quotation</a>`;
  }
  return "";
}

export async function renderLeads(container) {
  const sales = await api.get("/sales-staff").catch(() => []);
  let viewMode = "kanban";
  let activeStage = "";
  let leads = [];

  const app = mount(container, `
    ${pageHeader("Lead & Pipeline", "Kelola calon pelanggan dari prospek awal hingga deal dan konversi ke quotation.",
      `<button class="btn btn-primary" id="add">${icon("plus", "w-4 h-4")} Tambah lead</button>`)}

    ${sales.length ? "" : `
      <div class="mb-5 rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-800 flex items-center gap-2.5">
        ${icon("complaints", "w-4 h-4")}
        <span>Daftar sales dari HRM tidak bisa dimuat. Lead baru belum bisa ditambahkan.</span>
      </div>`}

    <!-- Stage Filter Tabs -->
    <div id="stage-tabs" class="flex flex-wrap gap-2 mb-4"></div>

    <!-- Search, Sales Filter, View Switch -->
    <div class="surface-card p-3.5 mb-5 flex flex-col md:flex-row md:items-center justify-between gap-3">
      <form id="filters" class="flex flex-wrap items-center gap-2.5 flex-1">
        <div class="relative flex-1 min-w-[200px] max-w-xs">
          <span class="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none">${icon("search", "w-4 h-4")}</span>
          <input class="field pl-9" name="search" placeholder="Cari perusahaan atau kontak…">
        </div>
        <select class="field w-auto" name="sales_id">
          <option value="">Semua sales</option>${salesOptions(sales)}
        </select>
      </form>
      <div class="view-switch self-start md:self-auto" role="group" aria-label="Mode tampilan">
        <button type="button" data-view="kanban" class="active">${icon("kanban", "w-3.5 h-3.5")} Kanban</button>
        <button type="button" data-view="table">${icon("table", "w-3.5 h-3.5")} Tabel</button>
      </div>
    </div>

    <div id="content-area"></div>
  `);

  const form = app.querySelector("#filters");
  const tabsEl = app.querySelector("#stage-tabs");
  const contentArea = app.querySelector("#content-area");

  function renderTabs(allLeads) {
    const counts = { "": allLeads.length, NEW: 0, NEGOTIATION: 0, WON: 0, LOST: 0 };
    allLeads.forEach((l) => { if (counts[l.stage] !== undefined) counts[l.stage]++; });
    const items = [["", "Semua Tahap"], ...STAGES.map((s) => [s.key, s.title])];
    tabsEl.innerHTML = items.map(([key, title]) => `
      <button type="button" class="pill-tab ${activeStage === key ? "active" : ""}" data-tab="${key}">
        <span>${title}</span>
        <span class="pill-count">${counts[key]}</span>
      </button>`).join("");
  }

  function renderKanban(list) {
    const cols = activeStage ? STAGES.filter((s) => s.key === activeStage) : STAGES;
    const gridCls = cols.length === 1 ? "grid-cols-1 max-w-xl" : "grid-cols-1 md:grid-cols-2 xl:grid-cols-4";
    contentArea.innerHTML = `
      <div class="grid ${gridCls} gap-4 items-start">
        ${cols.map((col) => {
          const colLeads = list.filter((l) => l.stage === col.key);
          return `
            <div class="kanban-col border-t-4 ${col.ring}">
              <div class="flex items-center justify-between px-1">
                <div class="flex items-center gap-2">
                  <span class="w-2.5 h-2.5 rounded-full ${col.dot}"></span>
                  <h2 class="font-display font-bold text-sm text-ink">${col.title}</h2>
                </div>
                <span class="text-xs font-bold px-2 py-0.5 rounded-full bg-white text-steel border border-slate-200 tabular-nums">${colLeads.length}</span>
              </div>

              ${colLeads.length ? colLeads.map((l) => {
                const sName = l.sales_name || `#${l.sales_id}`;
                const actions = stageActions(l);
                return `
                  <article class="kanban-card">
                    <div class="flex items-start justify-between gap-2">
                      <h3 class="font-display font-bold text-[0.95rem] text-ink leading-snug">${esc(l.company_name)}</h3>
                      ${l.source ? `<span class="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-slate-100 text-steel shrink-0">${esc(l.source)}</span>` : ""}
                    </div>
                    ${l.contact_name ? `<p class="text-xs text-steel mt-1 flex items-center gap-1.5">${icon("customers", "w-3.5 h-3.5 text-slate-400")}<span>${esc(l.contact_name)}</span></p>` : ""}
                    ${l.phone ? `<p class="text-xs text-steel mt-0.5 flex items-center gap-1.5">${icon("phone", "w-3.5 h-3.5 text-slate-400")}<span>${esc(l.phone)}</span></p>` : ""}
                    ${l.notes ? `<p class="text-xs text-slate-600 mt-2.5 bg-slate-50 rounded-lg p-2 border border-slate-100 whitespace-pre-line">${esc(l.notes)}</p>` : ""}

                    <div class="mt-3 pt-2.5 border-t border-slate-100 flex items-center justify-between gap-2 text-xs">
                      <span class="inline-flex items-center gap-1.5 font-medium text-ink min-w-0">
                        ${avatar(sName, "sm", l.sales_id)}
                        <span class="truncate">${esc(sName)}</span>
                      </span>
                      <span class="text-steel shrink-0">${fmtDate(l.created_at)}</span>
                    </div>

                    ${actions ? `<div class="mt-3 flex flex-wrap gap-1.5">${actions}</div>` : ""}
                  </article>`;
              }).join("") : `<p class="text-xs text-steel text-center py-8 px-2">${col.empty}</p>`}
            </div>`;
        }).join("")}
      </div>`;
  }

  function renderTable(list) {
    contentArea.innerHTML = panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Perusahaan &amp; Kontak</th><th>Sales</th><th>Tahap</th><th>Dibuat</th><th></th></tr></thead>
      <tbody>${list.length ? list.map((l) => {
        const sName = l.sales_name || `#${l.sales_id}`;
        return `
          <tr>
            <td class="max-w-sm">
              <p class="font-semibold text-ink">${esc(l.company_name)}</p>
              <p class="text-xs text-steel mt-0.5">${esc([l.contact_name, l.source].filter(Boolean).join(" • ") || "-")}</p>
              ${l.notes ? `<p class="text-xs text-slate-500 mt-1 whitespace-pre-line">${esc(l.notes)}</p>` : ""}
            </td>
            <td>
              <div class="flex items-center gap-2">
                ${avatar(sName, "sm", l.sales_id)}
                <span class="text-sm font-medium text-ink">${esc(sName)}</span>
              </div>
            </td>
            <td>${badge("lead", l.stage)}</td>
            <td class="whitespace-nowrap text-sm text-steel">${fmtDate(l.created_at)}</td>
            <td><div class="flex flex-wrap gap-1.5 justify-end">${stageActions(l)}</div></td>
          </tr>`;
      }).join("") : emptyRow(5, "Belum ada lead yang cocok dengan filter ini.")}
      </tbody>
    </table></div>`, "overflow-hidden");
  }

  function renderCurrentView() {
    const filtered = activeStage ? leads.filter((l) => l.stage === activeStage) : leads;
    if (viewMode === "kanban") renderKanban(filtered);
    else renderTable(filtered);
  }

  async function load() {
    const params = Object.fromEntries(new FormData(form));
    contentArea.innerHTML = panel(`<p class="text-center text-steel py-10 text-sm">Memuat pipeline lead…</p>`);
    try {
      leads = await api.get("/leads", params);
      renderTabs(leads);
      renderCurrentView();
    } catch (err) {
      contentArea.innerHTML = panel(`<p class="text-center text-rose-600 py-10 text-sm">${esc(err.message)}</p>`);
    }
  }

  let timer;
  form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 280); });
  form.addEventListener("change", load);
  form.addEventListener("submit", (e) => { e.preventDefault(); load(); });

  on(tabsEl, "[data-tab]", (btn) => {
    activeStage = btn.dataset.tab;
    renderTabs(leads);
    renderCurrentView();
  });

  on(app, "[data-view]", (btn) => {
    viewMode = btn.dataset.view;
    app.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("active", b === btn));
    renderCurrentView();
  });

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
  on(contentArea, "[data-edit]", (btn) => saveLead(leads.find((l) => l.id === Number(btn.dataset.edit))));

  on(contentArea, "[data-stage]", (btn) => {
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
        (stage === "WON" || stage === "LOST" ? `<p class="text-xs text-steel">Tahap ini adalah tahap akhir dan tidak bisa diubah lagi.</p>` : ""),
      onSubmit: async (v) => {
        await api.patch(`/leads/${lead.id}/stage`, { stage, notes: v.notes });
        toast(`Lead ${lead.company_name}: ${texts[stage][0].toLowerCase()}`);
        load();
      },
    });
  });

  on(contentArea, "[data-convert]", async (btn) => {
    const lead = leads.find((l) => l.id === Number(btn.dataset.convert));
    const customers = await runAction(() => api.get("/customers", { is_active: true }));
    if (!customers) return;
    openForm({
      title: `Jadikan pelanggan: ${lead.company_name}`,
      submitText: "Simpan sebagai pelanggan",
      body: `
        <div class="space-y-2 p-3 rounded-xl bg-slate-50 border border-slate-200">
          <label class="flex items-center gap-2 text-sm font-medium text-ink"><input type="radio" name="mode" value="new" checked> Buat pelanggan baru dari data lead</label>
          <label class="flex items-center gap-2 text-sm font-medium text-ink"><input type="radio" name="mode" value="existing"> Hubungkan ke pelanggan yang sudah ada</label>
        </div>
        <div data-mode="new" class="space-y-4">
          ${field("Jenis", `<select class="field" name="customer_type">${options("customerType", "B2B")}</select>`)}
          ${field("Limit kredit (Rp)", `<input class="field" name="credit_limit" type="number" min="0" step="1000" data-type="number" value="0">`)}
          ${field("Alamat", `<textarea class="field" name="address" rows="2"></textarea>`)}
          <p class="text-xs text-steel">Nama perusahaan, telepon, dan email diambil dari lead. ${lead.contact_name ? `${esc(lead.contact_name)} menjadi kontak utama.` : ""}</p>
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
