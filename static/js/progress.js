/**
 * Progress Tracker page controller.
 */

let progSubjChart = null;
let progStatusChart = null;

async function loadProgress() {
  try {
    const filter = document.getElementById("progStatusFilter").value;
    const [sessRes, analyticsRes] = await Promise.all([
      StudySync.api(`/api/sessions?status=${encodeURIComponent(filter)}`),
      StudySync.api("/api/analytics"),
    ]);

    const sessions = sessRes.data;
    const a = analyticsRes.data;

    document.getElementById("progCompleted").textContent = a.sessions.counts.completed;
    document.getElementById("progScheduled").textContent = a.sessions.counts.scheduled;
    document.getElementById("progMissed").textContent = a.sessions.counts.skipped + a.sessions.counts.partial;
    document.getElementById("progActualHours").textContent = `${a.sessions.logged_actual_hours}h`;
    document.getElementById("progPlannedMeta").textContent = `of ${a.sessions.logged_planned_hours}h planned (logged)`;

    renderSessionsTable(sessions);
    renderCharts(a);
    StudySync.refreshIcons();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

function renderSessionsTable(sessions) {
  const tbody = document.getElementById("progressTableBody");
  if (!sessions.length) {
    tbody.innerHTML = '<tr><td colspan="7" class="empty-state">No study sessions found for this filter.</td></tr>';
    return;
  }

  tbody.innerHTML = sessions.map((s) => `
    <tr>
      <td style="white-space:nowrap;">
        <div style="font-weight:600; color:var(--navy);">${StudySync.formatDateShort(s.session_date)}</div>
        <div style="font-size:11.5px; color:var(--text-muted);">${StudySync.esc(s.start_time)}–${StudySync.esc(s.end_time)}</div>
      </td>
      <td>
        <div style="font-weight:600; color:var(--navy);">${StudySync.esc(s.title)}</div>
        ${s.session_type === "revision" ? '<span class="badge badge-teal">Revision</span>' : ""}
        ${s.session_type === "adaptive_reschedule" ? '<span class="badge badge-amber">Rescheduled</span>' : ""}
      </td>
      <td>
        <span style="display:inline-flex; align-items:center; gap:6px;">
          <span class="subject-dot" style="background:${StudySync.esc(s.subject_color)};"></span>
          ${StudySync.esc(s.subject_name)}
        </span>
      </td>
      <td>${s.planned_minutes}m</td>
      <td>
        <input type="number" min="0" max="600" value="${s.actual_minutes}"
          id="actualInput-${s.id}" style="width:76px; padding:5px 7px; font-size:12.5px;" />
      </td>
      <td>${StudySync.statusBadge(s.status)}</td>
      <td style="text-align:right; white-space:nowrap;">
        <button class="btn btn-teal-soft btn-sm" onclick="markSession(${s.id}, 'completed', ${s.planned_minutes}, false)">Complete</button>
        <button class="btn btn-outline btn-sm" onclick="markSession(${s.id}, 'partial', ${Math.round(s.planned_minutes / 2)}, false)">Partial</button>
        <button class="btn btn-danger-soft btn-sm" onclick="markSession(${s.id}, 'skipped', 0, false)">Skip</button>
        ${(s.status === "skipped" || s.status === "partial")
          ? `<button class="btn btn-soft btn-sm" onclick="adaptSession(${s.id})">Reschedule</button>`
          : ""}
      </td>
    </tr>
  `).join("");
}

function renderCharts(a) {
  if (!window.Chart) return;
  const ctx1 = document.getElementById("subjectPlannedActualChart");
  if (progSubjChart) progSubjChart.destroy();
  progSubjChart = new Chart(ctx1, {
    type: "bar",
    data: {
      labels: a.subject_time.map((s) => s.name.split(" ").slice(0, 2).join(" ")),
      datasets: [
        { label: "Planned (min)", data: a.subject_time.map((s) => s.planned_min), backgroundColor: "#d9e1f0", borderRadius: 5 },
        { label: "Actual (min)", data: a.subject_time.map((s) => s.actual_min), backgroundColor: "#1b2a4a", borderRadius: 5 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: { y: { beginAtZero: true, grid: { color: "#eef1f7" } }, x: { grid: { display: false } } },
    },
  });

  const ctx2 = document.getElementById("sessionStatusChart");
  if (progStatusChart) progStatusChart.destroy();
  progStatusChart = new Chart(ctx2, {
    type: "doughnut",
    data: {
      labels: ["Completed", "Scheduled", "Partial", "Skipped"],
      datasets: [{
        data: [
          a.sessions.counts.completed,
          a.sessions.counts.scheduled,
          a.sessions.counts.partial,
          a.sessions.counts.skipped,
        ],
        backgroundColor: ["#2f7d6d", "#6c5ce7", "#d49b35", "#c04556"],
        borderWidth: 0,
      }],
    },
    options: { responsive: true, maintainAspectRatio: false, cutout: "64%" },
  });
}

async function markSession(id, status, fallbackMinutes, autoReschedule) {
  const input = document.getElementById(`actualInput-${id}`);
  let actual = input ? Number(input.value) : fallbackMinutes;
  if (status === "skipped") actual = 0;
  else if (status === "completed" && actual <= 0) actual = fallbackMinutes;
  else if (status === "partial" && (actual <= 0 || actual >= fallbackMinutes * 2)) actual = fallbackMinutes;

  try {
    const res = await StudySync.api(`/api/sessions/${id}/status`, {
      method: "PUT",
      body: { status, actual_minutes: actual, auto_reschedule: autoReschedule },
    });
    StudySync.toast(res.message, "success");
    await loadProgress();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

async function adaptSession(id) {
  try {
    const res = await StudySync.api(`/api/schedule/adapt/${id}`, { method: "POST" });
    StudySync.toast(res.message, "success");
    await loadProgress();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("progStatusFilter").addEventListener("change", loadProgress);
  loadProgress();
});
