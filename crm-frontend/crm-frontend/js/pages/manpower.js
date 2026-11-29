import { api } from "../api.js";
import { getDemoKeys } from "../config.js";
import {
  badge, emptyRow, esc, field, fmtDateTime, mount, on, openForm, options, pageHeader, panel,
  rupiah, runAction, toast,
} from "../ui.js";

// Permintaan tenaga kerja ke HRM (proposal HRM bagian 2.4.1):
// CRM mengirim posisi, departemen, jumlah orang, dan estimasi gaji. HRM meminta persetujuan
// anggaran ke Keuangan, lalu lowongan OPEN atau anggaran REJECTED. CRM membaca hasilnya.
export async function renderManpower(container) {
  const app = mount(container, `
    ${pageHeader("Tenaga Kerja",
      "Permintaan tambahan karyawan ke HRM. HRM meminta persetujuan anggaran ke Keuangan, hasilnya dibaca dari sini.",
      `<button class="btn btn-primary" id="add">Buat permintaan</button>`)}
    <form id="filters" class="flex flex-wrap items-center gap-3 mb-4">
      <select class="field w-auto" name="hrm_status">${options("manpower", "", { blank: "Semua status" })}</select>
    </form>
    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Permintaan</th><th class="num">Jumlah</th><th class="num">Biaya per bulan</th><th>Status di HRM</th><th>Pengiriman</th><th></th></tr></thead>
      <tbody id="rows"><tr><td colspan="6" class="text-center text-steel py-8">Memuat…</td></tr></tbody>
    </table></div>`)}
  `);

  const form = app.querySelector("#filters");
  const rows = app.querySelector("#rows");

  function actions(m) {
    if (!m.sent_to_hrm) return `<button class="btn btn-primary btn-sm" data-send="${m.id}">Kirim ke HRM</button>`;
    const sim = ["REJECTED", "FILLED", "CLOSED"].includes(m.hrm_status) ? ""
      : `<button class="btn btn-secondary btn-sm" data-hrm-sim="${m.id}" data-code="${esc(m.request_code)}" title="Untuk demo: berperan sebagai HRM">Simulasi HRM</button>`;
    return `<button class="btn btn-secondary btn-sm" data-sync="${m.id}">Baca status dari HRM</button>${sim}`;
  }

  async function load() {
    try {
      const list = await api.get("/manpower-requests", Object.fromEntries(new FormData(form)));
      rows.innerHTML = list.length ? list.map((m) => `
        <tr>
          <td class="max-w-sm">
            <p class="font-semibold">${esc(m.request_code)}</p>
            <p>${esc(m.position)} <span class="text-steel">(${esc(m.department)})</span></p>
            ${m.reason ? `<p class="text-sm text-steel">${esc(m.reason)}</p>` : ""}
          </td>
          <td class="num">${m.quantity} orang</td>
          <td class="num">${rupiah(m.total_monthly_cost)}
            <p class="text-sm text-steel">${rupiah(m.estimated_salary)} per orang</p></td>
          <td>${m.hrm_status ? badge("manpower", m.hrm_status) : "-"}
            ${m.finance_reference ? `<p class="text-sm text-steel mt-1">Ref. Keuangan ${esc(m.finance_reference)}</p>` : ""}
            <p class="text-sm text-steel mt-1">${fmtDateTime(m.updated_at)}</p></td>
          <td class="text-sm">${m.sent_to_hrm ? `Terkirim<br><span class="text-steel">${esc(m.hrm_reference_id || "")}</span>`
            : `<span class="text-signal">Belum terkirim ke HRM</span>`}</td>
          <td><div class="flex flex-wrap justify-end gap-2">${actions(m)}</div></td>
        </tr>`).join("") : emptyRow(6, "Belum ada permintaan tenaga kerja.");
    } catch (err) {
      rows.innerHTML = emptyRow(6, `<span class="text-danger">${esc(err.message)}</span>`);
    }
  }
  form.addEventListener("change", load);

  app.querySelector("#add").addEventListener("click", () => {
    openForm({
      title: "Permintaan tenaga kerja ke HRM",
      submitText: "Kirim ke HRM",
      body: `
        <div class="grid sm:grid-cols-2 gap-4">
          ${field("Posisi", `<input class="field" name="position" required placeholder="Misal: Staf Sales">`)}
          ${field("Departemen", `<input class="field" name="department" value="Sales" required>`)}
          ${field("Jumlah orang", `<input class="field" name="quantity" type="number" min="1" max="100" data-type="number" value="1" required>`)}
          ${field("Estimasi gaji per orang per bulan (Rp)", `<input class="field" name="estimated_salary" type="number" min="1" step="100000" data-type="number" required>`,
            "Keuangan menilai total biaya per bulan = jumlah orang x estimasi gaji.")}
        </div>
        ${field("Alasan kebutuhan", `<textarea class="field" name="reason" rows="2"></textarea>`)}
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
