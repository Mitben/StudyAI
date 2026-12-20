/**
 * Dashboard page controller.
 * Fetches live statistics directly from SQLite via /api/dashboard.
 */

let weeklyChart = null;
let latestDashboardData = null;

async function loadDashboard() {
  try {
    const res = await StudySync.api("/api/dashboard");
    const d = res.data;
    latestDashboardData = d;

    const hasSubjects = d.subjects.length > 0;
    const hasTasks = d.pending_tasks_count > 0 || d.completed_tasks_count > 0;
    const hasSessions = d.today_sessions.length > 0 || d.weekly_planned_hours > 0 || d.weekly_actual_hours > 0;
    const hasWeeklyActivity = d.weekly_planned_hours > 0 || d.weekly_actual_hours > 0;
    const isFreshEmpty = !hasSubjects && !hasTasks && !hasSessions && !d.profile;

    // Welcome banner
    const welcomeActions = document.getElementById("welcomeActions");
    if (d.profile?.name) {
      document.getElementById("welcomeHeading").textContent = `Welcome back, ${d.profile.name}!`;
      const subParts = [];
      if (d.profile.course) subParts.push(d.profile.course);
      if (d.profile.daily_study_hours) subParts.push(`${d.profile.daily_study_hours}h daily target`);
      if (d.due_revisions_count > 0) subParts.push(`${d.due_revisions_count} revision(s) due`);
      document.getElementById("welcomeSubtext").textContent = subParts.join(" · ") || "Ready to plan your study week.";
    } else {
      document.getElementById("welcomeHeading").textContent = "Welcome to StudySync!";
      document.getElementById("welcomeSubtext").textContent =
        "Let's set up your study workspace. Start by adding your subjects, topics, tasks, and daily study availability.";
    }

    if (isFreshEmpty || (!hasSubjects && !hasTasks)) {
      welcomeActions.innerHTML = `
        <a href="/subjects?action=add-subject" class="btn btn-primary">
          <i data-lucide="book-plus"></i><span>Add a Subject</span>
        </a>
        <a href="/subjects?action=add-topic" class="btn btn-outline" style="background:rgba(255,255,255,0.12); color:#fff; border-color:rgba(255,255,255,0.22);">
          <i data-lucide="file-plus-2"></i><span>Add a Topic</span>
        </a>
        <a href="/tasks?action=add-task" class="btn btn-outline" style="background:rgba(255,255,255,0.12); color:#fff; border-color:rgba(255,255,255,0.22);">
          <i data-lucide="plus"></i><span>Create a Task</span>
        </a>
        <a href="/profile" class="btn btn-outline" style="background:rgba(255,255,255,0.12); color:#fff; border-color:rgba(255,255,255,0.22);">
          <i data-lucide="clock"></i><span>Set Study Availability</span>
        </a>
      `;
    } else {
      welcomeActions.innerHTML = `
        <a href="/tasks?action=add-task" class="btn btn-outline" style="background:rgba(255,255,255,0.12); color:#fff; border-color:rgba(255,255,255,0.22);">
          <i data-lucide="plus"></i><span>Add Task</span>
        </a>
        <a href="/scheduler" class="btn btn-primary">
          <i data-lucide="calendar-days"></i><span>View Timetable</span>
        </a>
      `;
    }

    // KPI Cards (avoid showing misleading sample percentages or zeroed stats when blank)
    document.getElementById("statPending").textContent = d.pending_tasks_count;
    document.getElementById("statOverdueMeta").textContent = !hasTasks
      ? "No tasks added yet"
      : d.overdue_tasks_count > 0
        ? `${d.overdue_tasks_count} overdue deadline(s)`
        : "No overdue tasks";

    document.getElementById("statCompleted").textContent = d.completed_tasks_count;

    document.getElementById("statWeeklyHours").textContent = hasWeeklyActivity ? `${d.weekly_actual_hours}h` : "—";
    document.getElementById("statPlannedMeta").textContent = hasWeeklyActivity
      ? `vs ${d.weekly_planned_hours}h planned`
      : "No study sessions logged yet";

    document.getElementById("statSyllabusPct").textContent = d.total_topics > 0 ? `${d.overall_syllabus_pct}%` : "—";
    document.getElementById("statTopicsMeta").textContent = d.total_topics > 0
      ? `${d.completed_topics} / ${d.total_topics} topics · ${d.due_revisions_count} rev due`
      : "No topics added yet";

    // Today's schedule
    document.getElementById("todayMeta").textContent = d.today_total_count > 0
      ? `${d.today_completed_count} of ${d.today_total_count} session(s) completed today (${StudySync.formatDateShort(d.today_date)})`
      : "No sessions scheduled for today";

    const listEl = document.getElementById("todayScheduleList");
    if (!d.today_sessions.length) {
      if (!hasSubjects || !hasTasks) {
        listEl.innerHTML = `
          <div class="empty-state" style="display:flex; flex-direction:column; align-items:center; gap:10px;">
            <i data-lucide="calendar-clock" style="width:28px; height:28px; color:var(--text-light);"></i>
            <div>Your study schedule will appear here once you add your subjects and tasks.</div>
            <div style="display:flex; gap:8px; flex-wrap:wrap; justify-content:center;">
              <a href="/subjects?action=add-subject" class="btn btn-soft btn-sm">Add a Subject</a>
              <a href="/tasks?action=add-task" class="btn btn-outline btn-sm">Create a Task</a>
              <a href="/profile" class="btn btn-outline btn-sm">Set Study Availability</a>
            </div>
          </div>`;
      } else {
        listEl.innerHTML = `
          <div class="empty-state">
            No study sessions scheduled for today. Click <strong>Generate Schedule</strong> to build your timetable.
          </div>`;
      }
    } else {
      listEl.innerHTML = d.today_sessions.map((s) => `
        <div class="session-item" style="border-left-color: ${StudySync.esc(s.subject_color)}">
          <div class="session-time">
            ${StudySync.esc(s.start_time)}
            <span>to ${StudySync.esc(s.end_time)} · ${s.planned_minutes}m</span>
          </div>
          <div class="session-body">
            <div class="session-title">${StudySync.esc(s.title)}</div>
            <div class="session-meta">
              <span><span class="subject-dot" style="background:${StudySync.esc(s.subject_color)}; margin-right:5px;"></span>${StudySync.esc(s.subject_name)}</span>
              ${s.session_type === "revision" ? '<span class="badge badge-teal">Revision</span>' : ""}
              ${s.session_type === "adaptive_reschedule" ? '<span class="badge badge-amber">Rescheduled</span>' : ""}
            </div>
          </div>
          <div style="display:flex; align-items:center; gap:8px;">
            ${StudySync.statusBadge(s.status)}
            ${s.status === "scheduled" ? `<button class="btn btn-teal-soft btn-sm" onclick="quickCompleteSession(${s.id}, ${s.planned_minutes})">Done</button>` : ""}
          </div>
        </div>
      `).join("");
    }

    // Subject progress bars
    const subjEl = document.getElementById("subjectProgressList");
    if (!d.subjects.length) {
      subjEl.innerHTML = `
        <div class="empty-state" style="display:flex; flex-direction:column; align-items:center; gap:10px;">
          <i data-lucide="book-open" style="width:28px; height:28px; color:var(--text-light);"></i>
          <div>You haven't added any subjects yet.</div>
          <div style="display:flex; gap:8px; flex-wrap:wrap; justify-content:center;">
            <a href="/subjects?action=add-subject" class="btn btn-soft btn-sm">Add a Subject</a>
            <a href="/subjects?action=add-topic" class="btn btn-outline btn-sm">Add a Topic</a>
          </div>
        </div>`;
    } else {
      subjEl.innerHTML = d.subjects.map((s) => `
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; font-size:13px;">
            <span style="font-weight:600; color:var(--navy); display:flex; align-items:center; gap:8px;">
              <span class="subject-dot" style="background:${StudySync.esc(s.color)};"></span>
              ${StudySync.esc(s.name)}
            </span>
            <span style="color:var(--text-muted);">${s.total_topics > 0 ? `${s.completed_topics}/${s.total_topics} topics (${s.completion_pct}%)` : "No topics yet"}</span>
          </div>
          <div class="progress-track">
            <div class="progress-fill" style="width:${s.completion_pct}%; background:${StudySync.esc(s.color)};"></div>
          </div>
        </div>
      `).join("");
    }

    // Upcoming deadlines
    const dlEl = document.getElementById("upcomingDeadlinesList");
    if (!d.upcoming_deadlines.length) {
      dlEl.innerHTML = `
        <div class="empty-state" style="display:flex; flex-direction:column; align-items:center; gap:10px;">
          <i data-lucide="calendar-check-2" style="width:28px; height:28px; color:var(--text-light);"></i>
          <div>No upcoming deadlines.</div>
          <a href="/tasks?action=add-task" class="btn btn-soft btn-sm">Create a Task</a>
        </div>`;
    } else {
      dlEl.innerHTML = d.upcoming_deadlines.map((t) => `
        <div style="display:flex; align-items:center; justify-content:space-between; gap:12px; padding:10px 12px; border:1px solid var(--border); border-radius:8px;">
          <div style="min-width:0;">
            <div style="font-weight:600; color:var(--navy); white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${StudySync.esc(t.title)}</div>
            <div style="font-size:12px; color:var(--text-muted); margin-top:2px;">
              ${StudySync.esc(t.subject_name)} · ${StudySync.esc(t.category)} · ${StudySync.formatMinutes(t.estimated_minutes)}
            </div>
          </div>
          <div style="display:flex; gap:6px; align-items:center; flex-shrink:0;">
            ${StudySync.priorityBadge(t.priority)}
            ${StudySync.deadlineBadge(t.deadline)}
          </div>
        </div>
      `).join("");
    }

    // Weekly Progress Chart (hide chart completely when there is no real study data)
    renderWeeklyChart(d.weekly_chart, hasWeeklyActivity);
    StudySync.refreshIcons();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

function renderWeeklyChart(chartData, hasData) {
  const ctx = document.getElementById("weeklyProgressChart");
  const emptyEl = document.getElementById("weeklyChartEmpty");
  if (!ctx) return;

  if (!hasData) {
    if (weeklyChart) {
      weeklyChart.destroy();
      weeklyChart = null;
    }
    ctx.style.display = "none";
    if (emptyEl) emptyEl.style.display = "flex";
    return;
  }

  ctx.style.display = "block";
  if (emptyEl) emptyEl.style.display = "none";
  if (!window.Chart) return;
  if (weeklyChart) weeklyChart.destroy();

  weeklyChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: chartData.labels,
      datasets: [
        {
          label: "Planned (hrs)",
          data: chartData.planned_hours,
          backgroundColor: "#d9e1f0",
          borderRadius: 6,
          barPercentage: 0.72,
        },
        {
          label: "Actual (hrs)",
          data: chartData.actual_hours,
          backgroundColor: "#6c5ce7",
          borderRadius: 6,
          barPercentage: 0.72,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: {
          beginAtZero: true,
          grid: { color: "#eef1f7" },
          title: { display: true, text: "Hours" },
        },
        x: { grid: { display: false } },
      },
    },
  });
}

async function quickCompleteSession(sessionId, plannedMinutes) {
  try {
    const res = await StudySync.api(`/api/sessions/${sessionId}/status`, {
      method: "PUT",
      body: { status: "completed", actual_minutes: plannedMinutes },
    });
    StudySync.toast(res.message, "success");
    await loadDashboard();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadDashboard();
  const btn = document.getElementById("dashGenerateBtn");
  if (btn) {
    btn.addEventListener("click", async () => {
      if (latestDashboardData && (!latestDashboardData.subjects.length || latestDashboardData.pending_tasks_count === 0)) {
        StudySync.toast("Add at least one subject and pending task before generating a schedule.", "info");
        return;
      }
      btn.disabled = true;
      try {
        const res = await StudySync.api("/api/schedule/generate", {
          method: "POST",
          body: { days: 7 },
        });
        StudySync.toast(res.message, "success");
        await loadDashboard();
      } catch (err) {
        StudySync.toast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });
  }
});
