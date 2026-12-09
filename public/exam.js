if (window.location.pathname === "/exam-predictor") {
  activateWorkspaceView("exam", "exam", "Exam Paper Predictor");

  const syllabus = find("#syllabus-text");
  const upload = find("#syllabus-file");
  const clear = find("#clear-syllabus");
  const sampleButton = find("#sample-syllabus");
  const submit = find("#generate-exam");
  const notice = find("#exam-status");
  const paper = find("#exam-results");
  const download = find("#download-paper");
  const downloadStatus = find("#download-status");
  const save = dashboardSave("exam", find("#save-exam"), find("#save-exam-status"));
  let getCurrentPdf = null;

  function examNotice(message, error = false) {
    notice.textContent = message;
    notice.classList.toggle("error", error);
  }

  function updateSyllabusInputs() {
    clear.hidden = !upload.files.length;
    examNotice("");
  }

  upload.addEventListener("change", updateSyllabusInputs);
  clear.addEventListener("click", () => {
    upload.value = "";
    updateSyllabusInputs();
    upload.focus();
  });
  sampleButton.addEventListener("click", async () => {
    sampleButton.disabled = true;
    try {
      const response = await fetch("/sample-syllabus.txt");
      if (!response.ok) throw new Error();
      const example = await response.text();
      if (syllabus.value.trim() || upload.files.length) {
        examNotice("Clear the existing text or file to load the sample syllabus.", true);
        return;
      }
      syllabus.value = example;
      examNotice("Sample syllabus loaded. Select Generate paper to continue.");
    } catch {
      examNotice("The sample syllabus could not be loaded. Try again.", true);
    } finally {
      sampleButton.disabled = false;
    }
  });

  function renderPair(questions, title) {
    const pair = element("div", null, "paper-pair");
    const list = element("ol", null, "paper-questions");
    list.start = questions[0].number;
    for (const question of questions) {
      const row = element("li");
      const body = element("div", null, "paper-question");
      body.append(element("span", question.text), element("span", `${question.marks} ${question.marks === 1 ? "mark" : "marks"}`, "paper-question-marks"));
      row.append(body);
      list.append(row);
    }
    pair.append(element("h4", title), list);
    return pair;
  }

  async function requestPdf(request) {
    const response = await fetch("/api/exam?format=pdf", request);
    if (!response.ok) throw new Error((await response.json()).error);
    if (response.headers.get("Content-Type") !== "application/pdf") {
      throw new Error("Restart the local server to enable PDF downloads.");
    }
    return response.blob();
  }

  function renderPaper(result, title, request, saved = null) {
    find("#paper-marks").textContent = `${result.total_marks} marks`;
    find("#paper-chapters").replaceChildren(...result.chapters.map((chapter) => {
      const section = element("section", null, "paper-chapter");
      const heading = element("div", null, "paper-chapter-heading");
      heading.append(element("h3", chapter.title), element("span", `${chapter.marks} marks`));
      section.append(heading, renderPair(chapter.questions.slice(0, 2), "Option A"),
        element("div", "OR", "paper-or"), renderPair(chapter.questions.slice(2), "Option B"));
      return section;
    }));
    paper.hidden = false;
    let pdf = saved ? Promise.resolve(saved.pdf) : null;
    function getPdf() {
      pdf ??= requestPdf(request).catch((error) => {
        pdf = null;
        throw error;
      });
      return pdf;
    }
    getCurrentPdf = getPdf;
    save.show(async () => ({ title, data: { result, pdf: await getPdf() } }), saved?.id,
      "Could not save this paper. Check that the PDF download works and try again.");
    find("#paper-title").focus();
  }

  find("#exam-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const file = upload.files[0];
    const text = syllabus.value.trim();
    if (file && text) {
      examNotice("Use either the pasted text or the attached file. Clear one to continue.", true);
      return;
    }
    if (!file && !text) {
      examNotice("Paste your syllabus or choose a file first.", true);
      syllabus.focus();
      return;
    }
    if (file && file.size > 10 * 1024 * 1024) {
      examNotice("Choose a file up to 10 MB.", true);
      return;
    }

    submit.disabled = true;
    examNotice("Building your question paper…");
    try {
      const request = {
        method: "POST",
        headers: { "X-File-Name": encodeURIComponent(file ? file.name : "syllabus.md"), "Content-Type": "application/octet-stream" },
        body: file ? new Blob([await file.arrayBuffer()]) : text,
      };
      const response = await fetch("/api/exam", request);
      const result = await response.json();
      if (!response.ok) {
        examNotice(result.error || "The question paper could not be generated.", true);
        return;
      }
      examNotice("");
      downloadStatus.textContent = "";
      renderPaper(result, file?.name || text.split(/\r?\n/, 1)[0].slice(0, 100) || "Practice paper", request);
    } catch {
      examNotice("The local server could not be reached. Check that it is running and try again.", true);
    } finally {
      submit.disabled = false;
    }
  });

  download.addEventListener("click", async () => {
    if (!getCurrentPdf || download.disabled) return;
    download.disabled = true;
    downloadStatus.classList.remove("error");
    downloadStatus.textContent = "Preparing your PDF…";
    try {
      const url = URL.createObjectURL(await getCurrentPdf());
      const link = document.createElement("a");
      link.href = url;
      link.download = "end-semester-question-paper.pdf";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      downloadStatus.textContent = "";
    } catch (error) {
      downloadStatus.classList.add("error");
      downloadStatus.textContent = error instanceof TypeError
        ? "Could not reach the local server to download the PDF."
        : error.message || "Could not download the PDF. Try again.";
    } finally {
      download.disabled = false;
    }
  });

  workspace.restore("exam").then((entry) => {
    if (entry) renderPaper(entry.data.result, entry.title, null, { id: entry.id, pdf: entry.data.pdf });
  }).catch((error) => examNotice(error.message, true));
}
