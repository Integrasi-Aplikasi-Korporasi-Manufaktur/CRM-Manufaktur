import { api } from "../api.js";
import { avatar, donutGauge, esc, icon, kpiCard, label, mount, pageHeader, panel, rupiah, toast } from "../ui.js";

const ORDER_STAGES = [
  { key: "DRAFT", bar: "bg-slate-400", dot: "bg-slate-400" },
  { key: "CONFIRMED", bar: "bg-blue-400", dot: "bg-blue-400" },
  { key: "IN_PRODUCTION", bar: "bg-blue-600", dot: "bg-blue-600" },
  { key: "READY_TO_SHIP", bar: "bg-brand", dot: "bg-brand" },
  { key: "SHIPPED", bar: "bg-amber-500", dot: "bg-amber-500" },
  { key: "COMPLETED", bar: "bg-emerald-600", dot: "bg-emerald-600" },
];

function orderFlowBars(byStatus) {
  const stages = [...ORDER_STAGES];
  if ((byStatus.CANCELLED || 0) > 0) {
    stages.push({ key: "CANCELLED", bar: "bg-red-500", dot: "bg-red-500" });
  }
  const max = Math.max(...stages.map((s) => byStatus[s.key] || 0), 1);
  const total = stages.reduce((acc, s) => acc + (byStatus[s.key] || 0), 0);

  return `
    <div class="space-y-3">
      ${stages.map((s) => {
        const val = byStatus[s.key] || 0;
        const pct = total ? Math.max((val / max) * 100, val ? 4 : 0) : 0;
        return `
          <div>
            <div class="flex items-center justify-between text-sm mb-1">
              <span class="flex items-center gap-2 text-ink">
                <span class="w-2 h-2 rounded-full ${s.dot}"></span>${esc(label("order", s.key))}
              </span>
              <span class="font-semibold tabular-nums ${val ? "text-ink" : "text-slate-400"}">${val}</span>
            </div>
            <div class="h-2 bg-slate-100 rounded-full overflow-hidden">
              <div class="h-full ${s.bar} rounded-full" style="width:${pct}%"></div>
            </div>
          </div>`;
      }).join("")}
    </div>`;
}

