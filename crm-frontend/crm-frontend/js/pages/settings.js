import { checkHealth } from "../api.js";
import { detectApiBase, getApiBase, getDemoKeys, saveSetting } from "../config.js";
import { esc, field, pageHeader, panel, toast } from "../ui.js";

export async function renderSettings(app) {
  const keys = getDemoKeys();
  app.innerHTML = `
    ${pageHeader("Pengaturan", "Disimpan di browser ini saja.")}
    ${panel(`
      <form id="settings-form" class="p-6 space-y-5 max-w-xl">
        ${field("Alamat API backend CRM",
          `<input class="field" name="api_base" value="${esc(getApiBase())}">`,
          `Kosongkan untuk deteksi otomatis (${esc(detectApiBase())}). Jika backend dibuka lewat ngrok, isi link ngrok lalu akhiri dengan /v1.`)}
        <div>
          <p class="font-semibold mb-1">Kunci panel simulasi</p>
          <p class="text-sm text-steel mb-3">Dipakai tombol "Simulasi" di halaman Sales Order dan Komplain untuk berperan sebagai SCM, Keuangan, atau HRM saat demo. Samakan dengan isi CRM_KEY_FOR_SCM, CRM_KEY_FOR_FINANCE, dan CRM_KEY_FOR_HRM di .env backend.</p>
          <div class="grid sm:grid-cols-2 gap-4">
            ${field("Kunci SCM", `<input class="field" name="key_scm" value="${esc(keys.SCM)}">`)}
            ${field("Kunci Keuangan", `<input class="field" name="key_finance" value="${esc(keys.FINANCE)}">`)}
            ${field("Kunci HRM", `<input class="field" name="key_hrm" value="${esc(keys.HRM)}">`)}
          </div>
        </div>
        <div class="flex flex-wrap gap-2">
          <button class="btn btn-primary" type="submit">Simpan pengaturan</button>
          <button class="btn btn-secondary" type="button" id="test-conn">Tes koneksi</button>
        </div>
        <p id="conn-result" class="text-sm"></p>
      </form>`)}
  `;

  const form = app.querySelector("#settings-form");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const base = form.api_base.value.trim();
    saveSetting("crm_api_base", base && base !== detectApiBase() ? base : "");
    saveSetting("crm_demo_key_scm", form.key_scm.value.trim());
    saveSetting("crm_demo_key_finance", form.key_finance.value.trim());
    saveSetting("crm_demo_key_hrm", form.key_hrm.value.trim());
    form.api_base.value = getApiBase();
    toast("Pengaturan disimpan");
  });

  app.querySelector("#test-conn").addEventListener("click", async () => {
    const result = app.querySelector("#conn-result");
    result.textContent = "Menghubungi server…";
    result.className = "text-sm text-steel";
    try {
      const health = await checkHealth();
      result.textContent = `Terhubung ke modul ${health.module}. Mode tiruan: ${health.mock_services ? "ya" : "tidak"}.`;
      result.className = "text-sm text-ok";
    } catch (err) {
      result.textContent = `Gagal terhubung ke ${getApiBase()}: ${err.message}. Pastikan backend berjalan, dan di Codespaces port 8000 diatur Public.`;
      result.className = "text-sm text-danger";
    }
  });
}
