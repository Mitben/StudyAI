/**
 * Subjects & Syllabus Management controller.
 */

let allSubjects = [];
let allTopics = [];
const expandedSubjectIds = new Set();

function diffBadge(level) {
  const n = Number(level) || 3;
  const cls = n >= 4 ? "badge-rose" : n === 3 ? "badge-amber" : "badge-teal";
  return `<span class="badge ${cls}">Diff ${n}/5</span>`;
}

async function loadSyllabus() {
  try {
    const [subjRes, topicRes] = await Promise.all([
      StudySync.api("/api/subjects"),
      StudySync.api("/api/topics"),
    ]);
    allSubjects = subjRes.data;
    allTopics = topicRes.data;

    // Expand first subject by default on first visit
    if (expandedSubjectIds.size === 0 && allSubjects.length > 0) {
      expandedSubjectIds.add(allSubjects[0].id);
    }

    // Fill subject selector in Topic modal
    const selectEl = document.getElementById("topicSubjectId");
    selectEl.innerHTML = allSubjects.map((s) =>
      `<option value="${s.id}">${StudySync.esc(s.name)}</option>`
    ).join("");

    renderSubjects();
    StudySync.refreshIcons();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

function renderSubjects() {
  const container = document.getElementById("subjectsContainer");
  if (!allSubjects.length) {
    container.innerHTML = '<div class="card"><div class="empty-state">No subjects yet. Click <strong>Add Subject</strong> to get started.</div></div>';
    return;
  }

  container.innerHTML = allSubjects.map((subj) => {
    const topics = allTopics.filter((t) => t.subject_id === subj.id);
    const chapters = {};
    topics.forEach((t) => {
      if (!chapters[t.chapter]) chapters[t.chapter] = [];
      chapters[t.chapter].push(t);
    });
    const isExpanded = expandedSubjectIds.has(subj.id);

    const chaptersHtml = Object.keys(chapters).length === 0
      ? '<div class="empty-state" style="padding:16px;">No topics added under this subject yet.</div>'
      : Object.entries(chapters).map(([chapterName, list]) => `
          <div class="chapter-heading">${StudySync.esc(chapterName)}</div>
          ${list.map((t) => `
            <div class="topic-row ${t.is_completed ? "done" : ""}">
              <input type="checkbox" class="topic-check" ${t.is_completed ? "checked" : ""}
                onchange="toggleTopic(${t.id}, this.checked)" aria-label="Mark topic completed" />
              <div style="flex:1; min-width:0;">
                <div class="topic-title" style="font-weight:600; color:var(--navy);">${StudySync.esc(t.title)}</div>
                <div style="font-size:12px; color:var(--text-muted); display:flex; gap:8px; flex-wrap:wrap; margin-top:2px;">
                  ${diffBadge(t.difficulty)}
                  <span>Est. ${StudySync.formatMinutes(t.estimated_minutes)}</span>
                  ${t.is_completed ? '<span class="badge badge-teal">Completed</span>' : ""}
                </div>
              </div>
              <button type="button" class="btn btn-danger-soft btn-sm btn-icon" title="Delete topic" onclick="removeTopic(${t.id}, '${StudySync.esc(t.title).replace(/'/g, "\\'")}')">
                <i data-lucide="trash-2"></i>
              </button>
            </div>
          `).join("")}
        `).join("");

    return `
      <div class="subject-card ${isExpanded ? "expanded" : ""}" id="subjCard-${subj.id}">
        <div class="subject-card-head" onclick="toggleCard(${subj.id})">
          <div style="display:flex; align-items:center; gap:12px; min-width:0;">
            <span class="subject-dot" style="width:12px; height:12px; background:${StudySync.esc(subj.color)};"></span>
            <div style="min-width:0;">
              <div style="font-weight:700; color:var(--navy); font-size:15px;">
                ${StudySync.esc(subj.name)}
                ${subj.code ? `<span class="badge badge-muted" style="margin-left:6px;">${StudySync.esc(subj.code)}</span>` : ""}
              </div>
              <div style="font-size:12px; color:var(--text-muted); margin-top:2px;">
                ${subj.completed_topics}/${subj.total_topics} topics done · ${subj.pending_tasks} pending task(s)
                ${subj.target_grade ? ` · Target: ${StudySync.esc(subj.target_grade)}` : ""}
              </div>
            </div>
          </div>

          <div style="display:flex; align-items:center; gap:12px;" onclick="event.stopPropagation()">
            <div style="width:120px;">
              <div style="font-size:11.5px; font-weight:600; color:var(--navy); text-align:right; margin-bottom:4px;">${subj.completion_pct}%</div>
              <div class="progress-track">
                <div class="progress-fill" style="width:${subj.completion_pct}%; background:${StudySync.esc(subj.color)};"></div>
              </div>
            </div>
            <button type="button" class="btn btn-soft btn-sm" onclick="openTopicForSubject(${subj.id})">+ Topic</button>
            <button type="button" class="btn btn-danger-soft btn-sm btn-icon" title="Delete subject" onclick="removeSubject(${subj.id}, '${StudySync.esc(subj.name).replace(/'/g, "\\'")}')">
              <i data-lucide="trash-2"></i>
            </button>
          </div>
        </div>
        <div class="subject-card-body">
          ${chaptersHtml}
        </div>
      </div>
    `;
  }).join("");
}

function toggleCard(subjectId) {
  if (expandedSubjectIds.has(subjectId)) expandedSubjectIds.delete(subjectId);
  else expandedSubjectIds.add(subjectId);
  renderSubjects();
  StudySync.refreshIcons();
}

function openTopicForSubject(subjectId) {
  document.getElementById("topicSubjectId").value = subjectId;
  StudySync.openModal("topicModal");
}

async function toggleTopic(topicId, checked) {
  try {
    const res = await StudySync.api(`/api/topics/${topicId}`, {
      method: "PUT",
      body: { is_completed: checked ? 1 : 0 },
    });
    StudySync.toast(res.message, "success");
    await loadSyllabus();
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

function removeSubject(id, name) {
  StudySync.confirmAction(
    "Delete Subject",
    `Delete "${name}" along with all of its topics, tasks, and scheduled sessions?`,
    async () => {
      try {
        const res = await StudySync.api(`/api/subjects/${id}`, { method: "DELETE" });
        StudySync.toast(res.message, "success");
        expandedSubjectIds.delete(id);
        await loadSyllabus();
      } catch (err) {
        StudySync.toast(err.message, "error");
      }
    }
  );
}

function removeTopic(id, title) {
  StudySync.confirmAction(
    "Delete Topic",
    `Remove "${title}" from this syllabus?`,
    async () => {
      try {
        const res = await StudySync.api(`/api/topics/${id}`, { method: "DELETE" });
        StudySync.toast(res.message, "success");
        await loadSyllabus();
      } catch (err) {
        StudySync.toast(err.message, "error");
      }
    }
  );
}

document.addEventListener("DOMContentLoaded", async () => {
  await loadSyllabus();

  const params = new URLSearchParams(window.location.search);
  const action = params.get("action");
  if (action === "add-subject") {
    document.getElementById("subjectForm").reset();
    StudySync.openModal("subjectModal");
  } else if (action === "add-topic") {
    if (!allSubjects.length) {
      StudySync.toast("Add a subject first before adding topics.", "info");
      document.getElementById("subjectForm").reset();
      StudySync.openModal("subjectModal");
    } else {
      document.getElementById("topicForm").reset();
      StudySync.openModal("topicModal");
    }
  }

  document.getElementById("openAddSubjectBtn").addEventListener("click", () => {
    document.getElementById("subjectForm").reset();
    StudySync.openModal("subjectModal");
  });

  document.getElementById("openAddTopicBtn").addEventListener("click", () => {
    if (!allSubjects.length) {
      StudySync.toast("Add a subject first before adding topics.", "info");
      return;
    }
    document.getElementById("topicForm").reset();
    StudySync.openModal("topicModal");
  });

  document.getElementById("subjectForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await StudySync.api("/api/subjects", {
        method: "POST",
        body: {
          name: document.getElementById("subjName").value.trim(),
          code: document.getElementById("subjCode").value.trim(),
          target_grade: document.getElementById("subjGrade").value.trim(),
          difficulty_level: Number(document.getElementById("subjDiff").value),
          color: document.getElementById("subjColor").value,
        },
      });
      expandedSubjectIds.add(res.data.id);
      StudySync.closeModal("subjectModal");
      StudySync.toast(res.message, "success");
      await loadSyllabus();
    } catch (err) {
      StudySync.toast(err.message, "error");
    }
  });

  document.getElementById("topicForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const subjId = Number(document.getElementById("topicSubjectId").value);
      const res = await StudySync.api("/api/topics", {
        method: "POST",
        body: {
          subject_id: subjId,
          chapter: document.getElementById("topicChapter").value.trim(),
          title: document.getElementById("topicTitle").value.trim(),
          difficulty: Number(document.getElementById("topicDifficulty").value),
          estimated_minutes: Number(document.getElementById("topicMinutes").value),
        },
      });
      expandedSubjectIds.add(subjId);
      StudySync.closeModal("topicModal");
      StudySync.toast(res.message, "success");
      await loadSyllabus();
    } catch (err) {
      StudySync.toast(err.message, "error");
    }
  });
});
