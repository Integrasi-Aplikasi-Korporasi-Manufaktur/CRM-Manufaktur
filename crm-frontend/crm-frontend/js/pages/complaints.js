import { api } from "../api.js";
import { getDemoKeys } from "../config.js";
import {
  badge, esc, field, fmtDateTime, icon, kpiCard, label, mount, on, openForm, options, pageHeader,
  panel, rupiah, runAction, toast,
} from "../ui.js";
import { openComplaintForm } from "./sales-orders.js";

const RANK = { OPEN: 0, IN_PROGRESS: 1, REPLACEMENT_SENT: 2, RESOLVED: 3 };
const PRIORITY_BORDER = {
  HIGH: "border-l-4 border-l-rose-500",
  MEDIUM: "border-l-4 border-l-amber-500",
  LOW: "border-l-4 border-l-slate-300",
};

function nextStatusOptions(current) {
  return Object.keys(RANK)
    .filter((s) => RANK[s] > RANK[current])
    .map((s) => `<option value="${s}">${esc(label("complaint", s))}</option>`).join("");
}

function decisionInfo(c) {
  if (!c.decision) return "";
  const money = c.credit_amount ? ` <span class="font-display font-bold text-ink">${rupiah(c.credit_amount)}</span>` : "";
  const note = c.credit_note_id
    ? `<span class="text-xs font-mono font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-md">CN ${esc(c.credit_note_id)}</span>`
    : c.decision === "POTONGAN_HARGA"
      ? `<span class="text-xs font-semibold text-amber-800 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-md">Credit note belum terkirim</span>`
      : "";
  return `<div class="flex flex-wrap items-center gap-2 mt-2">${badge("decision", c.decision)}${money}${note}</div>`;
}