function salesRanking(rows) {
  if (!rows.length) {
    return `
      <div class="py-10 text-center text-steel text-sm">
        <p>Belum ada pesanan yang dikonfirmasi.</p>
        <a href="#/quotations/new" class="inline-flex items-center gap-1 text-brand font-medium hover:underline mt-2">Buat quotation ${icon("arrowRight", "w-3.5 h-3.5")}</a>
      </div>`;
  }
  const max = Math.max(...rows.map((r) => r.total_sales), 1);
  return `
    <div class="divide-y divide-slate-100">
      ${rows.map((s, i) => {
        const name = s.sales_name || `Sales #${s.sales_id}`;
        const pct = Math.max((s.total_sales / max) * 100, 4);
        return `
          <div class="py-3 first:pt-0 last:pb-0">
            <div class="flex items-center justify-between gap-3 mb-1.5">
              <div class="flex items-center gap-2.5 min-w-0">
                <span class="text-xs font-semibold text-steel w-5 tabular-nums">${i + 1}.</span>
                ${avatar(name, "sm", s.sales_id)}
                <div class="min-w-0">
                  <p class="font-medium text-sm text-ink truncate">${esc(name)}</p>
                  <p class="text-xs text-steel">${s.order_count} pesanan dikonfirmasi</p>
                </div>
              </div>
              <p class="font-semibold text-sm text-ink tabular-nums whitespace-nowrap">${rupiah(s.total_sales)}</p>
            </div>
            <div class="h-1.5 bg-slate-100 rounded-full overflow-hidden ml-7">
              <div class="h-full bg-brand rounded-full" style="width:${pct}%"></div>
            </div>
          </div>`;
      }).join("")}
    </div>`;
}

function leadDistribution(lc) {
  const stages = [
    { name: "Baru", val: lc.new, bar: "bg-slate-400" },
    { name: "Negosiasi", val: lc.negotiation, bar: "bg-brand" },
    { name: "Deal", val: lc.won, bar: "bg-emerald-600" },
    { name: "Gagal", val: lc.lost, bar: "bg-red-500" },
  ];
  const total = lc.total_leads || 0;
  return `
    <div class="h-2.5 rounded-full bg-slate-100 overflow-hidden flex gap-0.5 mb-4">
      ${total ? stages.filter((s) => s.val > 0).map((s) =>
        `<div class="${s.bar} h-full" style="width:${(s.val / total) * 100}%" title="${s.name}: ${s.val}"></div>`
      ).join("") : `<div class="w-full h-full bg-slate-200"></div>`}
    </div>
    <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
      ${stages.map((s) => `
        <div class="rounded-lg border border-line bg-slate-50/60 p-3">
          <div class="flex items-center gap-1.5 text-xs font-medium text-steel">
            <span class="w-2 h-2 rounded-full ${s.bar}"></span>${s.name}
          </div>
          <p class="text-xl font-bold text-ink mt-1 tabular-nums">${s.val}</p>
          <p class="text-[11px] text-steel">${total ? Math.round((s.val / total) * 100) : 0}%</p>
        </div>`).join("")}
    </div>`;
}

function complaintSummary(byPriority, totalOpen) {
  const cards = [
    { key: "HIGH", label: "Tinggi", accent: "border-l-red-600", num: "text-red-700" },
    { key: "MEDIUM", label: "Sedang", accent: "border-l-amber-500", num: "text-amber-700" },
    { key: "LOW", label: "Rendah", accent: "border-l-slate-400", num: "text-slate-700" },
  ];
  return `
    <div class="grid grid-cols-3 gap-3">
      ${cards.map((c) => `
        <div class="rounded-lg border border-line border-l-[3px] ${c.accent} bg-slate-50/50 p-3.5">
          <span class="text-xs font-medium text-steel">${c.label}</span>
          <p class="text-2xl font-bold mt-1.5 tabular-nums ${c.num}">${byPriority[c.key] || 0}</p>
        </div>`).join("")}
    </div>
    <div class="mt-4 pt-3.5 border-t border-slate-100 flex items-center justify-between gap-2 text-sm">
      <span class="text-steel">${totalOpen ? `${totalOpen} komplain menunggu penyelesaian` : "Tidak ada komplain terbuka"}</span>
      <a href="#/complaints" class="inline-flex items-center gap-1 font-medium text-brand hover:underline">
        Lihat komplain ${icon("arrowRight", "w-3.5 h-3.5")}
      </a>
    </div>`;
}

export async function renderDashboard(container, filters = {}) {
  const [data, workload] = await Promise.all([
    api.get("/dashboard/summary", filters),
    api.get("/sales-workload").catch(() => []),
  ]);
  const lc = data.lead_conversion;
  const paidRate = data.total_sales > 0 ? Math.min(100, Math.round((data.total_paid / data.total_sales) * 100)) : 0;
  const hasFilter = Boolean(filters.date_from || filters.date_to);

  const app = mount(container, `
    ${pageHeader("Dashboard", "Ringkasan penjualan, pesanan, dan aktivitas tim sales.", `
      <form id="period" class="flex flex-wrap items-center gap-2">
        <input type="date" name="date_from" class="field w-auto text-xs py-1.5" aria-label="Dari tanggal" value="${esc(filters.date_from || "")}">
        <span class="text-xs text-steel">s.d.</span>
        <input type="date" name="date_to" class="field w-auto text-xs py-1.5" aria-label="Sampai tanggal" value="${esc(filters.date_to || "")}">
        <button class="btn btn-secondary btn-sm" type="submit">Terapkan</button>
        ${hasFilter ? `<button class="btn btn-secondary btn-sm" type="button" id="reset-period">Reset</button>` : ""}
      </form>`)}

    <!-- 5 Metrik Utama -->
    <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4 mb-6">
      ${kpiCard({
        title: "Penjualan Dikonfirmasi",
        value: rupiah(data.total_sales),
        note: "Total pesanan CONFIRMED ke atas",
        tone: "brand",
      })}
      ${kpiCard({
        title: "Sudah Lunas",
        value: rupiah(data.total_paid),
        note: `${paidRate}% dari total penjualan`,
        tone: "ok",
        extra: `<div class="mt-2 h-1.5 bg-slate-100 rounded-full overflow-hidden"><div class="h-full bg-emerald-600 rounded-full" style="width:${paidRate}%"></div></div>`,
      })}
      ${kpiCard({
        title: "Total Pesanan",
        value: data.total_orders,
        note: `${data.orders_by_status.COMPLETED || 0} selesai, ${data.orders_by_status.DRAFT || 0} draft`,
      })}
      ${kpiCard({
        title: "Komplain Terbuka",
        value: data.open_complaints,
        note: data.open_complaints ? `${data.open_complaints_by_priority.HIGH || 0} prioritas tinggi` : "Semua tertangani",
        tone: data.open_complaints ? "danger" : "neutral",
      })}
      <div class="kpi-card flex items-center justify-between gap-2">
        <div class="min-w-0">
          <p class="text-xs font-medium text-steel">Konversi Lead</p>
          <p class="text-xl sm:text-2xl font-bold text-ink mt-1 tabular-nums">${lc.conversion_rate.toLocaleString("id-ID")}%</p>
          <p class="text-xs text-steel mt-1">${lc.won} deal / ${lc.won + lc.lost} selesai</p>
        </div>
        ${donutGauge(lc.conversion_rate, { size: 48, stroke: 5, color: "#1B52A4" })}
      </div>
    </div>

    <!-- Beban Sales Saat Ini -->
    ${panel(`
      <div class="px-5 py-4 border-b border-line flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h2 class="text-base font-semibold text-ink">Beban Sales Saat Ini</h2>
          <p class="text-xs text-steel mt-0.5">Pekerjaan aktif saat ini (tidak dipengaruhi filter tanggal). Satu perusahaan dihitung sekali pada customer aktif.</p>
        </div>
        <a href="#/manpower" class="text-xs font-medium text-brand hover:underline shrink-0">Permintaan tenaga kerja →</a>
      </div>
      ${workload.length ? `<div class="overflow-x-auto"><table class="data-table">
        <thead><tr>
          <th>Sales</th>
          <th class="num">Customer Aktif</th>
          <th class="num">Lead Berjalan</th>
          <th class="num">Quotation Menunggu</th>
          <th class="num">Pesanan Berjalan</th>
        </tr></thead>
        <tbody>${workload.map((w) => {
          const name = w.sales_name || `Sales #${w.sales_id}`;
          return `
            <tr>
              <td>
                <div class="flex items-center gap-2.5">
                  ${avatar(name, "sm", w.sales_id)}
                  <div>
                    <p class="font-medium text-ink">${esc(name)}</p>
                    <p class="text-xs text-steel font-mono">${esc(w.sales_id)}</p>
                  </div>
                </div>
              </td>
              <td class="num font-semibold text-brand">${w.active_customers}</td>
              <td class="num text-ink">${w.open_leads}</td>
              <td class="num text-ink">${w.pending_quotations}</td>
              <td class="num text-ink">${w.open_orders}</td>
            </tr>`;
        }).join("")}</tbody></table></div>`
        : `<p class="text-steel text-sm py-8 text-center">Data sales dari HRM belum bisa dimuat.</p>`}
    `, "mb-6 overflow-hidden")}

    <!-- 4 Panel Ringkasan -->
    <div class="grid lg:grid-cols-2 gap-6">
      ${panel(`
        <div class="p-5">
          <div class="flex items-center justify-between gap-2 mb-4">
            <div>
              <h2 class="text-base font-semibold text-ink">Pesanan per Status</h2>
              <p class="text-xs text-steel mt-0.5">Urutan alur Sales Order.</p>
            </div>
            <a href="#/sales-orders" class="text-xs font-medium text-brand hover:underline">Semua pesanan</a>
          </div>
          ${orderFlowBars(data.orders_by_status)}
        </div>`)}

      ${panel(`
        <div class="p-5">
          <div class="mb-4">
            <h2 class="text-base font-semibold text-ink">Penjualan per Sales</h2>
            <p class="text-xs text-steel mt-0.5">Nilai pesanan yang sudah dikonfirmasi.</p>
          </div>
          ${salesRanking(data.sales_performance)}
        </div>`)}

      ${panel(`
        <div class="p-5">
          <div class="flex items-center justify-between gap-2 mb-4">
            <div>
              <h2 class="text-base font-semibold text-ink">Distribusi Lead</h2>
              <p class="text-xs text-steel mt-0.5">${lc.total_leads} lead tercatat.</p>
            </div>
            <a href="#/leads" class="text-xs font-medium text-brand hover:underline">Buka papan lead</a>
          </div>
          ${leadDistribution(lc)}
        </div>`)}

      ${panel(`
        <div class="p-5">
          <div class="mb-4">
            <h2 class="text-base font-semibold text-ink">Komplain Terbuka per Prioritas</h2>
            <p class="text-xs text-steel mt-0.5">Keluhan yang belum berstatus selesai.</p>
          </div>
          ${complaintSummary(data.open_complaints_by_priority, data.open_complaints)}
        </div>`)}
    </div>
  `);

  const form = app.querySelector("#period");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    renderDashboard(container, { date_from: form.date_from.value, date_to: form.date_to.value })
      .catch((err) => toast(err.message, "error"));
  });
  const reset = app.querySelector("#reset-period");
  if (reset) reset.addEventListener("click", () => renderDashboard(container, {}));
}
