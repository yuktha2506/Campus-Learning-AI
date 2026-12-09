if (window.location.pathname === "/infographic") {
  activateWorkspaceView("infographic", "infographic", "Infographic Studio");

  const prompt = find("#infographic-prompt");
  const draft = find("#infographic-draft");
  const button = find("#generate-infographic");
  const notice = find("#infographic-status");
  const save = dashboardSave("infographic", find("#save-infographic"), find("#save-infographic-status"));

  function infographicNotice(message, error = false) {
    notice.textContent = message;
    notice.classList.toggle("error", error);
  }

  find("#sample-infographic").addEventListener("click", () => {
    if (prompt.value.trim()) {
      infographicNotice("Clear your current prompt to load the example.", true);
      return;
    }
    prompt.value = [
      "Create a blue process infographic with four steps.",
      "Title: The Water Cycle",
      "- Evaporation: The Sun warms liquid water, turning it into water vapor.",
      "- Condensation: Water vapor cools and forms tiny droplets that collect in clouds.",
      "- Precipitation: Water falls from clouds as rain, snow, sleet, or hail.",
      "- Collection: Water gathers in rivers, lakes, and oceans, where the cycle repeats.",
    ].join("\n");
    infographicNotice("Example loaded. Select Generate infographic to see it.");
  });

  function showInfographic(result, savedId = null) {
    const source = `data:image/png;base64,${result.image}`;
    const image = find("#infographic-image");
    const download = find("#download-infographic");
    const title = find("#infographic-result-title");
    image.src = source;
    image.alt = `Infographic titled ${result.title}. A text version follows.`;
    download.href = source;
    download.hidden = false;
    title.textContent = result.title;
    title.hidden = false;
    find("#infographic-empty").hidden = true;
    find("#infographic-canvas").hidden = false;
    find("#infographic-transcript").hidden = false;
    find("#infographic-text").replaceChildren(...result.sections.map(({ label, detail }) => {
      const row = element("li");
      if (label) row.append(element("strong", label));
      if (detail) row.append(element("span", detail));
      return row;
    }));
    save.show(() => ({ title: result.title, data: result }), savedId);
    find("#infographic-preview-title").focus();
  }

  find("#infographic-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (button.disabled) return;
    if (!prompt.value.trim()) {
      infographicNotice("Enter a prompt to generate an infographic.", true);
      prompt.focus();
      return;
    }
    button.disabled = true;
    infographicNotice("Creating your infographic…");
    try {
      const response = await fetch("/api/infographic", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: prompt.value, draft: draft.checked }),
      });
      const result = await response.json();
      if (!response.ok) {
        infographicNotice(result.error || "The infographic could not be generated.", true);
        return;
      }
      showInfographic(result);
      infographicNotice(result.drafted ? "AI draft generated. Review the facts in the preview." : "");
    } catch {
      infographicNotice("The local server could not be reached. Check that it is running and try again.", true);
    } finally {
      button.disabled = false;
    }
  });

  workspace.restore("infographic").then((entry) => {
    if (entry) showInfographic(entry.data, entry.id);
  }).catch((error) => infographicNotice(error.message, true));
}
