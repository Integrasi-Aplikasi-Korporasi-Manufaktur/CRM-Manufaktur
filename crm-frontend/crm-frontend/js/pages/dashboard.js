import { api } from "../api.js";
import { avatar, donutGauge, esc, icon, kpiCard, label, mount, panel, rupiah, toast } from "../ui.js";

const ORDER_STAGES = [
  { key: "DRAFT", bar: "bg-slate-400", dot: "bg-slate-400" },
  { key: "CONFIRMED", bar: "bg-sky-500", dot: "bg-sky-500" },
  { key: "IN_PRODUCTION", bar: "bg-indigo-500", dot: "bg-indigo-500" },
  { key: "READY_TO_SHIP", bar: "bg-teal-500", dot: "bg-teal-500" },
  { key: "SHIPPED", bar: "bg-amber-500", dot: "bg-amber-500" },
  { key: "COMPLETED", bar: "bg-emerald-500", dot: "bg-emerald-500" },
];

function orderFlowBars(byStatus) {
  const stages = [...ORDER_STAGES];
  if ((byStatus.CANCELLED || 0) > 0) {
    stages.push({ key: "CANCELLED", bar: "bg-rose-500", dot: "bg-rose-500" });
  }
  const max = Math.max(...stages.map((s) => byStatus[s.key] || 0), 1);
  const total = stages.reduce((acc, s) => acc + (byStatus[s.key] || 0), 0);

  return `
    <div class="space-y-3">
      ${stages.map((s) => {
        const val = byStatus[s.key] || 0;
        const pct = total ? Math.max((val / max) * 100, val ? 6 : 0) : 0;
        return `
          <div>
            <div class="flex items-center justify-between text-sm mb-1">
              <span class="flex items-center gap-2 font-medium text-ink">
                <span class="w-2 h-2 rounded-full ${s.dot}"></span>${esc(label("order", s.key))}
              </span>
              <span class="font-semibold tabular-nums ${val ? "text-ink" : "text-slate-400"}">${val}</span>
            </div>
            <div class="h-2.5 bg-slate-100 rounded-full overflow-hidden">
              <div class="h-full ${s.bar} rounded-full transition-all duration-500" style="width:${pct}%"></div>
            </div>
          </div>`;
      }).join("")}
    </div>`;
}

