import { api } from "../api.js";
import { getDemoKeys } from "../config.js";
import {
  badge, emptyRow, esc, field, fmtDateTime, icon, kpiCard, mount, on, openForm, options,
  pageHeader, panel, rupiah, rupiahCompact, runAction, toast,
} from "../ui.js";

export async function renderManpower(container) {
  const app = mount(container, `
    ${pageHeader("Permintaan Tenaga Kerja",
      "Ajukan tambahan karyawan ke HRM. HRM mengecek anggaran ke Keuangan, lalu membuka lowongan atau menolak.",
      `<button class="btn btn-primary" id="add">${icon("plus", "w-4 h-4")} Buat permintaan</button>`)}

    <div id="kpi-row" class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5"></div>

    <div class="surface-card p-3.5 mb-5">
      <form id="filters" class="flex flex-wrap items-center gap-2.5">
        <select class="field w-auto" name="hrm_status">${options("manpower", "", { blank: "Semua status HRM" })}</select>
      </form>
    </div>

    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Permintaan &amp; Posisi</th><th class="num">Jumlah</th><th class="num">Estimasi Biaya/Bln</th><th>Status HRM</th><th>Pengiriman</th><th></th></tr></thead>
      <tbody id="rows"><tr><td colspan="6" class="text-center text-steel py-10">Memuat…</td></tr></tbody>
    </table></div>`, "overflow-hidden")}
  `);

  const form = app.querySelector("#filters");
  const kpiRow = app.querySelector("#kpi-row");
  const rows = app.querySelector("#rows");

  function renderKpis(list) {
    const waiting = list.filter((m) => ["BELUM_CEK", "PENDING_APPROVAL"].includes(m.hrm_status)).length;
    const approved = list.filter((m) => ["OPEN", "FILLED"].includes(m.hrm_status)).length;
    const totalBudget = list.filter((m) => m.hrm_status !== "REJECTED")
      .reduce((s, m) => s + (m.total_monthly_cost || 0), 0);
    const totalHeadcount = list.reduce((s, m) => s + (m.quantity || 0), 0);

    kpiRow.innerHTML = `
      ${kpiCard({ title: "Total Permintaan", value: list.length, note: `${totalHeadcount} total orang diajukan`, iconName: "manpower", tone: "teal" })}
      ${kpiCard({ title: "Menunggu Anggaran", value: waiting, note: "Sedang dicek HRM & Keuangan", iconName: "info", tone: waiting ? "amber" : "emerald" })}
      ${kpiCard({ title: "Disetujui / Terisi", value: approved, note: "Lowongan OPEN atau FILLED", iconName: "checkCircle", tone: "emerald" })}
      ${kpiCard({ title: "Estimasi Biaya/Bln", value: rupiahCompact(totalBudget), note: rupiah(totalBudget), iconName: "wallet", tone: "violet" })}
    `;
  }

  function actions(m) {
    if (!m.sent_to_hrm) return `<button class="btn btn-primary btn-sm" data-send="${m.id}">Kirim ke HRM</button>`;
    const sim = ["REJECTED", "FILLED", "CLOSED"].includes(m.hrm_status) ? ""
      : `<button class="btn btn-secondary btn-sm" data-hrm-sim="${m.id}" data-code="${esc(m.request_code)}" title="Untuk demo: berperan sebagai HRM">${icon("sparkles", "w-3.5 h-3.5")} Simulasi HRM</button>`;
    return `<button class="btn btn-secondary btn-sm" data-sync="${m.id}">${icon("refresh", "w-3.5 h-3.5")} Baca HRM</button>${sim}`;
  }

  async function load() {
    try {
      const list = await api.get("/manpower-requests", Object.fromEntries(new FormData(form)));
      renderKpis(list);
      rows.innerHTML = list.length ? list.map((m) => `
        <tr>
          <td class="max-w-sm">
            <div class="flex flex-wrap items-center gap-2">
              <span class="font-mono font-bold text-xs px-2 py-0.5 rounded bg-petrol-light/70 text-petrol-dark">${esc(m.request_code)}</span>
              <span class="text-xs font-semibold px-2 py-0.5 rounded bg-slate-100 text-steel">${esc(m.department)}</span>
            </div>
            <p class="font-semibold text-ink mt-1.5">${esc(m.position)}</p>
            ${m.reason ? `<p class="text-xs text-steel mt-0.5">${esc(m.reason)}</p>` : ""}
          </td>
          <td class="num whitespace-nowrap"><span class="inline-flex items-center px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 text-xs font-bold">${m.quantity} orang</span></td>
          <td class="num whitespace-nowrap">
            <p class="font-display font-bold text-ink">${rupiah(m.total_monthly_cost)}</p>
            <p class="text-xs text-steel">${rupiah(m.estimated_salary)} / orang</p>
          </td>
          <td>
            ${m.hrm_status ? badge("manpower", m.hrm_status) : "-"}
            ${m.finance_reference ? `<p class="text-xs font-mono text-steel mt-1">Ref. Keuangan: ${esc(m.finance_reference)}</p>` : ""}
            <p class="text-xs text-slate-400 mt-1">${fmtDateTime(m.updated_at)}</p>
          </td>
          <td class="text-xs">
            ${m.sent_to_hrm
              ? `<span class="inline-flex items-center gap-1 font-semibold text-emerald-700">${icon("checkCircle", "w-3.5 h-3.5")} Terkirim</span>
                 <p class="font-mono text-steel mt-0.5">${esc(m.hrm_reference_id || "")}</p>`
              : `<span class="font-semibold text-amber-700">Belum terkirim</span>`}
          </td>
          <td><div class="flex flex-wrap justify-end gap-1.5">${actions(m)}</div></td>
        </tr>`).join("") : emptyRow(6, "Belum ada permintaan tenaga kerja.");
    } catch (err) {
      rows.innerHTML = emptyRow(6, `<span class="text-rose-600">${esc(err.message)}</span>`);
    }
  }
  form.addEventListener("change", load);

  app.querySelector("#add").addEventListener("click", () => {
    openForm({
      title: "Permintaan tenaga kerja ke HRM",
      submitText: "Kirim ke HRM",
      wide: true,
      body: `
        <div class="grid sm:grid-cols-2 gap-4">
          ${field("Posisi", `<input class="field" name="position" required placeholder="Misal: Staf Sales">`)}
          ${field("Departemen", `<input class="field" name="department" value="Sales" required>`)}
          ${field("Jumlah orang", `<input class="field" name="quantity" type="number" min="1" max="100" data-type="number" value="1" required>`)}
          ${field("Estimasi gaji per orang per bulan (Rp)", `<input class="field" name="estimated_salary" type="number" min="1" step="100000" data-type="number" required>`,
            "Keuangan menilai total biaya per bulan = jumlah orang x estimasi gaji.")}
        </div>
        ${field("Alasan kebutuhan", `<textarea class="field" name="reason" rows="2" placeholder="Misal: ekspansi area distribusi Jawa Timur"></textarea>`)}
        ${field("Diminta oleh", `<input class="field" name="requested_by" placeholder="Nama peminta (opsional)">`)}`,
      onSubmit: async (v) => {
        if (!v.position) throw new Error("Posisi wajib diisi");
        if (!v.quantity || v.quantity < 1) throw new Error("Jumlah orang minimal 1");
        if (!v.estimated_salary || v.estimated_salary < 1) throw new Error("Isi estimasi gaji");
        const body = { ...v };
        if (!body.reason) delete body.reason;
        if (!body.requested_by) delete body.requested_by;
        const m = await api.post("/manpower-requests", body);
        toast(m.send_error ? "Permintaan tersimpan, tetapi belum terkirim ke HRM" : "Permintaan terkirim ke HRM",
          m.send_error ? "warn" : "ok");
        load();
      },
    });
  });

  on(rows, "[data-send]", async (btn) => {
    btn.disabled = true;
    await runAction(() => api.post(`/manpower-requests/${btn.dataset.send}/send`), "Permintaan terkirim ke HRM");
    load();
  });

  on(rows, "[data-hrm-sim]", (btn) => {
    openForm({
      title: `Simulasi HRM: ${btn.dataset.code}`,
      submitText: "Kirim status",
      body: field("Status dari HRM", `<select class="field" name="status">${options("manpower", "OPEN")}</select>`),
      onSubmit: async (v) => {
        await api.patch(`/manpower-requests/${btn.dataset.code}/status`, { status: v.status },
          { "X-API-Key": getDemoKeys().HRM });
        toast("Status dari HRM diterima");
        load();
      },
    });
  });

  on(rows, "[data-sync]", async (btn) => {
    btn.disabled = true;
    const m = await runAction(() => api.post(`/manpower-requests/${btn.dataset.sync}/sync-hrm`));
    if (m) toast(`Status di HRM: ${m.hrm_status || "-"}`);
    load();
  });

  await load();
}
