"""Build a 100-mark practice paper from a chapter-based syllabus."""

import re
from dataclasses import dataclass

from study import BULLET, HEADING, MAX_TEXT, StudyError, WORD, clean_markup

TOTAL_MARKS = 100
CHAPTER = re.compile(
    r"^(?P<label>(?:chapter|unit|module)\s*[-–—]?\s*(?:\d+|[ivxlcdm]+))"
    r"(?=$|[\s:.)|\-–—])[\s:.)|\-–—]*(?P<title>.*)$", re.IGNORECASE,
)
HOURS = re.compile(r"(?:\(\s*\d+(?:\.\d+)?\s*(?:hrs?\.?|hours?)\s*\)|\s+\d+(?:\.\d+)?\s*(?:hrs?\.?|hours?)\s*$)", re.IGNORECASE)
METADATA = re.compile(r"^(?:page\s+\d+(?:\s+of\s+\d+)?$|(?:course code|credits|total hours)\s*[:=])", re.IGNORECASE)
REFERENCE_HEADINGS = {"reading list", "recommended reading", "reference books", "references", "textbooks", "bibliography"}
COMPARISON = re.compile(r"\s+(?:versus|vs\.?)\s+", re.IGNORECASE)
PROCEDURE = re.compile(
    r"\b(?:algorithm|procedure|workflow|process|conversion|traversal|rotations?|operations?|insertion|deletion|sorting|search)\b",
    re.IGNORECASE,
)
OUTCOME_VERB = re.compile(r"^(?:students will be able to\s+)?(?:define|describe|explain|understand|identify|outline)\s+", re.IGNORECASE)


@dataclass
class Chapter:
    title: str
    topics: list[str]


def chapter_outline(text):
    lines = []
    for raw in text.splitlines():
        raw = clean_markup(raw.strip())
        heading = HEADING.fullmatch(raw)
        title = heading[1] if heading else raw
        title = HOURS.sub("", title).strip()
        level = len(raw.split(maxsplit=1)[0]) if heading else 0
        if title and not METADATA.match(title):
            lines.append((title, level))

    numbered = any(CHAPTER.fullmatch(line) for line, _ in lines)
    markdown_levels = [level for line, level in lines if level and line.casefold() not in REFERENCE_HEADINGS]
    section_level = min(markdown_levels, default=0)
    if markdown_levels.count(section_level) == 1:
        section_level = min((level for level in markdown_levels if level > section_level), default=section_level)

    chapters = []
    known_chapters = {}
    chapter = None if numbered or section_level else Chapter("Syllabus", [])
    skip = False
    for line, level in lines:
        if line.casefold().rstrip(":") in REFERENCE_HEADINGS:
            skip = True
            continue
        header = CHAPTER.fullmatch(line) if numbered else None
        if header or (not numbered and level and level == section_level):
            if header:
                label = header["label"]
                title = header["title"]
                key = re.sub(r"[\s\-–—]", "", label).casefold()
                if key in known_chapters:
                    chapter = known_chapters[key]
                    if title:
                        chapter.topics.append(title)
                    skip = False
                    continue
                if "," in title or ";" in title:
                    chapter = Chapter(label, [title])
                else:
                    chapter = Chapter(f"{label} · {title}" if title else label, [title] if title else [])
                known_chapters[key] = chapter
            else:
                chapter = Chapter(line, [line])
            chapters.append(chapter)
            skip = False
        elif chapter and not skip:
            chapter.topics.append(BULLET.sub("", line, count=1))

    if chapter and not chapters:
        chapters.append(chapter)
    return chapters


