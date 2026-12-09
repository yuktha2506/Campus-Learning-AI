# Campus Learning AI

Campus Learning AI is a local study workspace with four module slots. Study Studio, the first module, summarizes course material and creates a practice quiz from the same document.

## Run on Windows

From the project directory in PowerShell, with Python 3.13 installed:

```powershell
cd D:\Campus_learning_AI
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:8000` in your browser. Press `Ctrl+C` in PowerShell to stop the server. If port 8000 is busy, start the app with `app.py --port 8001` and open `http://127.0.0.1:8001`.

The home URL opens **Sign in** when you are signed out. Sign in, create a local account, or select **Continue to Study Studio as a guest**. Accounts are stored on this device in `.campus-data/accounts.sqlite3`.

## Study Dashboard

After signing in, open one of the four modules from **Quick actions**. Choose **Save to dashboard** on a generated result to reopen it from **Recent work**. Saved quizzes keep answer progress after you leave. The dashboard also shows your latest quiz scores and lets you save your next exam date. This information is stored in the browser for your signed-in account.

## Study Studio

1. Upload a PDF, DOCX, TXT, or Markdown file up to 10 MB, or select **Try sample notes**.
2. Choose a summary length and a target of 5, 10, or 15 questions.
3. Select **Generate study set**. Review the summary, then submit the quiz for a score and source excerpts.

The summary opens with an overview and follows with takeaways drawn from the source. Select **Detailed exam notes** for the broadest coverage. When the material supports it, the summary includes a glossary and quick recall prompts with revealable answers. The quiz turns key terms into fill-in-the-blank questions, with answer choices where enough suitable terms are available. PDFs need selectable text. The server processes uploads in memory and uses no external AI service or API key.

## Exam Paper Predictor

Open **Exam Paper Predictor** in the sidebar and paste a syllabus or upload a PDF, DOCX, TXT, or Markdown file. Mark each section with a heading such as `Unit 1: Algorithms` or `Chapter 2: Trees`. You can also load a sample syllabus.

The predictor builds a syllabus-based practice paper. Each chapter has four questions numbered in one sequence across the paper. Answer the first pair or the second pair in each chapter. Both pairs carry equal marks, and answering one pair from every chapter totals 100 marks. The app divides the marks as evenly as possible when the chapter count does not divide into 100. Select **Download PDF** to save the generated paper.

## Infographic Studio

Open **Infographic Studio** from the sidebar. Enter a topic or design prompt. Add any facts or steps you want shown directly to the prompt, one per line. Use the format `Label: explanation` to label a section. You can include directives such as `Title: The Water Cycle`, `Layout: process`, or `Palette: blue` in the prompt. Select **Generate infographic** and **Download PNG** to save the result.

The app renders supplied facts locally and preserves their order and wording. For a topic-only prompt, select **Draft content with AI**. Put your Gemini key after `GEMINI_API_KEY=` in the project's `.env` file. The app uses OpenAI if only `OPENAI_API_KEY` is set, and keys in `.env` take precedence over their shell environment equivalents. Review the draft facts before studying from them.

Create keys in [Google AI Studio](https://aistudio.google.com/api-keys) or follow the [OpenAI developer quickstart](https://developers.openai.com/api/docs/quickstart).

## Trailer Studio

Open **Trailer Studio** from the sidebar. Upload a PDF, DOCX, TXT, or Markdown file up to 10 MB, or select **Use sample notes**. Choose **Generate trailer** to preview and download a 720p MP4 of the document's key ideas. The app renders the video locally.

The trailer includes animated transitions, on-screen captions, and a background score. It adds narration when a Windows speech voice is available. ImageIO supplies the FFmpeg encoder through the normal requirements installation.

## Artwork

The module illustration in `public/study-art.png` was created with built-in ImageGen using this prompt.

> Website hero asset on truly transparent background, wide 3:2 composition. Clean premium playful 3D clay illustration for a lavender university study dashboard: a lilac hardcover book bottom left with an open off-white book above, a tilted upright violet quiz clipboard with two embossed simple checkmarks and abstract lines on the right, a small mint round check badge in front, two small four-point violet sparkles. Objects tightly grouped into one floating still life with gentle soft shading and crisp contours, 3/4 view. Palette violet #734dee, lavender #ad9af7, ivory, mint #7cdbbd. Keep everything inside safe margins. No letters, numbers, logos, text, background plane, or watermark.

The dashboard and sign-in image in `public/campus-study-desk.webp` was created with built-in ImageGen using this prompt.

> Wide landscape editorial photograph for the right-hand side of a university student dashboard hero. A real tidy campus study desk seen from a lightly elevated three-quarter angle. Center-right composition of an open cream study notebook, a stack of lavender and navy course books, a violet highlighter and compact over-ear headphones, with a small sliver of a laptop keyboard at the back. Soft window light from the upper right, rich deep plum and lavender setting with a warm cream contrast, subtle realistic film texture, clean professional photography, welcoming and energetic. Keep all prominent objects clustered centrally and within the middle 75 percent vertically so a wide banner crop still reads. Keep the far left edge intentionally dark plum, fading naturally into shadow. No people, no text, no readable lettering, no logos, no watermarks.
