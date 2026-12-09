const find = (selector) => document.querySelector(selector);
const studyForm = find("#study-form");
const quizForm = find("#quiz-form");
const input = find("#file-input");
const dropzone = find("#dropzone");
const browse = find("#browse");
const sample = find("#sample");
const removeFile = find("#remove-file");
const generate = find("#generate");
const status = find("#status");
const results = find("#results");
const quizOutput = find("#quiz-output");
const grade = find("#grade");
const retry = find("#retry");
const score = find("#score");
let selectedFile = null;
let selectionVersion = 0;
let questions = [];
let busy = false;
let loadingSample = false;
let studyFilename = "";
let quizProgress = { answers: [], graded: false };
const studySave = dashboardSave("study", find("#save-study"), find("#save-study-status"));

function activateWorkspaceView(view, nav, title) {
  find("#study-view").hidden = true;
  find(`#${view}-view`).hidden = false;
  find("#module-title").textContent = title;
  document.title = `${title} · Campus Learning AI`;
  find("#studio-nav").classList.remove("current");
  find("#studio-nav").removeAttribute("aria-current");
  const activeLink = find(`#${nav}-nav`);
  activeLink.classList.add("current");
  activeLink.setAttribute("aria-current", "page");
}

async function updateAccountMenu(refresh = false) {
  const email = await workspace.account(refresh);
  find("#sign-in").hidden = Boolean(email);
  find("#signed-in").hidden = !email;
  find("#sidebar-account").hidden = !email;
  const accountEmail = find("#account-email");
  accountEmail.textContent = email || "";
  accountEmail.title = email || "";
}

updateAccountMenu();
window.addEventListener("pageshow", (event) => {
  if (event.persisted) updateAccountMenu(true);
});

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function announce(message = "", error = false) {
  status.textContent = message;
  status.classList.toggle("error", error);
}

function updateControls() {
  browse.disabled = busy;
  sample.disabled = busy || loadingSample;
  removeFile.disabled = busy;
  generate.disabled = busy;
  find("#generate span").textContent = busy ? "Generating…" : "Generate study set";
}

function selectFile(file) {
  selectionVersion += 1;
  if (file && !/\.(pdf|docx|txt|md)$/i.test(file.name)) {
    announce("Choose a PDF, DOCX, TXT, or Markdown file.", true);
    return;
  }
  if (file && (file.size === 0 || file.size > 10 * 1024 * 1024)) {
    announce("Choose a nonempty file up to 10 MB.", true);
    return;
  }
  selectedFile = file;
  find("#file-row").hidden = !file;
  results.hidden = true;
  if (file) {
    const size = file.size < 1024 * 1024
      ? `${Math.max(1, Math.round(file.size / 1024))} KB`
      : `${(file.size / (1024 * 1024)).toFixed(1)} MB`;
    find("#file-name").textContent = file.name;
    find("#file-size").textContent = size;
    announce(`${file.name} is ready to use.`);
  } else {
    announce("File removed.");
  }
}

browse.addEventListener("click", () => input.click());
input.addEventListener("change", () => {
  if (input.files.length) selectFile(input.files[0]);
  input.value = "";
});
removeFile.addEventListener("click", () => {
  selectFile(null);
  browse.focus();
});

dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  event.dataTransfer.dropEffect = busy ? "none" : "copy";
  dropzone.classList.toggle("dragging", !busy);
});
dropzone.addEventListener("dragleave", (event) => {
  if (!dropzone.contains(event.relatedTarget)) dropzone.classList.remove("dragging");
});
dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("dragging");
  if (busy) return;
  const files = event.dataTransfer.files;
  if (files.length === 1) selectFile(files[0]);
  if (files.length > 1) announce("Add one file at a time.", true);
});

sample.addEventListener("click", async () => {
  const version = selectionVersion;
  loadingSample = true;
  updateControls();
  try {
    const response = await fetch("/sample-notes.txt");
    if (!response.ok) throw new Error();
    const notes = await response.blob();
    if (version === selectionVersion && !busy) selectFile(new File([notes], "Ecosystems sample.txt"));
  } catch {
    if (version === selectionVersion && !busy) announce("The sample notes could not be loaded. Try again.", true);
  } finally {
    loadingSample = false;
    updateControls();
  }
});

function renderQuestions() {
  quizOutput.replaceChildren();
  for (const [index, item] of questions.entries()) {
    const question = element("section", null, "question");
    const title = element("h4", `${index + 1}. ${item.prompt}`);
    title.id = `question-${index}`;
    question.setAttribute("aria-labelledby", title.id);
    question.append(title);
    if (item.options.length) {
      const options = element("div", null, "option-list");
      for (const option of item.options) {
        const label = element("label", null, "option");
        const choice = element("input");
        choice.type = "radio";
        choice.name = `answer-${index}`;
        choice.value = option;
        choice.required = true;
        label.append(choice, element("span", option));
        options.append(label);
      }
      question.append(options);
    } else {
      const answer = element("input", null, "short-answer");
      answer.name = `answer-${index}`;
      answer.placeholder = "Type the missing word";
      answer.setAttribute("aria-labelledby", title.id);
      answer.autocomplete = "off";
      answer.required = true;
      question.append(answer);
    }
    quizOutput.append(question);
  }
  grade.hidden = false;
  retry.hidden = true;
  score.textContent = "";
}

