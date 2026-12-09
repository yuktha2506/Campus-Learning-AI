if (location.pathname === "/dashboard") {
  activateWorkspaceView("dashboard", "dashboard", "Study Dashboard");

  const modules = {
    study: { name: "Study set", path: "/studio" },
    exam: { name: "Exam paper", path: "/exam-predictor" },
    infographic: { name: "Infographic", path: "/infographic" },
    trailer: { name: "Study trailer", path: "/trailer" },
  };
  const plannerForm = find("#dashboard-planner");
  const subject = find("#planner-subject");
  const examDate = find("#planner-date");
  const plannerSave = find("#planner-save");
  const plannerClear = find("#planner-clear");
  const dateFormat = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
  const examDateFormat = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

  function setMessage(selector, message, error = false) {
    const node = find(selector);
    node.textContent = message;
    node.classList.toggle("error", error);
  }

  function workUrl(entry) {
    return `${modules[entry.kind].path}?${new URLSearchParams({ saved: entry.id })}`;
  }

  function displayRecent(items, owner) {
    const entries = items.filter((item) => modules[item.kind]);
    const list = find("#recent-list");
    const empty = find("#recent-empty");
    empty.hidden = Boolean(entries.length);
    list.hidden = !entries.length;
    empty.textContent = owner ? "Saved work will appear here. Choose Save to dashboard on a generated result."
      : "Sign in to save work and continue it later from this browser.";
    list.replaceChildren(...entries.map((entry) => {
      const row = element("li", null, "dashboard-work-row");
      const tag = element("span", modules[entry.kind].name, "dashboard-kind");
      tag.dataset.kind = entry.kind;
      const details = element("div", null, "dashboard-work-details");
      details.append(tag, element("strong", entry.title), element("small", dateFormat.format(entry.updatedAt)));
      const actions = element("div", null, "dashboard-inline-actions");
      const open = element("a", "Open", "account-button");
      open.href = workUrl(entry);
      open.setAttribute("aria-label", `Open ${entry.title}`);
      const remove = element("button", "Remove", "dashboard-remove");
      remove.type = "button";
      remove.setAttribute("aria-label", `Remove ${entry.title} from the dashboard`);
      remove.addEventListener("click", async () => {
        if (!confirm(`Remove “${entry.title}” from your dashboard?`)) return;
        try {
          await workspace.remove(entry.id);
          await refresh();
          setMessage("#recent-status", "Removed from the dashboard.");
          find("#recent-title").focus();
        } catch {
          setMessage("#recent-status", "Could not remove this item. Try again.", true);
        }
      });
      actions.append(open, remove);
      row.append(details, actions);
      return row;
    }));

    const unfinished = entries.find((entry) => entry.kind === "study" && !entry.data.progress?.graded
      && entry.data.progress?.answers.some((answer) => answer.trim()));
    const last = unfinished || entries[0];
    find("#dashboard-resume").hidden = !last;
    if (last) {
      find("#resume-detail").textContent = last.title;
      const link = find("#resume-link");
      link.href = workUrl(last);
      link.textContent = unfinished ? "Resume quiz" : "Open last item";
    }
  }

  function displayScores(scores, owner) {
    const empty = find("#scores-empty");
    const list = find("#scores-list");
    empty.hidden = Boolean(scores.length);
    list.hidden = !scores.length;
    empty.textContent = owner ? "Finish a quiz in Study Studio to see your score here." : "Sign in to track your quiz scores.";
    list.replaceChildren(...scores.map((score) => {
      const row = element("li", null, "dashboard-score");
      const header = element("div", null, "dashboard-score-label");
      header.append(element("strong", score.title), element("span", `${score.correct} / ${score.total}`));
      const bar = element("progress");
      bar.value = score.correct;
      bar.max = score.total;
      bar.setAttribute("aria-label", `Score on ${score.title}`);
      row.append(header, bar, element("small", dateFormat.format(score.updatedAt)));
      return row;
    }));
  }

  function displayExam(exam) {
    subject.value = exam?.subject || "";
    examDate.value = exam?.date || "";
    plannerClear.hidden = !exam;
    const countdown = find("#exam-countdown");
    countdown.hidden = !exam;
    if (!exam) return;
    const now = new Date();
    const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
    const when = new Date(`${exam.date}T00:00:00Z`);
    const days = Math.round((when.getTime() - today) / 86400000);
    find("#countdown-value").textContent = days > 0 ? `${days} ${days === 1 ? "day" : "days"} to go`
      : days === 0 ? "Exam today" : "Exam date passed";
    find("#countdown-details").textContent = [exam.subject, examDateFormat.format(when)].filter(Boolean).join(" · ");
  }

  async function refresh() {
    const { owner, work, scores, exam } = await workspace.snapshot();
    displayRecent(work, owner);
    displayScores(scores, owner);
    find("#planner-guest").hidden = Boolean(owner);
    plannerForm.hidden = !owner;
    displayExam(exam);
  }

  async function updatePlan(exam) {
    plannerSave.disabled = true;
    plannerClear.disabled = true;
    try {
      await workspace.planner(exam);
      displayExam(exam);
      setMessage("#planner-status", exam ? "Exam date saved." : "Exam date cleared.");
      if (!exam) examDate.focus();
    } catch {
      setMessage("#planner-status", "Could not save the exam date in this browser.", true);
    } finally {
      plannerSave.disabled = false;
      plannerClear.disabled = false;
    }
  }

  plannerForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!examDate.value) {
      setMessage("#planner-status", "Choose an exam date first.", true);
      examDate.focus();
      return;
    }
    updatePlan({ subject: subject.value.trim(), date: examDate.value });
  });
  plannerClear.addEventListener("click", () => updatePlan(null));

  function initializeDashboard() {
    refresh().catch(() => {
      find("#recent-empty").textContent = "Saved work could not be loaded in this browser.";
      find("#scores-empty").textContent = "Quiz scores could not be loaded.";
      setMessage("#planner-status", "Exam settings could not be loaded.", true);
    });
  }

  initializeDashboard();
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) initializeDashboard();
  });
}
