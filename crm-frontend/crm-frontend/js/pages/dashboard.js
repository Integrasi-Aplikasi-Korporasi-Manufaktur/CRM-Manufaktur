import { api } from "../api.js";
import { esc, label, pageHeader, panel, rupiah, toast } from "../ui.js";

const ORDER_FLOW = ["DRAFT", "CONFIRMED", "IN_PRODUCTION", "READY_TO_SHIP", "SHIPPED", "COMPLETED"];

// Batang horizontal satu warna (besaran), nilai ditulis sebagai teks di kolom kanan
function barList(rows, { format = (v) => v, emptyText }) {
  if (!rows.length) return `<p class="text-steel py-6 text-center">${emptyText}</p>`;
  const max = Math.max(...rows.map((r) => r.value), 0) || 1;
  return `
    <table class="w-full text-[0.95rem]">
      <tbody>
        ${rows.map((r) => `
          <tr title="${esc(r.name)}: ${esc(format(r.value))}">
            <th scope="row" class="text-left font-normal py-1.5 pr-3 whitespace-nowrap w-1 align-middle">${esc(r.name)}</th>
            <td class="py-1.5 align-middle">
              <div class="h-3 bg-[#EEF0EC] rounded-r">
                <div class="h-3 bg-petrol rounded-r" style="width:${r.value ? Math.max((r.value / max) * 100, 1.5) : 0}%"></div>
              </div>
            </td>
            <td class="py-1.5 pl-3 num whitespace-nowrap w-1 align-middle">${esc(format(r.value))}</td>
          </tr>`).join("")}
      </tbody>
    </table>`;
}

function figure(name, value, note = "") {
  return `
    <div class="px-5 py-4">
      <p class="text-steel">${esc(name)}</p>
      <p class="font-display text-2xl xl:text-[1.7rem] font-semibold mt-1 tabular-nums whitespace-nowrap">${value}</p>
      ${note ? `<p class="text-sm text-steel mt-0.5">${note}</p>` : ""}
    </div>`;
}

export async function renderDashboard(app, filters = {}) {
  const [data, workload] = await Promise.all([
    api.get("/dashboard/summary", filters),
    api.get("/sales-workload").catch(() => []),
  ]);
  const lc = data.lead_conversion;

  app.innerHTML = `
    ${pageHeader("Dashboard", "Ringkasan penjualan, pesanan, dan komplain.")}

    <form id="period" class="flex flex-wrap items-end gap-3 mb-6">
      <label><span class="label">Dari tanggal</span><input type="date" name="date_from" class="field" value="${esc(filters.date_from || "")}"></label>
      <label><span class="label">Sampai tanggal</span><input type="date" name="date_to" class="field" value="${esc(filters.date_to || "")}"></label>
      <button class="btn btn-secondary" type="submit">Terapkan</button>
      ${filters.date_from || filters.date_to ? `<button class="btn btn-secondary" type="button" id="reset-period">Semua waktu</button>` : ""}
    </form>

    ${panel(`
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1.5fr_1.5fr_1fr_1fr_1fr] divide-y lg:divide-y-0 lg:divide-x divide-line">
        ${figure("Penjualan", rupiah(data.total_sales), "pesanan yang dikonfirmasi")}
        ${figure("Sudah lunas", rupiah(data.total_paid))}
        ${figure("Pesanan", data.total_orders)}
        ${figure("Komplain terbuka", data.open_complaints,
          data.open_complaints ? `${data.open_complaints_by_priority.HIGH || 0} prioritas tinggi` : "")}
        ${figure("Konversi lead", `${lc.conversion_rate.toLocaleString("id-ID")}%`, `${lc.won} deal dari ${lc.won + lc.lost} lead selesai`)}
      </div>`, "mb-6")}

    ${panel(`
      <div class="p-5">
        <h2 class="font-display text-xl font-semibold">Beban sales saat ini</h2>
        <p class="text-sm text-steel mb-4">Yang masih berjalan (tidak terpengaruh filter tanggal). Satu perusahaan dihitung sekali di kolom customer aktif.</p>
        ${workload.length ? `<div class="overflow-x-auto"><table class="data-table">
          <thead><tr><th>Sales</th><th class="num">Customer aktif</th><th class="num">Lead berjalan</th><th class="num">Quotation menunggu</th><th class="num">Pesanan berjalan</th></tr></thead>
          <tbody>${workload.map((w) => `
            <tr><td>${esc(w.sales_name || `Sales #${w.sales_id}`)}</td><td class="num font-semibold">${w.active_customers}</td>
              <td class="num">${w.open_leads}</td><td class="num">${w.pending_quotations}</td><td class="num">${w.open_orders}</td></tr>`).join("")}
          </tbody></table></div>` : `<p class="text-steel py-6 text-center">Data sales belum bisa dimuat.</p>`}
      </div>`, "mb-6")}

    <div class="grid lg:grid-cols-2 gap-6">
      ${panel(`
        <div class="p-5">
          <h2 class="font-display text-xl font-semibold">Pesanan per status</h2>
          <p class="text-sm text-steel mb-4">Urut sesuai alur pesanan.</p>
          ${barList(ORDER_FLOW.map((s) => ({ name: label("order", s), value: data.orders_by_status[s] || 0 })),
            { emptyText: "Belum ada pesanan." })}
        </div>`)}

      ${panel(`
        <div class="p-5">
          <h2 class="font-display text-xl font-semibold">Penjualan per sales</h2>
          <p class="text-sm text-steel mb-4">Nilai pesanan yang dikonfirmasi.</p>
          ${barList(data.sales_performance.map((s) => ({
            name: s.sales_name || `Sales #${s.sales_id}`, value: s.total_sales,
          })), { format: rupiah, emptyText: "Belum ada pesanan yang dikonfirmasi." })}
        </div>`)}

      ${panel(`
        <div class="p-5">
          <h2 class="font-display text-xl font-semibold">Lead</h2>
          <p class="text-sm text-steel mb-4">${lc.total_leads} lead tercatat.</p>
          ${barList([
            { name: "Baru", value: lc.new }, { name: "Negosiasi", value: lc.negotiation },
            { name: "Deal", value: lc.won }, { name: "Gagal", value: lc.lost },
          ], { emptyText: "Belum ada lead." })}
        </div>`)}

      ${panel(`
        <div class="p-5">
          <h2 class="font-display text-xl font-semibold">Komplain terbuka per prioritas</h2>
          <p class="text-sm text-steel mb-4">Komplain yang belum selesai saat ini.</p>
          ${barList(["HIGH", "MEDIUM", "LOW"].map((p) => ({
            name: label("priority", p), value: data.open_complaints_by_priority[p] || 0,
          })), { emptyText: "Tidak ada komplain terbuka." })}
          <a href="#/complaints" class="inline-block mt-4 text-petrol font-semibold hover:underline">Lihat komplain</a>
        </div>`)}
    </div>
  `;

  const form = app.querySelector("#period");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    renderDashboard(app, { date_from: form.date_from.value, date_to: form.date_to.value })
      .catch((err) => toast(err.message, "error"));
  });
  const reset = app.querySelector("#reset-period");
  if (reset) reset.addEventListener("click", () => renderDashboard(app, {}));
}
