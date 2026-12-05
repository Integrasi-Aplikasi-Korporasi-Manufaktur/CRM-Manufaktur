import { api } from "../api.js";
import { getDemoKeys } from "../config.js";
import {
  badge, emptyRow, esc, field, fmtDateTime, label, mount, on, openForm, options, pageHeader,
  panel, rupiah, runAction, toast,
} from "../ui.js";
import { openComplaintForm } from "./sales-orders.js";

const RANK = { OPEN: 0, IN_PROGRESS: 1, REPLACEMENT_SENT: 2, RESOLVED: 3 };

function nextStatusOptions(current) {
  return Object.keys(RANK)
    .filter((s) => RANK[s] > RANK[current])
    .map((s) => `<option value="${s}">${esc(label("complaint", s))}</option>`).join("");
}

function decisionInfo(c) {
  if (!c.decision) return "";
  const money = c.credit_amount ? ` ${rupiah(c.credit_amount)}` : "";
  const note = c.credit_note_id ? `<p class="text-steel">Credit note ${esc(c.credit_note_id)}</p>`
    : c.decision === "POTONGAN_HARGA" ? `<p class="text-signal">Credit note belum terkirim ke Keuangan</p>` : "";
  return `<p class="mt-1">${badge("decision", c.decision)}${money}</p>${note}`;
}

export async function renderComplaints(container) {
  const app = mount(container, `
    ${pageHeader("Komplain", "Keluhan pelanggan per pesanan. Komplain kualitas ditangani SCM.",
      `<button class="btn btn-primary" id="add">Catat komplain</button>`)}
    <form id="filters" class="flex flex-wrap items-center gap-3 mb-4">
      <select class="field w-auto" name="status">${options("complaint", "", { blank: "Semua status" })}</select>
      <select class="field w-auto" name="category">${options("category", "", { blank: "Semua kategori" })}</select>
      <select class="field w-auto" name="priority">${options("priority", "", { blank: "Semua prioritas" })}</select>
      <label class="flex items-center gap-2"><input type="checkbox" name="only_open" value="true"> Hanya yang belum selesai</label>
    </form>
    ${panel(`<div class="overflow-x-auto"><table class="data-table">
      <thead><tr><th>Komplain</th><th>Pesanan</th><th>Prioritas</th><th>Status</th><th>Penanganan</th><th></th></tr></thead>
      <tbody id="rows"><tr><td colspan="6" class="text-center text-steel py-8">Memuat…</td></tr></tbody>
    </table></div>`)}
  `);

  const form = app.querySelector("#filters");
  const rows = app.querySelector("#rows");
  const keys = getDemoKeys();
  let list = [];

  function actions(c) {
    const waitingDecision = c.forwarded_to_scm && !c.scm_decision;
    if (c.status === "RESOLVED" && !waitingDecision) return "";
    if (c.category === "QUALITY" && !c.forwarded_to_scm) {
      return `<button class="btn btn-primary btn-sm" data-forward="${c.id}">Teruskan ke SCM</button>`;
    }
    if (c.forwarded_to_scm) {
      return `<button class="btn btn-secondary btn-sm" data-sim="${c.id}" title="Untuk demo: berperan sebagai SCM">Simulasi SCM</button>`;
    }
    return `<button class="btn btn-secondary btn-sm" data-update="${c.id}">Perbarui</button>`;
  }

  function allActions(c) {
    const buttons = [actions(c)];
    if (c.decision === "POTONGAN_HARGA" && !c.credit_note_id) {
      buttons.push(`<button class="btn btn-primary btn-sm" data-credit="${c.id}">Kirim ulang credit note</button>`);
    }
    if (!c.credit_note_id && (!c.forwarded_to_scm || c.scm_decision)) {
      buttons.push(`<button class="btn btn-secondary btn-sm" data-decision="${c.id}">Keputusan</button>`);
    }
    return buttons.join("");
  }

  async function load() {
    const params = Object.fromEntries(new FormData(form));
    try {
      list = await api.get("/complaints", params);
      rows.innerHTML = list.length ? list.map((c) => `
        <tr>
          <td class="max-w-sm">
            <p class="font-semibold">${esc(c.complaint_number)} <span class="font-normal text-steel">${esc(label("category", c.category))}</span></p>
            <p>${esc(c.description)}</p>
            ${c.lot_no ? `<p class="text-sm text-steel">Lot ${esc(c.lot_no)}</p>` : ""}
            ${c.resolution_note ? `<p class="text-sm text-steel mt-1 whitespace-pre-line">${esc(c.resolution_note)}</p>` : ""}
          </td>
          <td><a class="text-petrol hover:underline" href="#/sales-orders/${c.sales_order_id}">${esc(c.order_number)}</a>
            <p class="text-sm text-steel">${esc(c.customer_name)}</p></td>
          <td>${badge("priority", c.priority)}</td>
          <td>${badge("complaint", c.status)}<p class="text-sm text-steel mt-1">${fmtDateTime(c.updated_at)}</p></td>
          <td class="text-sm">${c.forwarded_to_scm ? `Ditangani SCM<br><span class="text-steel">${esc(c.scm_reference_id || "")}</span>`
            : c.category === "QUALITY" ? `<span class="text-signal">Belum terkirim ke SCM</span>` : "Tim CRM"}${decisionInfo(c)}</td>
          <td><div class="flex flex-wrap justify-end gap-2">${allActions(c)}</div></td>
        </tr>`).join("") : emptyRow(6, "Tidak ada komplain dengan filter ini.");
    } catch (err) {
      rows.innerHTML = emptyRow(6, `<span class="text-danger">${esc(err.message)}</span>`);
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

  on(rows, "[data-forward]", async (btn) => {
    btn.disabled = true;
    await runAction(() => api.post(`/complaints/${btn.dataset.forward}/forward`), "Komplain diteruskan ke SCM");
    load();
  });

  on(rows, "[data-update]", (btn) => {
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

  on(rows, "[data-sim]", (btn) => {
    const c = list.find((x) => x.id === Number(btn.dataset.sim));
    openForm({
      title: `Simulasi SCM: ${c.complaint_number}`,
      submitText: "Kirim pembaruan",
      body: `
        <p class="text-sm text-steel">Di sistem asli, SCM memanggil <code>PATCH /v1/crm/complaints/${esc(c.complaint_number)}/status</code> dengan header X-API-Key.</p>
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

  on(rows, "[data-decision]", (btn) => {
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
        else toast(v.decision === "POTONGAN_HARGA" ? "Credit note diterbitkan di Keuangan" : "Keputusan disimpan");
        load();
      },
    });
  });

  on(rows, "[data-credit]", async (btn) => {
    btn.disabled = true;
    await runAction(() => api.post(`/complaints/${btn.dataset.credit}/credit-note`), "Credit note diterbitkan di Keuangan");
    load();
  });

  await load();
}
