/**
 * Task Management page controller.
 */

let subjectsCache = [];
let topicsCache = [];
let tasksCache = [];

async function initTaskOptions() {
  const [sRes, tRes] = await Promise.all([
    StudySync.api("/api/subjects"),
    StudySync.api("/api/topics"),
  ]);
  subjectsCache = sRes.data;
  topicsCache = tRes.data;

  const filterSubj = document.getElementById("filterSubject");
  filterSubj.innerHTML = '<option value="">All Subjects</option>' +
    subjectsCache.map((s) => `<option value="${s.id}">${StudySync.esc(s.name)}</option>`).join("");

  const formSubj = document.getElementById("taskSubjectId");
  formSubj.innerHTML = subjectsCache.map((s) => `<option value="${s.id}">${StudySync.esc(s.name)}</option>`).join("");
  refreshTopicSelect(formSubj.value);
}

function refreshTopicSelect(subjectId, selectedTopicId = "") {
  const sel = document.getElementById("taskTopicId");
  const filtered = topicsCache.filter((t) => String(t.subject_id) === String(subjectId));
  sel.innerHTML = '<option value="">None</option>' +
    filtered.map((t) => `<option value="${t.id}">${StudySync.esc(t.title)}</option>`).join("");
  sel.value = selectedTopicId || "";
}

