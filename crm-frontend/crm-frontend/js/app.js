// Router sederhana berbasis hash: #/halaman/id?parameter
import { checkHealth } from "./api.js";
import { errorBlock, loadingBlock } from "./ui.js";
import { renderDashboard } from "./pages/dashboard.js";
import { renderCustomers, renderCustomerDetail } from "./pages/customers.js";
import { renderLeads } from "./pages/leads.js";
import { renderQuotations, renderQuotationForm, renderQuotationDetail } from "./pages/quotations.js";
import { renderSalesOrders, renderSalesOrderDetail } from "./pages/sales-orders.js";
import { renderComplaints } from "./pages/complaints.js";
import { renderManpower } from "./pages/manpower.js";
import { renderSettings } from "./pages/settings.js";

const app = document.getElementById("app");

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
    a.classList.toggle("active", a.dataset.nav === navKey);
    a.toggleAttribute("aria-current", a.dataset.nav === navKey);
  });
  document.getElementById("nav").classList.add("hidden");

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
  const text = document.getElementById("health-text");
  try {
    const health = await checkHealth();
    dot.className = "inline-block w-2 h-2 rounded-full bg-[#7CC48A]";
    text.textContent = health.mock_services ? "Server aktif (mode tiruan)" : "Server aktif";
  } catch {
    dot.className = "inline-block w-2 h-2 rounded-full bg-[#E57368]";
    text.textContent = "Server tidak terhubung";
  }
}

document.getElementById("nav-toggle").addEventListener("click", () => {
  document.getElementById("nav").classList.toggle("hidden");
});

window.addEventListener("hashchange", route);
route();
updateHealth();
setInterval(updateHealth, 30000);