function salesLeaderboard(rows) {
  if (!rows.length) {
    return `
      <div class="py-10 text-center text-steel">
        <span class="w-11 h-11 rounded-2xl bg-slate-100 text-slate-400 inline-flex items-center justify-center mb-2">${icon("trending", "w-5 h-5")}</span>
        <p class="text-sm font-medium">Belum ada pesanan yang dikonfirmasi.</p>
        <a href="#/quotations/new" class="inline-flex items-center gap-1 text-xs font-semibold text-petrol hover:underline mt-2">Buat quotation pertama ${icon("arrowRight", "w-3.5 h-3.5")}</a>
      </div>`;
  }
  const max = Math.max(...rows.map((r) => r.total_sales), 1);
  const rankBadge = (i) => {
    const tones = [
      "bg-amber-100 text-amber-800 ring-amber-300",
      "bg-slate-200 text-slate-700 ring-slate-300",
      "bg-orange-100 text-orange-800 ring-orange-200",
    ];
    return `<span class="w-6 h-6 rounded-full text-xs font-bold inline-flex items-center justify-center ring-1 shrink-0 ${tones[i] || "bg-slate-100 text-steel ring-slate-200"}">#${i + 1}</span>`;
  };
  return `
    <div class="space-y-3.5">
      ${rows.map((s, i) => {
        const name = s.sales_name || `Sales #${s.sales_id}`;
        const pct = Math.max((s.total_sales / max) * 100, 5);
        return `
          <div class="p-3 rounded-xl bg-slate-50/80 border border-slate-100">
            <div class="flex items-center justify-between gap-3 mb-2">
              <div class="flex items-center gap-2.5 min-w-0">
                ${rankBadge(i)}
                ${avatar(name, "sm", s.sales_id)}
                <div class="min-w-0">
                  <p class="font-semibold text-sm text-ink truncate">${esc(name)}</p>
                  <p class="text-xs text-steel">${s.order_count} pesanan dikonfirmasi</p>
                </div>
              </div>
              <p class="font-display font-bold text-sm text-petrol-dark tabular-nums whitespace-nowrap">${rupiah(s.total_sales)}</p>
            </div>
            <div class="h-2 bg-slate-200/70 rounded-full overflow-hidden">
              <div class="h-full bg-gradient-to-r from-teal-500 to-cyan-500 rounded-full" style="width:${pct}%"></div>
            </div>
          </div>`;
      }).join("")}
    </div>`;
}

function leadFunnel(lc) {
  const stages = [
    { name: "Baru", val: lc.new, bg: "bg-sky-50 border-sky-100", text: "text-sky-700", bar: "bg-sky-500" },
    { name: "Negosiasi", val: lc.negotiation, bg: "bg-indigo-50 border-indigo-100", text: "text-indigo-700", bar: "bg-indigo-500" },
    { name: "Deal", val: lc.won, bg: "bg-emerald-50 border-emerald-100", text: "text-emerald-700", bar: "bg-emerald-500" },
    { name: "Gagal", val: lc.lost, bg: "bg-rose-50 border-rose-100", text: "text-rose-700", bar: "bg-rose-500" },
  ];
  const total = lc.total_leads || 0;
  return `
    <div class="h-3.5 rounded-full bg-slate-100 overflow-hidden flex gap-0.5 mb-5">
      ${total ? stages.filter((s) => s.val > 0).map((s) =>
        `<div class="${s.bar} h-full" style="width:${(s.val / total) * 100}%" title="${s.name}: ${s.val}"></div>`
      ).join("") : `<div class="w-full h-full bg-slate-200/70"></div>`}
    </div>
    <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
      ${stages.map((s) => `
        <div class="rounded-xl border p-3 ${s.bg}">
          <div class="flex items-center gap-1.5 text-xs font-semibold ${s.text}">
            <span class="w-2 h-2 rounded-full ${s.bar}"></span>${s.name}
          </div>
          <p class="font-display text-2xl font-extrabold text-ink mt-1 tabular-nums">${s.val}</p>
          <p class="text-[11px] text-steel">${total ? Math.round((s.val / total) * 100) : 0}%</p>
        </div>`).join("")}
    </div>`;
}

function complaintPriorityCards(byPriority, totalOpen) {
  const cards = [
    { key: "HIGH", label: "Prioritas Tinggi", wrap: "bg-rose-50/80 border-rose-200/80", num: "text-rose-700", dot: "bg-rose-500" },
    { key: "MEDIUM", label: "Prioritas Sedang", wrap: "bg-amber-50/80 border-amber-200/80", num: "text-amber-700", dot: "bg-amber-500" },
    { key: "LOW", label: "Prioritas Rendah", wrap: "bg-slate-50 border-slate-200", num: "text-slate-700", dot: "bg-slate-400" },
  ];
  return `
    <div class="grid grid-cols-3 gap-3">
      ${cards.map((c) => `
        <div class="rounded-xl border p-3.5 ${c.wrap}">
          <div class="flex items-center gap-1.5">
            <span class="w-2 h-2 rounded-full ${c.dot}"></span>
            <span class="text-xs font-semibold text-slate-600">${c.label.replace("Prioritas ", "")}</span>
          </div>
          <p class="font-display text-3xl font-extrabold mt-2 tabular-nums ${c.num}">${byPriority[c.key] || 0}</p>
        </div>`).join("")}
    </div>
    <div class="mt-4 pt-3.5 border-t border-slate-100 flex items-center justify-between gap-2 text-sm">
      <span class="text-steel">${totalOpen ? `${totalOpen} komplain menunggu penyelesaian` : "Semua komplain sudah selesai"}</span>
      <a href="#/complaints" class="inline-flex items-center gap-1 font-semibold text-petrol hover:text-petrol-dark">
        Kelola komplain ${icon("arrowRight", "w-4 h-4")}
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
  const periodLabel = hasFilter
    ? `${filters.date_from || "Awal"} s.d. ${filters.date_to || "Sekarang"}`
    : "Semua waktu";

  const app = mount(container, `
    <!-- Hero Banner -->
    <section class="hero-banner rounded-2xl p-6 md:p-7 text-white mb-6 shadow-lg shadow-slate-900/10">
      <div class="relative z-10 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-5">
        <div>
          <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-white/15 text-teal-100 border border-white/15 mb-2.5">
            ${icon("sparkles", "w-3.5 h-3.5")} PT Panata Jaya Mandiri • Periode: ${esc(periodLabel)}
          </span>
          <h1 class="font-display text-2xl md:text-3xl font-extrabold tracking-tight">Dashboard Penjualan &amp; Operasional CRM</h1>
          <p class="text-sm text-teal-100/80 mt-1.5 max-w-2xl">Pantau performa pipeline lead, pesanan manufaktur terintegrasi SCM, pelunasan Keuangan, dan beban tim sales HRM dalam satu layar.</p>
        </div>
        <div class="flex flex-wrap gap-2 shrink-0">
          <a href="#/leads" class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-sm font-semibold bg-white/12 hover:bg-white/20 text-white border border-white/15 transition-colors">
            ${icon("leads", "w-4 h-4")} Pipeline Lead
          </a>
          <a href="#/sales-orders" class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-sm font-semibold bg-white text-petrol-dark hover:bg-teal-50 shadow-sm transition-colors">
            ${icon("orders", "w-4 h-4")} Lihat Sales Order
          </a>
        </div>
      </div>

      <!-- Filter Periode -->
      <form id="period" class="relative z-10 mt-5 pt-4 border-t border-white/15 flex flex-wrap items-end gap-3">
        <label class="block">
          <span class="block text-[11px] font-semibold uppercase tracking-wider text-teal-100/75 mb-1">Dari tanggal</span>
          <input type="date" name="date_from" class="rounded-lg bg-white/95 text-ink px-3 py-1.5 text-sm border border-white/40 focus:outline-none focus:ring-2 focus:ring-teal-300" value="${esc(filters.date_from || "")}">
        </label>
        <label class="block">
          <span class="block text-[11px] font-semibold uppercase tracking-wider text-teal-100/75 mb-1">Sampai tanggal</span>
          <input type="date" name="date_to" class="rounded-lg bg-white/95 text-ink px-3 py-1.5 text-sm border border-white/40 focus:outline-none focus:ring-2 focus:ring-teal-300" value="${esc(filters.date_to || "")}">
        </label>
        <button class="px-4 py-1.5 rounded-lg text-sm font-semibold bg-teal-400 hover:bg-teal-300 text-slate-950 transition-colors cursor-pointer" type="submit">Terapkan Filter</button>
        ${hasFilter ? `<button class="px-3.5 py-1.5 rounded-lg text-sm font-semibold bg-white/15 hover:bg-white/25 text-white border border-white/20 transition-colors cursor-pointer" type="button" id="reset-period">Reset Semua Waktu</button>` : ""}
      </form>
    </section>

    <!-- 5 KPI Cards -->
    <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4 mb-6">
      ${kpiCard({
        title: "Penjualan",
        value: rupiah(data.total_sales),
        note: "Pesanan dikonfirmasi",
        iconName: "trending",
        tone: "teal",
      })}
      ${kpiCard({
        title: "Sudah Lunas",
        value: rupiah(data.total_paid),
        note: `${paidRate}% dari total penjualan`,
        iconName: "wallet",
        tone: "emerald",
        extra: `<div class="mt-2.5 h-1.5 bg-slate-100 rounded-full overflow-hidden"><div class="h-full bg-emerald-500 rounded-full" style="width:${paidRate}%"></div></div>`,
      })}
      ${kpiCard({
        title: "Total Pesanan",
        value: data.total_orders,
        note: `${data.orders_by_status.COMPLETED || 0} selesai • ${data.orders_by_status.DRAFT || 0} draft`,
        iconName: "orders",
        tone: "indigo",
      })}
      ${kpiCard({
        title: "Komplain Terbuka",
        value: data.open_complaints,
        note: data.open_complaints ? `${data.open_complaints_by_priority.HIGH || 0} prioritas tinggi` : "Semua tertangani",
        iconName: "complaints",
        tone: data.open_complaints ? "rose" : "emerald",
      })}
      <div class="kpi-card">
        <div class="absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-violet-500 to-purple-500"></div>
        <div class="flex items-center justify-between gap-2">
          <div class="min-w-0">
            <p class="text-xs font-semibold uppercase tracking-wider text-steel">Konversi Lead</p>
            <p class="font-display text-2xl font-extrabold text-ink mt-1.5 tabular-nums">${lc.conversion_rate.toLocaleString("id-ID")}%</p>
            <p class="text-xs text-steel mt-1">${lc.won} deal / ${lc.won + lc.lost} selesai</p>
          </div>
          ${donutGauge(lc.conversion_rate, { size: 56, stroke: 6, color: "#7C3AED" })}
        </div>
      </div>
    </div>

    <!-- Beban Sales Saat Ini -->
    ${panel(`
      <div class="px-5 py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h2 class="font-display text-lg font-bold text-ink">Beban Sales Saat Ini</h2>
          <p class="text-xs text-steel mt-0.5">Pekerjaan aktif saat ini (tidak terpengaruh filter tanggal). Satu perusahaan dihitung sekali di kolom customer aktif.</p>
        </div>
        <a href="#/manpower" class="inline-flex items-center gap-1.5 text-xs font-semibold text-petrol hover:underline shrink-0">
          ${icon("manpower", "w-3.5 h-3.5")} Ajukan tenaga kerja
        </a>
      </div>
      ${workload.length ? `<div class="overflow-x-auto"><table class="data-table">
        <thead><tr>
          <th>Sales (HRM)</th>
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
                <div class="flex items-center gap-3">
                  ${avatar(name, "sm", w.sales_id)}
                  <div>
                    <p class="font-semibold text-ink">${esc(name)}</p>
                    <p class="text-xs text-steel font-mono">${esc(w.sales_id)}</p>
                  </div>
                </div>
              </td>
              <td class="num"><span class="inline-flex items-center justify-center min-w-[2rem] px-2.5 py-0.5 rounded-full text-xs font-bold bg-petrol-light text-petrol-dark">${w.active_customers}</span></td>
              <td class="num font-semibold text-ink">${w.open_leads}</td>
              <td class="num font-semibold text-ink">${w.pending_quotations}</td>
              <td class="num font-semibold text-ink">${w.open_orders}</td>
            </tr>`;
        }).join("")}</tbody></table></div>`
        : `<p class="text-steel text-sm py-8 text-center">Data sales dari HRM belum bisa dimuat.</p>`}
    `, "mb-6 overflow-hidden")}

    <!-- 4 Panel Analitik Bervariasi -->
    <div class="grid lg:grid-cols-2 gap-6">
      ${panel(`
        <div class="p-5 md:p-6">
          <div class="flex items-center justify-between gap-2 mb-4">
            <div>
              <h2 class="font-display text-lg font-bold text-ink">Alur Pesanan per Status</h2>
              <p class="text-xs text-steel mt-0.5">Distribusi sesuai tahapan Order-to-Cash.</p>
            </div>
            <span class="w-9 h-9 rounded-xl bg-sky-50 text-sky-600 flex items-center justify-center">${icon("orders", "w-4 h-4")}</span>
          </div>
          ${orderFlowBars(data.orders_by_status)}
        </div>`)}

      ${panel(`
        <div class="p-5 md:p-6">
          <div class="flex items-center justify-between gap-2 mb-4">
            <div>
              <h2 class="font-display text-lg font-bold text-ink">Leaderboard Penjualan per Sales</h2>
              <p class="text-xs text-steel mt-0.5">Total omzet pesanan yang sudah dikonfirmasi.</p>
            </div>
            <span class="w-9 h-9 rounded-xl bg-teal-50 text-teal-600 flex items-center justify-center">${icon("trending", "w-4 h-4")}</span>
          </div>
          ${salesLeaderboard(data.sales_performance)}
        </div>`)}

      ${panel(`
        <div class="p-5 md:p-6">
          <div class="flex items-center justify-between gap-2 mb-4">
            <div>
              <h2 class="font-display text-lg font-bold text-ink">Funnel Prospek (Lead)</h2>
              <p class="text-xs text-steel mt-0.5">${lc.total_leads} total lead tercatat pada periode ini.</p>
            </div>
            <a href="#/leads" class="text-xs font-semibold text-petrol hover:underline">Buka Kanban →</a>
          </div>
          ${leadFunnel(lc)}
        </div>`)}

      ${panel(`
        <div class="p-5 md:p-6">
          <div class="flex items-center justify-between gap-2 mb-4">
            <div>
              <h2 class="font-display text-lg font-bold text-ink">Komplain Terbuka per Prioritas</h2>
              <p class="text-xs text-steel mt-0.5">Ringkasan keluhan pelanggan yang belum selesai saat ini.</p>
            </div>
            <span class="w-9 h-9 rounded-xl bg-rose-50 text-rose-600 flex items-center justify-center">${icon("complaints", "w-4 h-4")}</span>
          </div>
          ${complaintPriorityCards(data.open_complaints_by_priority, data.open_complaints)}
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
