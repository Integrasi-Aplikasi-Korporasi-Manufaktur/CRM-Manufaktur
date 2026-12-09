import { checkHealth, getApiRoot } from "../api.js";
import { detectApiBase, getApiBase, getDemoKeys, saveSetting } from "../config.js";
import { esc, field, icon, mount, pageHeader, panel, toast } from "../ui.js";

export async function renderSettings(container) {
  const keys = getDemoKeys();
  const app = mount(container, `
    ${pageHeader("Pengaturan & Integrasi", "Konfigurasi koneksi backend CRM dan kunci simulasi demo (disimpan di browser ini saja).")}

    <div class="grid lg:grid-cols-5 gap-6 items-start">
      ${panel(`
        <form id="settings-form" class="p-5 md:p-6 space-y-5">
          <div>
            <h2 class="font-display text-lg font-bold text-ink">Koneksi Backend API</h2>
            <p class="text-xs text-steel mt-0.5">Kosongkan kolom alamat untuk kembali ke deteksi otomatis.</p>
          </div>
          ${field("Alamat API backend CRM",
            `<input class="field font-mono text-sm" name="api_base" value="${esc(getApiBase())}">`,
            `Deteksi otomatis: <code class="px-1.5 py-0.5 rounded bg-slate-100">${esc(detectApiBase())}</code>. Jika memakai ngrok, akhiri dengan <code>/v1</code>.`)}

          <div class="pt-4 border-t border-slate-100">
            <h3 class="font-display font-bold text-ink mb-1">Kunci Panel Simulasi (Mode Demo)</h3>
            <p class="text-xs text-steel mb-4 leading-relaxed">Dipakai tombol <strong>Simulasi</strong> di halaman Sales Order, Komplain, dan Tenaga Kerja agar bisa berperan sebagai SCM, Keuangan, atau HRM. Samakan dengan <code>CRM_KEY_FOR_*</code> di file <code>.env</code> backend.</p>
            <div class="grid sm:grid-cols-3 gap-3.5">
              ${field("Kunci SCM", `<input class="field font-mono text-xs" name="key_scm" value="${esc(keys.SCM)}">`)}
              ${field("Kunci Keuangan", `<input class="field font-mono text-xs" name="key_finance" value="${esc(keys.FINANCE)}">`)}
              ${field("Kunci HRM", `<input class="field font-mono text-xs" name="key_hrm" value="${esc(keys.HRM)}">`)}
            </div>
          </div>

          <div class="flex flex-wrap gap-2 pt-2">
            <button class="btn btn-primary" type="submit">${icon("check", "w-4 h-4")} Simpan pengaturan</button>
            <button class="btn btn-secondary" type="button" id="test-conn">${icon("refresh", "w-4 h-4")} Tes koneksi</button>
          </div>
          <div id="conn-result" class="text-sm"></div>
        </form>`, "lg:col-span-3")}

      <div class="lg:col-span-2 space-y-5">
        ${panel(`<div class="p-5 md:p-6">
          <div class="flex items-center justify-between gap-2 mb-3">
            <h2 class="font-display text-lg font-bold text-ink">Status Server Live</h2>
            <a id="swagger-btn" href="${esc(getApiRoot())}/docs" target="_blank" rel="noopener" class="text-xs font-semibold text-petrol hover:underline">Buka Swagger ↗</a>
          </div>
          <div id="live-status" class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-sm text-steel">
            Memeriksa koneksi ke server…
          </div>
        </div>`)}

        ${panel(`<div class="p-5 md:p-6">
          <h2 class="font-display text-lg font-bold text-ink mb-1">Peta Integrasi Modul</h2>
          <p class="text-xs text-steel mb-4">Alur pertukaran data CRM (Kelompok 7) dengan modul manufaktur lain.</p>
          <div class="space-y-2.5 text-xs">
            <div class="rounded-xl p-3 bg-indigo-50/70 border border-indigo-100">
              <p class="font-display font-bold text-indigo-900">SCM (Kelompok 8)</p>
              <p class="text-indigo-800/80 mt-0.5">Katalog produk &amp; stok, perintah produksi, update status kirim, investigasi komplain kualitas.</p>
            </div>
            <div class="rounded-xl p-3 bg-emerald-50/70 border border-emerald-100">
              <p class="font-display font-bold text-emerald-900">Keuangan (Kelompok 2)</p>
              <p class="text-emerald-800/80 mt-0.5">Diskon otomatis, cek kredit 2 tahap, pencatatan DP &amp; refund, invoice + PPN 11%, pelunasan, credit note, aging piutang.</p>
            </div>
            <div class="rounded-xl p-3 bg-sky-50/70 border border-sky-100">
              <p class="font-display font-bold text-sky-900">HRM (Kelompok 12)</p>
              <p class="text-sky-800/80 mt-0.5">Daftar karyawan sales, permintaan tenaga kerja &amp; cek anggaran, laporan komisi bulanan via OAuth.</p>
            </div>
          </div>
        </div>`)}
      </div>
    </div>
  `);

  const form = app.querySelector("#settings-form");
  const liveBox = app.querySelector("#live-status");
  const swaggerBtn = app.querySelector("#swagger-btn");

  async function runHealthCheck(targetEl) {
    targetEl.innerHTML = `<span class="text-steel">Menghubungi server…</span>`;
    try {
      const health = await checkHealth();
      swaggerBtn.href = `${getApiRoot()}/docs`;
      targetEl.innerHTML = `
        <div class="flex items-start gap-2.5 text-emerald-800">
          <span class="mt-0.5 text-emerald-600">${icon("checkCircle", "w-4 h-4")}</span>
          <div>
            <p class="font-semibold">Terhubung ke modul ${esc(health.module)}</p>
            <p class="text-xs text-emerald-700 mt-0.5">Mode aktif: <strong>${health.mock_services ? "Mode Tiruan (Latihan)" : "Integrasi Modul Asli"}</strong></p>
          </div>
        </div>`;
      return true;
    } catch (err) {
      targetEl.innerHTML = `
        <div class="flex items-start gap-2.5 text-rose-700">
          <span class="mt-0.5 text-rose-600">${icon("complaints", "w-4 h-4")}</span>
          <div>
            <p class="font-semibold">Gagal terhubung ke ${esc(getApiBase())}</p>
            <p class="text-xs mt-0.5">${esc(err.message)}. Pastikan backend berjalan di port 8000.</p>
          </div>
        </div>`;
      return false;
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const base = form.api_base.value.trim();
    saveSetting("crm_api_base", base && base !== detectApiBase() ? base : "");
    saveSetting("crm_demo_key_scm", form.key_scm.value.trim());
    saveSetting("crm_demo_key_finance", form.key_finance.value.trim());
    saveSetting("crm_demo_key_hrm", form.key_hrm.value.trim());
    form.api_base.value = getApiBase();
    toast("Pengaturan disimpan");
    runHealthCheck(liveBox);
  });

  app.querySelector("#test-conn").addEventListener("click", async () => {
    const result = app.querySelector("#conn-result");
    result.className = "rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-sm";
    await runHealthCheck(result);
    runHealthCheck(liveBox);
  });

  runHealthCheck(liveBox);
}
