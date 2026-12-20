/**
 * Spaced Revision Planner page controller.
 */

async function loadRevisions() {
  try {
    const status = document.getElementById("revStatusFilter").value;
    const res = await StudySync.api(`/api/revisions?status=${encodeURIComponent(status)}`);
    const { intervals, revisions } = res.data;

    document.getElementById("revIntervalsInput").value = intervals.join(",");
    const today = StudySync.todayIso();
    const dueCount = revisions.filter((r) => r.status === "pending" && r.scheduled_date <= today).length;
    document.getElementById("revisionSummaryText").textContent =
      `Active intervals: ${intervals.map((d) => "+" + d + "d").join(", ")} · ${revisions.length} shown · ${dueCount} due now`;

    const tbody = document.getElementById("revisionsTableBody");
    if (!revisions.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="empty-state">No revisions scheduled yet. Complete a topic in Subjects &amp; Syllabus to auto-generate revisions!</td></tr>';
      return;
    }

    tbody.innerHTML = revisions.map((r) => {
      const isDue = r.status === "pending" && r.scheduled_date <= today;
      return `
        <tr style="${r.status === "completed" ? "opacity:0.65;" : ""}">
          <td>
            <div style="font-weight:600; color:var(--navy);">${StudySync.esc(r.topic_title)}</div>
            <div style="font-size:11.5px; color:var(--text-muted);">${StudySync.esc(r.topic_chapter)}</div>
          </td>
          <td>
            <span style="display:inline-flex; align-items:center; gap:6px;">
              <span class="subject-dot" style="background:${StudySync.esc(r.subject_color)};"></span>
              ${StudySync.esc(r.subject_name)}
            </span>
          </td>
          <td><span class="badge badge-navy">Rev #${r.revision_number}</span></td>
          <td>+${r.interval_days} day(s)</td>
          <td>
            ${isDue ? '<span class="badge badge-rose">Due Now</span> ' : ""}
            ${StudySync.formatDateShort(r.scheduled_date)}
          </td>
          <td>${StudySync.statusBadge(r.status)}</td>
          <td style="text-align:right; white-space:nowrap;">
            ${r.status !== "completed"
              ? `<button class="btn btn-teal-soft btn-sm" onclick="setRevisionStatus(${r.id}, 'completed')">Mark Done</button>`
              : `<button class="btn btn-outline btn-sm" onclick="setRevisionStatus(${r.id}, 'pending')">Reopen</button>`}
            ${r.status === "pending"
              ? `<button class="btn btn-danger-soft btn-sm" onclick="setRevisionStatus(${r.id}, 'skipped')">Skip</button>`
              : ""}
          </td>
        </tr>
      `;
    }).join("");

    StudySync.refreshIcons();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

async function setRevisionStatus(id, status) {
  try {
    const res = await StudySync.api(`/api/revisions/${id}/status`, {
      method: "PUT",
      body: { status },
    });
    StudySync.toast(res.message, "success");
    await loadRevisions();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("revStatusFilter").addEventListener("change", loadRevisions);
  document.getElementById("revisionConfigForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await StudySync.api("/api/revisions/config", {
        method: "PUT",
        body: {
          intervals: document.getElementById("revIntervalsInput").value.trim(),
          rebuild_pending: document.getElementById("rebuildPendingCheck").checked,
        },
      });
      StudySync.toast(res.message, "success");
      await loadRevisions();
    } catch (err) {
      StudySync.toast(err.message, "error");
    }
  });
  loadRevisions();
});