def syllabus_topics(lines):
    candidates = []
    seen = set()
    for line in lines:
        for piece in re.split(r"\s*(?:[,;•]|(?<!\bvs)[.!?](?=\s))\s*", line, flags=re.IGNORECASE):
            topic = OUTCOME_VERB.sub("", piece.strip(" \t:.-–—"))
            if not WORD.search(topic) or topic.casefold() in seen:
                continue
            words = WORD.findall(topic)
            if len(topic) > 145 or len(words) > 19:
                # A syllabus entry written as a full learning outcome can be used as a quoted scope.
                trimmed = " ".join(topic.split()[:19])[:145]
                topic = trimmed.rstrip(",.;:") + "…"
            if topic.casefold() not in seen:
                candidates.append(topic)
                seen.add(topic.casefold())
    return candidates


def question_text(topic, position, marks, tailored=True):
    scope = f"“{topic}”"
    comparison = COMPARISON.split(topic, maxsplit=1)
    if tailored and len(comparison) == 2:
        left, right = comparison
        if marks <= 2:
            return f"State one difference between {left} and {right}."
        if marks <= 5:
            return f"Compare {left} and {right} using two relevant criteria."
        if position % 2:
            return f"Compare {left} and {right} in a scenario of your choice. Justify which is better suited to that scenario."
        return f"Compare {left} and {right}. Explain the key differences and illustrate each with an example."
    if tailored and marks >= 6 and PROCEDURE.search(topic):
        if position % 2:
            return f"Work through an example that demonstrates {scope}. Show the important steps and justify the result."
        return f"Explain the steps involved in {scope}. Describe when it is appropriate to use them and illustrate with an example."
    if marks <= 2:
        prompts = (
            f"State one key concept covered under {scope}.",
            f"Give one example related to {scope}.",
            f"State one important feature of {scope}.",
            f"Identify one use or implication of {scope}.",
        )
    elif marks <= 5:
        prompts = (
            f"Explain the main idea behind {scope} with a brief example.",
            f"Describe a situation in which {scope} is relevant and explain why.",
            f"Outline the main features of {scope} and explain one in more detail.",
            f"Use an example to show how {scope} works or why it matters.",
        )
    else:
        prompts = (
            f"Explain the main principles of {scope}. Illustrate how they relate to each other with a relevant example.",
            f"Use a concrete scenario to illustrate {scope}. Explain the steps or reasoning involved and justify the outcome.",
            f"Give a structured explanation of {scope}. Discuss its main features and why they matter in practice.",
            f"Analyze a realistic example of {scope}. Explain the result and discuss one limitation or condition that affects it.",
        )
    return prompts[position]


def build_exam_paper(text):
    if len(text) > MAX_TEXT:
        raise StudyError("This syllabus is too long. Upload only the chapter outline and topics.")
    chapters = chapter_outline(text)
    if not chapters or not any(chapter.topics for chapter in chapters):
        raise StudyError("Add a readable syllabus with chapter titles or topics.")
    if len(chapters) > TOTAL_MARKS // 2:
        raise StudyError("Use at most 50 chapters so each question can carry at least one mark.")

    marks_per_chapter, extra_marks = divmod(TOTAL_MARKS, len(chapters))
    paper_chapters = []
    for index, chapter in enumerate(chapters):
        topics = syllabus_topics(chapter.topics)
        if not topics:
            raise StudyError(f"Add at least one topic under {chapter.title}.")
        marks = marks_per_chapter + (index < extra_marks)
        first, remainder = divmod(marks, 2)
        split = [first, first + remainder] * 2
        questions = []
        for position, question_marks in enumerate(split):
            topic_index = position * (len(topics) - 1) // 3 if len(topics) >= 4 else position % len(topics)
            topic = topics[topic_index]
            prompt = question_text(topic, position, question_marks)
            if any(question["text"] == prompt for question in questions):
                prompt = question_text(topic, position, question_marks, tailored=False)
            questions.append({"number": index * len(split) + position + 1, "text": prompt, "marks": question_marks})
        paper_chapters.append({"title": chapter.title, "marks": marks, "questions": questions})

    return {"total_marks": TOTAL_MARKS, "chapters": paper_chapters}