function renderSummary(result) {
  const [overview, ...takeaways] = result.summary;
  const headings = result.summary_headings ?? [];
  find("#summary-overview").textContent = overview;
  find("#summary-takeaways").hidden = takeaways.length === 0;
  find("#summary-output").replaceChildren(...takeaways.map((line, index) => {
    const item = element("li");
    const heading = headings[index + 1];
    if (heading && (index === 0 || heading !== headings[index])) {
      item.append(element("strong", heading, "summary-topic"));
    }
    item.append(document.createTextNode(line));
    return item;
  }));

  const glossary = result.glossary ?? [];
  find("#glossary").hidden = glossary.length === 0;
  find("#glossary-output").replaceChildren(...glossary.map(({ term, definition }) => {
    const entry = element("div", null, "glossary-entry");
    entry.append(element("dt", term), element("dd", definition));
    return entry;
  }));

  const recall = result.recall ?? [];
  find("#recall").hidden = recall.length === 0;
  find("#recall-output").replaceChildren(...recall.map(({ prompt, answer }) => {
    const card = element("details", null, "recall-card");
    card.append(element("summary", prompt), element("p", answer));
    return card;
  }));
}

function showResults(result, filename, requestedCount, saved = null) {
  renderSummary(result);
  studyFilename = filename;
  quizProgress = saved?.progress || { answers: [], graded: false };
  find("#result-file").textContent = filename;
  questions = result.questions;
  const description = questions.length < requestedCount
    ? `Generated ${questions.length} of ${requestedCount} requested questions from the available material.`
    : `Complete ${questions.length} sentences from your notes.`;
  find("#quiz-description").textContent = questions.length
    ? description
    : "Add more complete sentences to generate a practice quiz.";
  quizForm.hidden = questions.length === 0;
  renderQuestions();
  for (const [index, value] of quizProgress.answers.entries()) {
    for (const control of quizOutput.children[index]?.querySelectorAll("input") ?? []) {
      if (control.type === "radio") control.checked = control.value === value;
      else control.value = value;
    }
  }
  if (quizProgress.graded && questions.length) gradeAnswers(quizProgress.answers);
  results.hidden = false;
  studySave.show(() => ({ title: filename, data: { result, requestedCount, progress: quizProgress } }), saved?.id);
  find("#results-title").focus();
}

studyForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  if (!selectedFile) {
    announce("Add a file or try the sample notes first.", true);
    browse.focus();
    return;
  }
  const file = selectedFile;
  const requestedCount = Number(new FormData(studyForm).get("question-count"));
  const options = new URLSearchParams({ summary: find("#summary-length").value, questions: requestedCount });
  busy = true;
  updateControls();
  announce("Creating your study set…");
  try {
    const response = await fetch(`/api/study?${options}`, {
      method: "POST",
      headers: { "X-File-Name": encodeURIComponent(file.name), "Content-Type": "application/octet-stream" },
      body: file,
    });
    const result = await response.json();
    if (!response.ok) {
      announce(result.error || "The study set could not be generated.", true);
      return;
    }
    announce("");
    showResults(result, file.name, requestedCount);
  } catch {
    announce("The app could not reach the local server. Check that it is running and try again.", true);
  } finally {
    busy = false;
    updateControls();
  }
});

function normalize(answer) {
  return answer.trim().normalize("NFKC").toLowerCase().replaceAll("’", "'");
}

function currentAnswers() {
  const input = new FormData(quizForm);
  return questions.map((_, index) => input.get(`answer-${index}`) || "");
}

function persistQuiz() {
  if (!studySave.id) return;
  workspace.saveQuizProgress(studySave.id, quizProgress).catch(() => {
    find("#save-study-status").textContent = "Could not update your saved quiz progress.";
  });
}

function gradeAnswers(answers) {
  let correct = 0;
  for (const [index, item] of questions.entries()) {
    const question = quizOutput.children[index];
    const answer = answers[index] || "";
    const isCorrect = normalize(answer) === normalize(item.answer);
    if (isCorrect) correct += 1;
    const message = isCorrect ? `Correct. ${item.source}` : `Answer: ${item.answer}. ${item.source}`;
    question.append(element("p", message, isCorrect ? "feedback correct" : "feedback"));
    for (const control of question.querySelectorAll("input")) control.disabled = true;
  }
  score.textContent = `${correct} of ${questions.length} correct`;
  grade.hidden = true;
  retry.hidden = false;
  return correct;
}

quizForm.addEventListener("input", () => {
  if (grade.hidden) return;
  quizProgress = { answers: currentAnswers(), graded: false };
  persistQuiz();
});

quizForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (grade.hidden) return;
  const answers = currentAnswers();
  const correct = gradeAnswers(answers);
  quizProgress = { answers, graded: true };
  persistQuiz();
  workspace.recordScore(studyFilename, correct, questions.length).catch(() => {
    find("#save-study-status").textContent = "Could not record this quiz score in your dashboard.";
  });
  retry.focus();
});

retry.addEventListener("click", () => {
  renderQuestions();
  quizProgress = { answers: [], graded: false };
  persistQuiz();
  quizOutput.querySelector("input")?.focus();
});

if (location.pathname === "/studio") {
  workspace.restore("study").then((entry) => {
    if (!entry) return;
    const { result, requestedCount, progress } = entry.data;
    showResults(result, entry.title, requestedCount, { id: entry.id, progress });
  }).catch((error) => announce(error.message, true));
}