export async function renderComplaints(container) {
  const app = mount(container, `
    ${pageHeader("Komplain Pelanggan", "Keluhan per sales order. Komplain kualitas wajib nomor lot dan otomatis diteruskan ke SCM.",
      `<button class="btn btn-primary" id="add">${icon("plus", "w-4 h-4")} Catat komplain</button>`)}

    <div id="kpi-row" class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5"></div>

    <div class="surface-card p-3.5 mb-5">
      <form id="filters" class="flex flex-wrap items-center gap-2.5">
        <select class="field w-auto" name="status">${options("complaint", "", { blank: "Semua status" })}</select>
        <select class="field w-auto" name="category">${options("category", "", { blank: "Semua kategori" })}</select>
        <select class="field w-auto" name="priority">${options("priority", "", { blank: "Semua prioritas" })}</select>
        <label class="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-50 border border-slate-200 text-sm font-medium text-ink cursor-pointer">
          <input type="checkbox" name="only_open" value="true"> Hanya belum selesai
        </label>
      </form>
    </div>

    <div id="tickets" class="space-y-3.5"></div>
  `);

  const form = app.querySelector("#filters");
  const kpiRow = app.querySelector("#kpi-row");
  const tickets = app.querySelector("#tickets");
  const keys = getDemoKeys();
  let list = [];

  function renderKpis(items) {
    const open = items.filter((c) => c.status !== "RESOLVED");
    const highOpen = open.filter((c) => c.priority === "HIGH").length;
    const scmCount = items.filter((c) => c.forwarded_to_scm).length;
    const resolved = items.filter((c) => c.status === "RESOLVED").length;

    kpiRow.innerHTML = `
      ${kpiCard({ title: "Komplain Terbuka", value: open.length, note: "Menunggu penyelesaian", iconName: "complaints", tone: open.length ? "amber" : "emerald" })}
      ${kpiCard({ title: "Prioritas Tinggi", value: highOpen, note: "Terbuka & butuh aksi cepat", iconName: "shield", tone: highOpen ? "rose" : "emerald" })}
      ${kpiCard({ title: "Ditangani SCM", value: scmCount, note: "Komplain kualitas diteruskan", iconName: "truck", tone: "indigo" })}
      ${kpiCard({ title: "Selesai", value: resolved, note: `Dari ${items.length} total komplain`, iconName: "checkCircle", tone: "teal" })}
    `;
  }

  function actions(c) {
    const waitingDecision = c.forwarded_to_scm && !c.scm_decision;
    if (c.status === "RESOLVED" && !waitingDecision) return "";
    if (c.category === "QUALITY" && !c.forwarded_to_scm) {
      return `<button class="btn btn-primary btn-sm" data-forward="${c.id}">Teruskan ke SCM</button>`;
    }
    if (c.forwarded_to_scm) {
      return `<button class="btn btn-secondary btn-sm" data-sim="${c.id}" title="Untuk demo: berperan sebagai SCM">${icon("sparkles", "w-3.5 h-3.5")} Simulasi SCM</button>`;
    }
    return `<button class="btn btn-secondary btn-sm" data-update="${c.id}">Perbarui</button>`;
  }

  function allActions(c) {
    const buttons = [actions(c)].filter(Boolean);
    if (c.decision === "POTONGAN_HARGA" && !c.credit_note_id) {
      buttons.push(c.sync_status === "PENDING_APPROVAL"
        ? `<button class="btn btn-secondary btn-sm" disabled>Menunggu approval credit note</button>`
        : `<button class="btn btn-primary btn-sm" data-credit="${c.id}">Kirim ulang credit note</button>`);
    }
    if (!c.credit_note_id && (!c.forwarded_to_scm || c.scm_decision) && c.sync_status !== "PENDING_APPROVAL") {
      buttons.push(`<button class="btn btn-secondary btn-sm" data-decision="${c.id}">Keputusan</button>`);
    }
    return buttons.join("");
  }

  async function load() {
    const params = Object.fromEntries(new FormData(form));
    tickets.innerHTML = panel(`<p class="text-center text-steel py-10 text-sm">Memuat daftar komplain…</p>`);
    try {
      list = await api.get("/complaints", params);
      renderKpis(list);
      if (!list.length) {
        tickets.innerHTML = panel(`<div class="py-14 text-center text-steel">
          <span class="w-12 h-12 rounded-2xl bg-emerald-50 text-emerald-500 inline-flex items-center justify-center mb-2">${icon("checkCircle", "w-6 h-6")}</span>
          <p class="font-medium text-ink">Tidak ada komplain dengan filter ini</p>
          <p class="text-sm mt-1">Klik "Catat komplain" jika ada keluhan baru dari pelanggan.</p>
        </div>`);
        return;
      }

      tickets.innerHTML = list.map((c) => `
        <article class="surface-card p-5 ${PRIORITY_BORDER[c.priority] || ""} transition-shadow hover:shadow-card-hover">
          <div class="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
            <div class="min-w-0 flex-1">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-mono font-bold text-xs px-2.5 py-1 rounded-lg bg-slate-100 text-ink">${esc(c.complaint_number)}</span>
                ${badge("complaint", c.status)}
                ${badge("priority", c.priority)}
                ${badge("category", c.category)}
                ${c.lot_no ? `<span class="text-xs font-mono font-semibold px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 border border-indigo-200">Lot: ${esc(c.lot_no)}</span>` : ""}
              </div>

              <p class="text-sm font-medium text-ink mt-3 leading-relaxed">${esc(c.description)}</p>

              <div class="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-steel">
                <span>Pesanan: <a class="text-petrol font-semibold hover:underline font-mono" href="#/sales-orders/${c.sales_order_id}">${esc(c.order_number)}</a> (${esc(c.customer_name)})</span>
                <span>Penanganan: <strong class="text-ink">${c.forwarded_to_scm ? `SCM${c.scm_reference_id ? ` • ${esc(c.scm_reference_id)}` : ""}` : (c.category === "QUALITY" ? "Belum terkirim ke SCM" : "Tim CRM")}</strong></span>
                <span>Diperbarui: ${fmtDateTime(c.updated_at)}</span>
              </div>

              ${decisionInfo(c)}

              ${c.resolution_note ? `
                <div class="mt-3 rounded-xl bg-slate-50 border border-slate-200/80 px-3.5 py-2.5 text-xs text-slate-600 whitespace-pre-line">
                  ${esc(c.resolution_note)}
                </div>` : ""}
            </div>

            <div class="flex flex-wrap lg:flex-col items-stretch sm:items-end gap-2 shrink-0">
              ${allActions(c)}
            </div>
          </div>
        </article>`).join("");
    } catch (err) {
      tickets.innerHTML = panel(`<p class="text-center text-rose-600 py-10 text-sm">${esc(err.message)}</p>`);
    }
  }
  form.addEventListener("change", load);

  app.querySelector("#add").addEventListener("click", async () => {
    const orders = await runAction(() => api.get("/sales-orders"));
    if (!orders) return;
    if (!orders.length) { toast("Belum ada sales order. Komplain selalu terkait satu pesanan", "warn"); return; }
    openForm({
      title: "Pilih pesanan",
      submitText: "Lanjut",
      body: field("Sales order", `<select class="field" name="order_id" data-type="number">
        ${orders.map((o) => `<option value="${o.id}">${esc(o.order_number)}: ${esc(o.customer_name)}</option>`).join("")}</select>`),
      onSubmit: async (v) => {
        const order = orders.find((o) => o.id === v.order_id);
        setTimeout(() => openComplaintForm(order, load), 0);
      },
    });
  });

  on(tickets, "[data-forward]", async (btn) => {
    btn.disabled = true;
    await runAction(() => api.post(`/complaints/${btn.dataset.forward}/forward`), "Komplain diteruskan ke SCM");
    load();
  });

  on(tickets, "[data-update]", (btn) => {
    const c = list.find((x) => x.id === Number(btn.dataset.update));
    openForm({
      title: `Perbarui ${c.complaint_number}`,
      submitText: "Simpan",
      body: `
        ${field("Status", `<select class="field" name="status"><option value="">Tetap ${esc(label("complaint", c.status))}</option>${nextStatusOptions(c.status)}</select>`, "Status hanya bisa maju.")}
        ${field("Prioritas", `<select class="field" name="priority">${options("priority", c.priority)}</select>`)}
        ${field("Catatan tindak lanjut", `<textarea class="field" name="resolution_note" rows="2"></textarea>`)}`,
      onSubmit: async (v) => {
        const body = { priority: v.priority };
        if (v.status) body.status = v.status;
        if (v.resolution_note) body.resolution_note = v.resolution_note;
        await api.patch(`/complaints/${c.id}`, body);
        toast("Komplain diperbarui");
        load();
      },
    });
  });

  on(tickets, "[data-sim]", (btn) => {
    const c = list.find((x) => x.id === Number(btn.dataset.sim));
    openForm({
      title: `Simulasi SCM: ${c.complaint_number}`,
      submitText: "Kirim pembaruan",
      body: `
        <p class="text-xs text-steel bg-slate-50 border border-slate-200 rounded-lg p-2.5">Di sistem asli, SCM memanggil <code>PATCH /v1/crm/complaints/${esc(c.complaint_number)}/status</code> dengan header <code>X-API-Key</code>.</p>
        ${field("Status penanganan", `<select class="field" name="status">${c.status === "RESOLVED"
          ? `<option value="RESOLVED">${esc(label("complaint", "RESOLVED"))}</option>` : nextStatusOptions(c.status)}</select>`)}
        ${c.scm_decision ? "" : field("Keputusan SCM", `<select class="field" name="decision"><option value="">Belum diputuskan</option>
          <option value="DITOLAK">Klaim ditolak</option><option value="PENGGANTIAN">Barang pengganti</option>
          <option value="POTONGAN_HARGA">Potongan harga</option></select>`)}
        ${field("Catatan tindak lanjut", `<textarea class="field" name="note" rows="2"></textarea>`)}`,
      onSubmit: async (v) => {
        if (v.status === "RESOLVED" && !c.scm_decision && !v.decision) {
          throw new Error("Pilih Keputusan SCM sebelum menutup komplain");
        }
        const body = { status: v.status, note: v.note };
        if (v.decision) body.decision = v.decision;
        await api.patch(`/crm/complaints/${c.complaint_number}/status`, body, { "X-API-Key": keys.SCM });
        toast(`Status komplain: ${label("complaint", v.status)}`);
        load();
      },
    });
  });

  on(tickets, "[data-decision]", (btn) => {
    const c = list.find((x) => x.id === Number(btn.dataset.decision));
    openForm({
      title: `Keputusan ${c.complaint_number}`,
      submitText: "Simpan keputusan",
      body: `
        ${field("Keputusan", `<select class="field" name="decision">${options("decision", c.decision || "PENGGANTIAN")}</select>`,
          "Komplain kualitas mengikuti keputusan SCM. Potongan harga butuh invoice; CRM menerbitkan credit note di Keuangan (tanpa refund tunai).")}
        ${field("Nilai potongan sebelum PPN (Rp), khusus potongan harga", `<input class="field" name="credit_amount" type="number" min="1" step="1000" data-type="number" value="${c.credit_amount || ""}">`)}
        ${field("Catatan", `<textarea class="field" name="note" rows="2"></textarea>`)}`,
      onSubmit: async (v) => {
        const body = { decision: v.decision };
        if (v.decision === "POTONGAN_HARGA") {
          if (!v.credit_amount) throw new Error("Isi nilai potongan untuk potongan harga");
          body.credit_amount = v.credit_amount;
        }
        if (v.note) body.note = v.note;
        const result = await api.patch(`/complaints/${c.id}/decision`, body);
        if (result.credit_note_error) toast("Keputusan tersimpan, tetapi credit note belum terkirim ke Keuangan", "warn");
        else if (result.sync_status === "PENDING_APPROVAL") toast("Keputusan tersimpan. Credit note menunggu approval Keuangan", "warn");
        else toast(v.decision === "POTONGAN_HARGA" ? "Credit note diterbitkan di Keuangan" : "Keputusan disimpan");
        load();
      },
    });
  });

  on(tickets, "[data-credit]", async (btn) => {
    btn.disabled = true;
    const result = await runAction(() => api.post(`/complaints/${btn.dataset.credit}/credit-note`));
    if (result?.sync_status === "PENDING_APPROVAL") toast("Credit note menunggu approval Keuangan", "warn");
    load();
  });

  await load();
}
