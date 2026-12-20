/**
 * Shared frontend utilities for StudySync.
 * Provides clean fetch wrapper, toast messages, confirmation modal,
 * HTML escaping, formatting helpers, and global sidebar actions.
 */

const StudySync = (() => {
  async function api(url, options = {}) {
    const config = {
      headers: { "Content-Type": "application/json" },
      ...options,
    };
    if (config.body && typeof config.body !== "string") {
      config.body = JSON.stringify(config.body);
    }
    const response = await fetch(url, config);
    let payload = {};
    try {
      payload = await response.json();
    } catch (_) {
      payload = { ok: false, error: "Unexpected server response." };
    }
    if (!response.ok || payload.ok === false) {
      throw new Error(payload.error || `Request failed (${response.status})`);
    }
    return payload;
  }

  function toast(message, type = "info") {
    const container = document.getElementById("toastContainer");
    if (!container) return;
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 220ms ease";
      setTimeout(() => el.remove(), 240);
    }, 3800);
  }

  function esc(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatMinutes(minutes) {
    const m = Math.max(0, Math.round(Number(minutes) || 0));
    if (m < 60) return `${m}m`;
    const h = Math.floor(m / 60);
    const rem = m % 60;
    return rem ? `${h}h ${rem}m` : `${h}h`;
  }

  function formatDateShort(isoDate) {
    if (!isoDate) return "";
    const parts = isoDate.split("-");
    const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function todayIso() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function daysUntil(isoDate) {
    const now = new Date();
    const start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const [y, m, d] = isoDate.split("-").map(Number);
    const target = new Date(y, m - 1, d);
    return Math.round((target - start) / 86400000);
  }

  function deadlineBadge(isoDate) {
    const diff = daysUntil(isoDate);
    if (diff < 0) return `<span class="badge badge-rose">Overdue ${Math.abs(diff)}d</span>`;
    if (diff === 0) return `<span class="badge badge-rose">Due today</span>`;
    if (diff <= 2) return `<span class="badge badge-amber">Due in ${diff}d</span>`;
    return `<span class="badge badge-muted">${formatDateShort(isoDate)}</span>`;
  }

  function priorityBadge(prio) {
    const p = String(prio || "medium").toLowerCase();
    const cls = {
      critical: "badge-rose",
      high: "badge-amber",
      medium: "badge-purple",
      low: "badge-muted",
    }[p] || "badge-muted";
    return `<span class="badge ${cls}">${esc(p.charAt(0).toUpperCase() + p.slice(1))}</span>`;
  }

  function statusBadge(status) {
    const s = String(status || "scheduled").toLowerCase();
    const map = {
      completed: ["badge-teal", "Completed"],
      partial: ["badge-amber", "Partial"],
      skipped: ["badge-rose", "Skipped"],
      scheduled: ["badge-purple", "Scheduled"],
      pending: ["badge-navy", "Pending"],
      in_progress: ["badge-amber", "In Progress"],
    };
    const [cls, label] = map[s] || ["badge-muted", s];
    return `<span class="badge ${cls}">${esc(label)}</span>`;
  }

  function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add("open");
  }

  function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove("open");
  }

  function refreshIcons() {
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  let confirmCallback = null;
  function confirmAction(title, message, onConfirm) {
    document.getElementById("confirmModalTitle").textContent = title;
    document.getElementById("confirmModalMessage").textContent = message;
    confirmCallback = onConfirm;
    openModal("confirmModal");
  }

  function applyChartDefaults() {
    if (!window.Chart) return;
    Chart.defaults.font.family = '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
    Chart.defaults.color = "#64748b";
    Chart.defaults.plugins.legend.labels.boxWidth = 12;
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
  }

  async function initGlobalControls() {
    refreshIcons();
    applyChartDefaults();

    // Mobile sidebar toggle
    const sidebar = document.getElementById("sidebar");
    const overlay = document.getElementById("sidebarOverlay");
    const menuBtn = document.getElementById("mobileMenuBtn");
    if (menuBtn && sidebar && overlay) {
      menuBtn.addEventListener("click", () => {
        sidebar.classList.toggle("open");
        overlay.classList.toggle("open");
      });
      overlay.addEventListener("click", () => {
        sidebar.classList.remove("open");
        overlay.classList.remove("open");
      });
    }

    // Close modals when clicking backdrop or [data-close-modal]
    document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) backdrop.classList.remove("open");
      });
    });
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-close-modal");
        closeModal(id);
      });
    });

    // Global confirm button
    const confirmBtn = document.getElementById("confirmModalProceed");
    if (confirmBtn) {
      confirmBtn.addEventListener("click", async () => {
        closeModal("confirmModal");
        if (confirmCallback) {
          const fn = confirmCallback;
          confirmCallback = null;
          await fn();
        }
      });
    }

    // Global Reset Demo Data button
    const resetBtn = document.getElementById("resetDemoBtn");
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        confirmAction(
          "Reset My Demo Workspace",
          "This restores only your personal demo workspace to the original engineering sample data. Continue?",
          async () => {
            try {
              const res = await api("/api/demo/reset", { method: "POST" });
              toast(res.message, "success");
              setTimeout(() => window.location.reload(), 650);
            } catch (err) {
              toast(err.message, "error");
            }
          }
        );
      });
    }
  }

  document.addEventListener("DOMContentLoaded", initGlobalControls);

  return {
    api,
    toast,
    esc,
    formatMinutes,
    formatDateShort,
    todayIso,
    daysUntil,
    deadlineBadge,
    priorityBadge,
    statusBadge,
    openModal,
    closeModal,
    confirmAction,
    refreshIcons,
  };
})();
