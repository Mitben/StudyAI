/**
 * Analytics & Readiness Dashboard controller.
 */

let trendChart = null;
let workloadChart = null;
let subjCompChart = null;
let taskBreakChart = null;

async function loadAnalytics() {
  try {
    const res = await StudySync.api("/api/analytics");
    const a = res.data;

    document.getElementById("anSyllabusPct").textContent = `${a.syllabus.overall_pct}%`;
    document.getElementById("anTopicsMeta").textContent = `${a.syllabus.completed_topics} / ${a.syllabus.total_topics} topics`;
    document.getElementById("anConsistencyPct").textContent = `${a.consistency.consistency_pct}%`;
    document.getElementById("anActiveDaysMeta").textContent = `${a.consistency.active_days_14} of ${a.consistency.total_days} active days`;
    document.getElementById("anWorkloadHrs").textContent = `${a.upcoming_workload.total_hours}h`;
    document.getElementById("anTasksDone").textContent = `${a.tasks.completed} / ${a.tasks.total}`;
    document.getElementById("anRevMeta").textContent = `${a.revisions.due_now} revision(s) due · ${a.revisions.completed} done`;

    if (!window.Chart) return;

    // 1. 14-day study hour trend
    if (trendChart) trendChart.destroy();
    trendChart = new Chart(document.getElementById("trend14Chart"), {
      type: "line",
      data: {
        labels: a.trends_14d.labels,
        datasets: [
          {
            label: "Actual Hours",
            data: a.trends_14d.actual_hours,
            borderColor: "#6c5ce7",
            backgroundColor: "rgba(108, 92, 231, 0.12)",
            tension: 0.32,
            fill: true,
          },
          {
            label: "Planned Hours",
            data: a.trends_14d.planned_hours,
            borderColor: "#1b2a4a",
            borderDash: [5, 4],
            tension: 0.25,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { y: { beginAtZero: true, grid: { color: "#eef1f7" } }, x: { grid: { display: false } } },
      },
    });

    // 2. Upcoming 7-day workload
    if (workloadChart) workloadChart.destroy();
    workloadChart = new Chart(document.getElementById("upcomingWorkloadChart"), {
      type: "bar",
      data: {
        labels: a.upcoming_workload.labels,
        datasets: [{
          label: "Scheduled Hours",
          data: a.upcoming_workload.hours,
          backgroundColor: "#1b2a4a",
          borderRadius: 6,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { y: { beginAtZero: true, grid: { color: "#eef1f7" } }, x: { grid: { display: false } } },
      },
    });

    // 3. Subject-wise completion
    if (subjCompChart) subjCompChart.destroy();
    subjCompChart = new Chart(document.getElementById("subjectCompletionChart"), {
      type: "bar",
      data: {
        labels: a.syllabus.by_subject.map((s) => s.name.split(" ").slice(0, 2).join(" ")),
        datasets: [{
          label: "Syllabus Completed (%)",
          data: a.syllabus.by_subject.map((s) => s.completion_pct),
          backgroundColor: a.syllabus.by_subject.map((s) => s.color),
          borderRadius: 6,
        }],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        scales: { x: { beginAtZero: true, max: 100, grid: { color: "#eef1f7" } }, y: { grid: { display: false } } },
      },
    });

    // 4. Completed vs pending tasks
    if (taskBreakChart) taskBreakChart.destroy();
    taskBreakChart = new Chart(document.getElementById("tasksBreakdownChart"), {
      type: "doughnut",
      data: {
        labels: ["Completed", "In Progress", "Pending"],
        datasets: [{
          data: [a.tasks.completed, a.tasks.in_progress, a.tasks.pending],
          backgroundColor: ["#2f7d6d", "#d49b35", "#6c5ce7"],
          borderWidth: 0,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false, cutout: "62%" },
    });

    StudySync.refreshIcons();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", loadAnalytics);
