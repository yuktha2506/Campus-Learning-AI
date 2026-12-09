if (window.location.pathname === "/trailer") {
  activateWorkspaceView("trailer", "trailer", "Trailer Studio");

  const input = find("#trailer-file");
  const browse = find("#trailer-browse");
  const dropzone = find("#trailer-dropzone");
  const remove = find("#trailer-remove");
  const sample = find("#sample-trailer");
  const generate = find("#generate-trailer");
  const player = find("#trailer-player");
  const download = find("#download-trailer");
  const notice = find("#trailer-status");
  const save = dashboardSave("trailer", find("#save-trailer"), find("#save-trailer-status"));
  let file = null;
  let previewUrl = null;
  let selectionVersion = 0;
  let sampleLoading = false;

  function trailerNotice(message = "", isError = false) {
    notice.textContent = message;
    notice.classList.toggle("error", isError);
  }

  function selectFile(selected) {
    selectionVersion += 1;
    if (selected && !/\.(pdf|docx|txt|md)$/i.test(selected.name)) {
      trailerNotice("Choose a PDF, DOCX, TXT, or Markdown file.", true);
      return;
    }
    if (selected && (selected.size === 0 || selected.size > 10 * 1024 * 1024)) {
      trailerNotice("Choose a nonempty file up to 10 MB.", true);
      return;
    }
    file = selected;
    find("#trailer-file-row").hidden = !file;
    find("#trailer-file-name").textContent = file ? file.name : "";
    trailerNotice(file ? `${file.name} is ready.` : "");
  }

  browse.addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    if (input.files.length && !generate.disabled) selectFile(input.files[0]);
    input.value = "";
  });
  remove.addEventListener("click", () => {
    selectFile(null);
    browse.focus();
  });
  dropzone.addEventListener("dragover", (event) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = generate.disabled ? "none" : "copy";
    dropzone.classList.toggle("dragging", !generate.disabled);
  });
  dropzone.addEventListener("dragleave", (event) => {
    if (!dropzone.contains(event.relatedTarget)) dropzone.classList.remove("dragging");
  });
  dropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    dropzone.classList.remove("dragging");
    if (generate.disabled) return;
    const files = event.dataTransfer.files;
    if (files.length === 1) selectFile(files[0]);
    if (files.length > 1) trailerNotice("Add one file at a time.", true);
  });

  sample.addEventListener("click", async () => {
    const version = selectionVersion;
    sampleLoading = true;
    sample.disabled = true;
    try {
      const response = await fetch("/sample-notes.txt");
      if (!response.ok) throw new Error();
      const notes = await response.blob();
      if (version === selectionVersion && !generate.disabled) selectFile(new File([notes], "Ecosystems sample.txt"));
    } catch {
      if (version === selectionVersion && !generate.disabled) trailerNotice("The sample notes could not be loaded. Try again.", true);
    } finally {
      sampleLoading = false;
      sample.disabled = generate.disabled;
    }
  });

  function setRendering(active) {
    generate.disabled = active;
    browse.disabled = active;
    remove.disabled = active;
    sample.disabled = active || sampleLoading;
    find("#generate-trailer span").textContent = active ? "Rendering…" : "Generate trailer";
  }

  function showTrailer(blob, filename, narrated, savedId = null) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(blob);
    player.src = previewUrl;
    player.hidden = false;
    download.href = previewUrl;
    download.hidden = false;
    find("#trailer-empty").hidden = true;
    find("#trailer-result-name").textContent = filename;
    find("#trailer-result-name").hidden = false;
    find("#trailer-audio").textContent = narrated ? "Captions, narration, and music" : "Captions and music";
    find("#trailer-audio").hidden = false;
    save.show(() => ({ title: filename, data: { blob, narrated } }), savedId);
    find("#trailer-preview-title").focus();
  }

  find("#trailer-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (generate.disabled) return;
    if (!file) {
      trailerNotice("Choose a source file or use the sample notes first.", true);
      browse.focus();
      return;
    }

    const source = file;
    setRendering(true);
    trailerNotice("Creating scenes and adding audio. This may take a moment…");
    try {
      const response = await fetch("/api/trailer", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream", "X-File-Name": encodeURIComponent(source.name) },
        body: source,
      });
      if (!response.ok) {
        const result = await response.json();
        trailerNotice(result.error || "The trailer could not be generated.", true);
        return;
      }
      if (response.headers.get("Content-Type") !== "video/mp4") {
        trailerNotice("Restart the app to enable MP4 trailer generation.", true);
        return;
      }
      const video = await response.blob();
      showTrailer(video, source.name, response.headers.get("X-Trailer-Narrated") === "yes");
      trailerNotice("");
    } catch {
      trailerNotice("The local server could not be reached. Check that it is running and try again.", true);
    } finally {
      setRendering(false);
    }
  });

  workspace.restore("trailer").then((entry) => {
    if (entry) showTrailer(entry.data.blob, entry.title, entry.data.narrated, entry.id);
  }).catch((error) => trailerNotice(error.message, true));
}