async function loadTasks() {
  try {
    const status = document.getElementById("filterStatus").value;
    const subj = document.getElementById("filterSubject").value;
    const cat = document.getElementById("filterCategory").value;
    const params = new URLSearchParams({ status, category: cat });
    if (subj) params.set("subject_id", subj);

    const res = await StudySync.api(`/api/tasks?${params.toString()}`);
    tasksCache = res.data;
    document.getElementById("taskCountLabel").textContent = `${tasksCache.length} task(s)`;
    renderTasks();
    StudySync.refreshIcons();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

function renderTasks() {
  const tbody = document.getElementById("tasksTableBody");
  if (!tasksCache.length) {
    tbody.innerHTML = '<tr><td colspan="9" class="empty-state">No tasks match your filter.</td></tr>';
    return;
  }

  tbody.innerHTML = tasksCache.map((t) => {
    const done = t.status === "completed";
    return `
      <tr style="${done ? "opacity:0.65;" : ""}">
        <td>
          <input type="checkbox" class="topic-check" ${done ? "checked" : ""}
            onchange="toggleTaskDone(${t.id}, this.checked)" aria-label="Mark completed" />
        </td>
        <td style="min-width:200px;">
          <div style="font-weight:600; color:var(--navy); ${done ? "text-decoration:line-through;" : ""}">${StudySync.esc(t.title)}</div>
          ${t.description ? `<div style="font-size:11.5px; color:var(--text-muted); margin-top:2px;">${StudySync.esc(t.description)}</div>` : ""}
        </td>
        <td>
          <span style="display:inline-flex; align-items:center; gap:6px; font-size:13px;">
            <span class="subject-dot" style="background:${StudySync.esc(t.subject_color)};"></span>
            ${StudySync.esc(t.subject_name)}
          </span>
        </td>
        <td><span class="badge badge-navy">${StudySync.esc(t.category)}</span></td>
        <td>${StudySync.deadlineBadge(t.deadline)}</td>
        <td>
          <div style="font-weight:600;">${StudySync.formatMinutes(t.estimated_minutes)}</div>
          ${t.logged_minutes > 0 ? `<div style="font-size:11px; color:var(--text-muted);">${StudySync.formatMinutes(t.logged_minutes)} logged</div>` : ""}
        </td>
        <td>
          <div>${StudySync.priorityBadge(t.priority)}</div>
          <div style="font-size:11px; color:var(--text-muted); margin-top:3px;" title="${StudySync.esc(t.priority_reason)}">
            Score: <strong>${t.priority_score}</strong> · Diff ${t.difficulty}/5
          </div>
        </td>
        <td>${StudySync.statusBadge(t.status)}</td>
        <td style="text-align:right; white-space:nowrap;">
          <button class="btn btn-outline btn-sm btn-icon" title="Edit task" onclick="editTask(${t.id})">
            <i data-lucide="pencil"></i>
          </button>
          <button class="btn btn-danger-soft btn-sm btn-icon" title="Delete task" onclick="deleteTask(${t.id}, '${StudySync.esc(t.title).replace(/'/g, "\\'")}')">
            <i data-lucide="trash-2"></i>
          </button>
        </td>
      </tr>
    `;
  }).join("");
}

function openCreateTask() {
  if (!subjectsCache.length) {
    StudySync.toast("Please add at least one subject before creating tasks.", "info");
    return;
  }
  document.getElementById("taskModalTitle").textContent = "Create Task";
  document.getElementById("taskForm").reset();
  document.getElementById("taskEditId").value = "";
  const d = new Date();
  d.setDate(d.getDate() + 3);
  document.getElementById("taskDeadline").value = d.toISOString().slice(0, 10);
  document.getElementById("taskDifficulty").value = "3";
  document.getElementById("taskPriority").value = "medium";
  document.getElementById("taskStatus").value = "pending";
  refreshTopicSelect(document.getElementById("taskSubjectId").value);
  StudySync.openModal("taskModal");
}

function editTask(taskId) {
  const t = tasksCache.find((x) => x.id === taskId);
  if (!t) return;
  document.getElementById("taskModalTitle").textContent = "Edit Task";
  document.getElementById("taskEditId").value = t.id;
  document.getElementById("taskTitle").value = t.title;
  document.getElementById("taskSubjectId").value = t.subject_id;
  refreshTopicSelect(t.subject_id, t.topic_id || "");
  document.getElementById("taskCategory").value = t.category;
  document.getElementById("taskDeadline").value = t.deadline;
  document.getElementById("taskMinutes").value = t.estimated_minutes;
  document.getElementById("taskDifficulty").value = String(t.difficulty);
  document.getElementById("taskPriority").value = t.priority;
  document.getElementById("taskStatus").value = t.status;
  document.getElementById("taskDesc").value = t.description || "";
  StudySync.openModal("taskModal");
}

async function toggleTaskDone(taskId, checked) {
  try {
    const res = await StudySync.api(`/api/tasks/${taskId}`, {
      method: "PUT",
      body: { status: checked ? "completed" : "pending" },
    });
    StudySync.toast(checked ? "Task marked completed!" : "Task reopened.", "success");
    await loadTasks();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

function deleteTask(taskId, title) {
  StudySync.confirmAction("Delete Task", `Delete "${title}" and its unstarted scheduled sessions?`, async () => {
    try {
      const res = await StudySync.api(`/api/tasks/${taskId}`, { method: "DELETE" });
      StudySync.toast(res.message, "success");
      await loadTasks();
    } catch (err) {
      StudySync.toast(err.message, "error");
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  await initTaskOptions();
  await loadTasks();

  if (new URLSearchParams(window.location.search).get("action") === "add-task") {
    openCreateTask();
  }

  document.getElementById("openAddTaskBtn").addEventListener("click", openCreateTask);
  document.getElementById("taskSubjectId").addEventListener("change", (e) => refreshTopicSelect(e.target.value));
  ["filterStatus", "filterSubject", "filterCategory"].forEach((id) => {
    document.getElementById(id).addEventListener("change", loadTasks);
  });

  document.getElementById("taskForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const editId = document.getElementById("taskEditId").value;
    const payload = {
      title: document.getElementById("taskTitle").value.trim(),
      subject_id: Number(document.getElementById("taskSubjectId").value),
      topic_id: document.getElementById("taskTopicId").value || null,
      category: document.getElementById("taskCategory").value,
      deadline: document.getElementById("taskDeadline").value,
      estimated_minutes: Number(document.getElementById("taskMinutes").value),
      difficulty: Number(document.getElementById("taskDifficulty").value),
      priority: document.getElementById("taskPriority").value,
      status: document.getElementById("taskStatus").value,
      description: document.getElementById("taskDesc").value.trim(),
    };
    try {
      const res = await StudySync.api(editId ? `/api/tasks/${editId}` : "/api/tasks", {
        method: editId ? "PUT" : "POST",
        body: payload,
      });
      StudySync.closeModal("taskModal");
      StudySync.toast(res.message, "success");
      await loadTasks();
    } catch (err) {
      StudySync.toast(err.message, "error");
    }
  });
});
