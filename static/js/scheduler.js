/**
 * Personalized Study Scheduler & Adaptive Timetable controller.
 */

let scheduleData = null;

async function loadSchedule() {
  try {
    const startInput = document.getElementById("scheduleStartDate");
    const startDate = startInput.value || StudySync.todayIso();
    startInput.value = startDate;

    const res = await StudySync.api(`/api/schedule?start_date=${encodeURIComponent(startDate)}&days=7`);
    scheduleData = res.data;

    const totalMin = scheduleData.sessions.reduce((acc, s) => acc + s.planned_minutes, 0);
    const prof = scheduleData.profile;
    document.getElementById("scheduleMeta").textContent =
      `${scheduleData.sessions.length} sessions · ${(totalMin / 60).toFixed(1)}h planned · Budget ${prof ? prof.daily_study_hours : 4}h/day`;

    renderTimetable(scheduleData);
    renderAdaptiveReport(scheduleData.duration_adjustments);
    StudySync.refreshIcons();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

function renderTimetable(data) {
  const grid = document.getElementById("timetableGrid");
  const today = StudySync.todayIso();
  const [y, m, d] = data.start_date.split("-").map(Number);

  const columns = [];
  for (let i = 0; i < 7; i++) {
    const dt = new Date(y, m - 1, d + i);
    const iso = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
    const daySessions = data.sessions.filter((s) => s.session_date === iso);
    const dayMins = daySessions.reduce((a, b) => a + b.planned_minutes, 0);
    const dayName = dt.toLocaleDateString(undefined, { weekday: "short" });
    const dayDate = dt.toLocaleDateString(undefined, { month: "short", day: "numeric" });

    const blocksHtml = daySessions.length === 0
      ? '<div style="font-size:12px; color:var(--text-light); text-align:center; padding:18px 6px;">Free / No sessions</div>'
      : daySessions.map((s) => {
          const typeTag = s.session_type === "revision"
            ? '<span class="badge badge-teal">Revision</span>'
            : s.session_type === "adaptive_reschedule"
              ? '<span class="badge badge-amber">Rescheduled</span>'
              : "";
          return `
            <div class="tt-block status-${StudySync.esc(s.status)}" style="border-left-color:${StudySync.esc(s.subject_color)}"
                 onclick="openSessionModal(${s.id})">
              <div class="tt-time">
                <span>${StudySync.esc(s.start_time)}–${StudySync.esc(s.end_time)}</span>
                <span>${s.planned_minutes}m</span>
              </div>
              <div class="tt-title">${StudySync.esc(s.title)}</div>
              <div class="tt-subject">
                <span class="subject-dot" style="background:${StudySync.esc(s.subject_color)};"></span>
                <span>${StudySync.esc(s.subject_name)}</span>
              </div>
              <div class="tt-tags">
                ${StudySync.statusBadge(s.status)}
                ${typeTag}
                ${s.priority_score > 0 && s.session_type !== "revision" ? `<span class="badge badge-muted">P:${s.priority_score}</span>` : ""}
              </div>
            </div>
          `;
        }).join("");

    columns.push(`
      <div class="day-column ${iso === today ? "is-today" : ""}">
        <div class="day-col-header">
          <div>
            <div class="day-name">${dayName} ${iso === today ? "· Today" : ""}</div>
            <div class="day-date">${dayDate}</div>
          </div>
          <span class="day-total">${(dayMins / 60).toFixed(1)}h</span>
        </div>
        ${blocksHtml}
      </div>
    `);
  }

  grid.innerHTML = columns.join("");
}

function renderAdaptiveReport(report) {
  const tbody = document.getElementById("adaptiveReportBody");
  if (!report || !report.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="empty-state">No subjects found.</td></tr>';
    return;
  }
  tbody.innerHTML = report.map((r) => `
    <tr>
      <td>
        <span style="display:inline-flex; align-items:center; gap:7px; font-weight:600; color:var(--navy);">
          <span class="subject-dot" style="background:${StudySync.esc(r.color)};"></span>
          ${StudySync.esc(r.subject_name)}
        </span>
      </td>
      <td>${r.sample_count}</td>
      <td>${r.sample_count > 0 ? `${r.avg_estimated}m est vs ${r.avg_actual}m actual` : "—"}</td>
      <td>
        <span class="badge ${r.factor > 1.05 ? "badge-amber" : r.factor < 0.95 ? "badge-teal" : "badge-muted"}">
          ${r.factor.toFixed(2)}×
        </span>
      </td>
      <td style="font-size:12.5px; color:var(--text-muted);">${StudySync.esc(r.reason)}</td>
    </tr>
  `).join("");
}

function openSessionModal(sessionId) {
  const s = scheduleData.sessions.find((x) => x.id === sessionId);
  if (!s) return;
  document.getElementById("sessEditId").value = s.id;
  document.getElementById("sessModalTitle").textContent = s.title;
  document.getElementById("sessModalMeta").textContent =
    `${s.subject_name} · ${StudySync.formatDateShort(s.session_date)} (${s.start_time}–${s.end_time}, planned ${s.planned_minutes}m)`;
  document.getElementById("sessPriorityBox").innerHTML =
    `<div><strong>Priority Score: ${s.priority_score}</strong><br><span style="color:var(--text-muted); font-size:12.5px;">${StudySync.esc(s.priority_reason || "Scheduled based on availability.")}</span></div>`;
  document.getElementById("sessStatusSelect").value = s.status;
  document.getElementById("sessActualMinutes").value = s.actual_minutes > 0 ? s.actual_minutes : s.planned_minutes;
  document.getElementById("sessNotes").value = s.notes || "";
  document.getElementById("sessAutoReschedule").checked = true;
  StudySync.openModal("sessionModal");
}

document.addEventListener("DOMContentLoaded", () => {
  const startInput = document.getElementById("scheduleStartDate");
  startInput.value = StudySync.todayIso();
  startInput.addEventListener("change", loadSchedule);

  document.getElementById("regenerateScheduleBtn").addEventListener("click", async () => {
    const btn = document.getElementById("regenerateScheduleBtn");
    btn.disabled = true;
    try {
      const res = await StudySync.api("/api/schedule/generate", {
        method: "POST",
        body: { start_date: startInput.value, days: 7 },
      });
      StudySync.toast(res.message, "success");
      await loadSchedule();
    } catch (err) {
      StudySync.toast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("sessStatusSelect").addEventListener("change", (e) => {
    const s = scheduleData?.sessions.find((x) => String(x.id) === document.getElementById("sessEditId").value);
    if (!s) return;
    if (e.target.value === "skipped") document.getElementById("sessActualMinutes").value = 0;
    else if (e.target.value === "completed") document.getElementById("sessActualMinutes").value = s.planned_minutes;
    else if (e.target.value === "partial") document.getElementById("sessActualMinutes").value = Math.round(s.planned_minutes / 2);
  });

  document.getElementById("sessStatusForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("sessEditId").value;
    try {
      const res = await StudySync.api(`/api/sessions/${id}/status`, {
        method: "PUT",
        body: {
          status: document.getElementById("sessStatusSelect").value,
          actual_minutes: Number(document.getElementById("sessActualMinutes").value),
          notes: document.getElementById("sessNotes").value.trim(),
          auto_reschedule: document.getElementById("sessAutoReschedule").checked,
        },
      });
      StudySync.closeModal("sessionModal");
      StudySync.toast(res.message, "success");
      await loadSchedule();
    } catch (err) {
      StudySync.toast(err.message, "error");
    }
  });

  loadSchedule();
});
