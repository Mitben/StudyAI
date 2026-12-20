/**
 * Student Profile page controller.
 */

function populatePreview(p) {
  if (!p) return;
  document.getElementById("profileAvatar").textContent = (p.name || "S").charAt(0).toUpperCase();
  document.getElementById("profilePreviewName").textContent = p.name || "Student";
  document.getElementById("profilePreviewCourse").textContent = `${p.course || ""} · ${p.academic_year || ""}`;
  document.getElementById("previewHours").textContent = `${p.daily_study_hours} hrs / day`;
  document.getElementById("previewWindow").textContent = `${p.preferred_start_time} – ${p.preferred_end_time}`;
  document.getElementById("previewBlock").textContent = `${p.session_duration_minutes}m / ${p.break_duration_minutes}m break`;
  document.getElementById("previewRevisions").textContent = `${(p.revision_intervals || "1,3,7").split(",").map((d) => d.trim() + "d").join(", ")}`;
}

async function loadProfile() {
  try {
    const res = await StudySync.api("/api/profile");
    const p = res.data;
    if (!p) return;

    document.getElementById("profName").value = p.name || "";
    document.getElementById("profYear").value = p.academic_year || "";
    document.getElementById("profCourse").value = p.course || "";
    document.getElementById("profSubjects").value = p.subjects_summary || "";
    document.getElementById("profHours").value = p.daily_study_hours ?? 4.0;
    document.getElementById("profTimingLabel").value = p.preferred_timings_label || "Morning & Early Evening";
    document.getElementById("profStartTime").value = p.preferred_start_time || "09:00";
    document.getElementById("profEndTime").value = p.preferred_end_time || "20:00";
    document.getElementById("profBlockMin").value = p.session_duration_minutes ?? 50;
    document.getElementById("profBreakMin").value = p.break_duration_minutes ?? 10;
    document.getElementById("profTargets").value = p.target_grades || "";
    document.getElementById("profDifficulty").value = p.difficulty_areas || "";
    document.getElementById("profRevIntervals").value = p.revision_intervals || "1,3,7";

    populatePreview(p);
  } catch (err) {
    StudySync.toast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadProfile();

  document.getElementById("profileForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("saveProfileBtn");
    btn.disabled = true;
    try {
      const payload = {
        name: document.getElementById("profName").value.trim(),
        academic_year: document.getElementById("profYear").value.trim(),
        course: document.getElementById("profCourse").value.trim(),
        subjects_summary: document.getElementById("profSubjects").value.trim(),
        daily_study_hours: Number(document.getElementById("profHours").value),
        preferred_timings_label: document.getElementById("profTimingLabel").value,
        preferred_start_time: document.getElementById("profStartTime").value,
        preferred_end_time: document.getElementById("profEndTime").value,
        session_duration_minutes: Number(document.getElementById("profBlockMin").value),
        break_duration_minutes: Number(document.getElementById("profBreakMin").value),
        target_grades: document.getElementById("profTargets").value.trim(),
        difficulty_areas: document.getElementById("profDifficulty").value.trim(),
        revision_intervals: document.getElementById("profRevIntervals").value.trim(),
      };
      const res = await StudySync.api("/api/profile", { method: "PUT", body: payload });
      populatePreview(res.data);
      StudySync.toast(res.message, "success");
    } catch (err) {
      StudySync.toast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });
});
