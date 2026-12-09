// Router sederhana berbasis hash: #/halaman/id?parameter
import { checkHealth, getApiRoot } from "./api.js";
import { errorBlock, icon, loadingBlock } from "./ui.js";
import { renderDashboard } from "./pages/dashboard.js";
import { renderCustomers, renderCustomerDetail } from "./pages/customers.js";
import { renderLeads } from "./pages/leads.js";
import { renderQuotations, renderQuotationForm, renderQuotationDetail } from "./pages/quotations.js";
import { renderSalesOrders, renderSalesOrderDetail } from "./pages/sales-orders.js";
import { renderComplaints } from "./pages/complaints.js";
import { renderManpower } from "./pages/manpower.js";
import { renderSettings } from "./pages/settings.js";

const app = document.getElementById("app");
const sidebar = document.getElementById("sidebar");
const backdrop = document.getElementById("nav-backdrop");
const topbarTitle = document.getElementById("topbar-title");

const NAV_TITLES = {
  dashboard: "Dashboard",
  customers: "Pelanggan",
  leads: "Lead & Pipeline",
  quotations: "Quotation",
  "sales-orders": "Sales Order",
  complaints: "Komplain",
  manpower: "Tenaga Kerja",
  settings: "Pengaturan",
};

// Render ikon sidebar dari pustaka SVG bersama
document.querySelectorAll("[data-icon]").forEach((el) => {
  el.innerHTML = icon(el.dataset.icon, "w-[1.1rem] h-[1.1rem]");
});

function setMobileNav(open) {
  sidebar.classList.toggle("-translate-x-full", !open);
  backdrop.classList.toggle("hidden", !open);
}

function resolve(parts) {
  const [page, id, sub] = parts;
  switch (page) {
    case "":
    case "dashboard": return ["dashboard", () => renderDashboard(app)];
    case "customers": return ["customers", id ? () => renderCustomerDetail(app, Number(id)) : () => renderCustomers(app)];
    case "leads": return ["leads", () => renderLeads(app)];
    case "quotations":
      if (id === "new") return ["quotations", () => renderQuotationForm(app)];
      if (id && sub === "edit") return ["quotations", () => renderQuotationForm(app, Number(id))];
      if (id) return ["quotations", () => renderQuotationDetail(app, Number(id))];
      return ["quotations", () => renderQuotations(app)];
    case "sales-orders":
      return ["sales-orders", id ? () => renderSalesOrderDetail(app, Number(id)) : () => renderSalesOrders(app)];
    case "complaints": return ["complaints", () => renderComplaints(app)];
    case "manpower": return ["manpower", () => renderManpower(app)];
    case "settings": return ["settings", () => renderSettings(app)];
    default: return [null, null];
  }
}

async function route() {
  const path = (window.location.hash.replace(/^#\/?/, "").split("?")[0] || "dashboard");
  const [navKey, render] = resolve(path.split("/"));

  document.querySelectorAll("[data-nav]").forEach((a) => {
    const active = a.dataset.nav === navKey;
    a.classList.toggle("active", active);
    a.toggleAttribute("aria-current", active);
  });
  topbarTitle.textContent = NAV_TITLES[navKey] || "CRM";
  setMobileNav(false);

  if (!render) {
    app.innerHTML = errorBlock("Halaman tidak ditemukan.", false);
    return;
  }
  app.innerHTML = loadingBlock();
  try {
    await render();
  } catch (err) {
    app.innerHTML = errorBlock(err.message || String(err));
    console.error(err);
  }
  window.scrollTo(0, 0);
}

async function updateHealth() {
  const dot = document.getElementById("health-dot");
  const ping = document.getElementById("health-ping");
  const text = document.getElementById("health-text");
  const mode = document.getElementById("health-mode");
  const pill = document.getElementById("topbar-mode-pill");
  const docs = document.getElementById("docs-link");
  if (docs) docs.href = `${getApiRoot()}/docs`;

  try {
    const health = await checkHealth();
    dot.className = "relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-400";
    ping.classList.remove("hidden");
    text.textContent = "Server API Aktif";
    mode.textContent = health.mock_services ? "Mode Tiruan (Latihan)" : "Integrasi Modul Asli";
    if (pill) {
      pill.className = health.mock_services
        ? "hidden lg:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200"
        : "hidden lg:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200";
      pill.innerHTML = `<span class="w-1.5 h-1.5 rounded-full ${health.mock_services ? "bg-amber-500" : "bg-emerald-500"}"></span>${health.mock_services ? "Mode Tiruan" : "Integrasi Asli"}`;
    }
  } catch {
    dot.className = "relative inline-flex rounded-full h-2.5 w-2.5 bg-rose-500";
    ping.classList.add("hidden");
    text.textContent = "Server Terputus";
    mode.textContent = "Periksa backend port 8000";
    if (pill) {
      pill.className = "hidden lg:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200";
      pill.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-rose-500"></span>Offline`;
    }
  }
}

document.getElementById("nav-toggle").addEventListener("click", () => setMobileNav(true));
document.getElementById("nav-close").addEventListener("click", () => setMobileNav(false));
backdrop.addEventListener("click", () => setMobileNav(false));

window.addEventListener("hashchange", route);
route();
updateHealth();
setInterval(updateHealth, 30000);
