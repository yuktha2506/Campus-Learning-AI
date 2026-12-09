"""Extract study material and build a source-grounded summary and quiz."""

import io
import math
import random
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

MAX_UPLOAD = 10 * 1024 * 1024
MAX_TEXT = 500_000
FORMATS = {".pdf", ".docx", ".txt", ".md"}
SUMMARY_LENGTHS = {"brief": 4, "standard": 9, "detailed": 15}
EXAM_LENGTHS = {"brief": (2, 2), "standard": (4, 3), "detailed": (6, 5)}
WORD = re.compile(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*", re.UNICODE)
HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
BULLET = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+")
SENTENCE_BREAK = re.compile(r"(?<=[.!?])[\"”’')\]]*\s+")
ABBREVIATION = re.compile(r"(?:\b(?i:e\.g|i\.e|vs|fig|dr|mr|ms|prof|ref|no|al)|\b(?:[A-Z]\.)*[A-Z])\.$")
NUMBER = re.compile(r"\b\d+(?:[.,]\d+)*%?")
REFERENCE_SECTIONS = {"bibliography", "references", "table of contents", "works cited"}
DEFINITION = re.compile(r"\b(?:is defined as|refers to|means|describes|consists of)\b")
EXPLANATION = re.compile(r"\b(?:because|therefore|lead(?:s|ing)? to|result(?:s|ing)? in|causes?|depends on|requires?)\b")
FOLLOW_UP = re.compile(r"^(?:this|these|those|it|they|such|which|however|for example|in addition)\b")
TERM_DEFINITION = re.compile(
    r"^(?P<term>[^:—–=.!?]{1,85}?)\s*(?::\s+|[—–=]\s*|\s+"
    r"(?:(?:is defined as|refers to|means|describes|(?:is|are) (?:an?|the))\s+|"
    r"(?=consists of\s|occurs when\s)))(?P<definition>.+)$", re.IGNORECASE,
)
RECALL_CUE = re.compile(r"(?:\s+(?P<cause>because|whereas)|,\s+while)\s+", re.IGNORECASE)
STOP = set("""about above across after again almost along already also although always among
and another any are around because been before being below between both but can could does
down during each either else enough even every first for from further had has have having
here how however into instead just last later less like made make many may might more most
much must near neither never next nor not now off often once one only onto other our out
over own per rather same second several shall she should since some soon still such than
that the their them then there these they thing this those through thus together too toward
under unless until upon use used uses using very via was well were what when where whether
which while who whom why will with within without would yet you your""".split())


class StudyError(ValueError):
    pass


@dataclass(frozen=True)
class Passage:
    text: str
    heading: str
    group: int


def extract_text(filename, data):
    extension = Path(filename).suffix.lower()
    if extension not in FORMATS:
        raise StudyError("Choose a PDF, DOCX, TXT, or Markdown file.")
    try:
        if extension == ".pdf":
            from pypdf import PdfReader
            from pypdf.errors import PyPdfError

            try:
                reader = PdfReader(io.BytesIO(data))
                if reader.is_encrypted and not reader.decrypt(""):
                    raise StudyError("Unlock the PDF before uploading it.")
                if len(reader.pages) > 300:
                    raise StudyError("Choose a PDF with 300 pages or fewer.")
                pages = []
                total = 0
                for page in reader.pages:
                    content = page.get_contents()
                    if content is not None and len(content.get_data()) > MAX_UPLOAD:
                        raise StudyError("A page in this PDF is too complex to process.")
                    page_text = page.extract_text() or ""
                    total += len(page_text)
                    if total > MAX_TEXT:
                        raise StudyError("This document is too long. Try uploading one section at a time.")
                    pages.append(page_text)
                return "\n\n".join(pages)
            except (PyPdfError, ValueError, KeyError, TypeError) as error:
                if isinstance(error, StudyError):
                    raise
                raise StudyError("This PDF could not be read. Try saving a fresh copy.") from error
        if extension == ".docx":
            with zipfile.ZipFile(io.BytesIO(data)) as document:
                body = document.getinfo("word/document.xml")
                if body.file_size > MAX_UPLOAD:
                    raise StudyError("This Word document is too large to process.")
                root = ElementTree.fromstring(document.read(body))
                ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                paragraphs = []
                for paragraph in root.findall(".//w:body//w:p", ns):
                    value = "".join(node.text or "" for node in paragraph.findall(".//w:t", ns))
                    style = paragraph.find("w:pPr/w:pStyle", ns)
                    if style is not None:
                        style_name = style.get(f"{{{ns['w']}}}val", "").lower()
                        if style_name.startswith("heading") or style_name == "title":
                            value = f"# {value}"
                    paragraphs.append(value)
                return "\n\n".join(paragraphs)
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16")
        return data.decode("utf-8-sig")
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise StudyError("This Word document could not be read. Try saving a fresh DOCX copy.") from error
    except UnicodeDecodeError as error:
        raise StudyError("Save the text file as UTF-8 and upload it again.") from error


def clean_markup(text):
    text = re.sub(r"\[([^]\n]+)\]\([^\n)]*\)", r"\1", text)
    return re.sub(r"\*{1,2}([^*\n]+)\*{1,2}", r"\1", text)


def sentences_from(text):
    text = re.sub(r"(?m)^\s{0,3}#{1,6} +.*$", "", text)
    text = re.sub(r"(?m)^\s*(?:[-*•]|\d+[.)]) +", "\n\n", text)
    text = clean_markup(text)
    blocks = re.split(r"\n\s*\n", text)
    sentences = []
    for block in blocks:
        block = re.sub(r"\s+", " ", block).strip()
        for sentence in re.split(r"(?<!\b[A-Z]\.)(?<=[.!?])\s+(?=[\"“‘(]*[A-Z0-9])", block):
            if len(WORD.findall(sentence)) >= 4:
                sentences.append(sentence)
    return list(dict.fromkeys(sentences))


def terms(sentence):
    return [word for word in WORD.findall(sentence.lower()) if len(word) > 2 and word not in STOP]


def summary_passages(text):
    passages = []
    seen = set()
    group = 0
    heading = ""
    lines = []

    def flush():
        if not lines or heading.casefold() in REFERENCE_SECTIONS:
            lines.clear()
            return
        block = re.sub(r"\s+", " ", clean_markup(" ".join(lines))).strip()
        lines.clear()
        start = 0
        for boundary in SENTENCE_BREAK.finditer(block):
            end = boundary.start()
            if ABBREVIATION.search(block[max(start, end - 24):end]):
                continue
            add(block[start:boundary.end()].strip())
            start = boundary.end()
        add(block[start:].strip())

    def add(sentence):
        key = sentence.casefold().rstrip(".!?")
        if key not in seen and len(WORD.findall(sentence)) >= 3:
            seen.add(key)
            passages.append(Passage(sentence, heading, group))

    previous_blank = True
    for line in text.splitlines():
        line = line.rstrip()
        match = HEADING.fullmatch(line)
        words = WORD.findall(line)
        title_case = (sum(word[0].isupper() for word in words) >= 2
                      and all(word[0].isupper() or len(word) <= 2 or word in STOP for word in words))
        plain_heading = (previous_blank and 1 <= len(words) <= 9 and not line.endswith((".", "!", "?"))
                         and (line.isupper() or title_case or line.casefold().rstrip(":") in REFERENCE_SECTIONS)
                         and not BULLET.match(line))
        if match or plain_heading:
            flush()
            heading = clean_markup(match[1] if match else line.strip().rstrip(":"))
            group += 1
        elif not line or BULLET.match(line):
            flush()
            if not heading:
                group += 1
            if line:
                lines.append(BULLET.sub("", line, count=1))
        else:
            lines.append(line.strip())
        previous_blank = not line
    flush()
    return passages


def glossary_entries(passages, relevance, overview, limit):
    """Find terms explicitly defined in the source, with the original definitions."""
    if limit <= 0:
        return {}
    entries = {}
    seen = set()
    for index in sorted(range(len(passages)), key=lambda number: -relevance[number]):
        if index == overview:
            continue
        match = TERM_DEFINITION.fullmatch(passages[index].text)
        if not match or not 6 <= len(match["definition"]) <= 400:
            continue
        term = re.sub(r"^(?:the|an?)\s+", "", match["term"].strip(), flags=re.IGNORECASE)
        key = term.casefold()
        if key in seen or not 1 <= len(WORD.findall(term)) <= 7 or FOLLOW_UP.match(key):
            continue
        entries[index] = {"term": term[0].upper() + term[1:], "definition": match["definition"]}
        seen.add(key)
        if len(entries) == limit:
            break
    return entries


def recall_prompts(passages, glossary, limit):
    prompts = []
    for passage in passages:
        cue = RECALL_CUE.search(passage.text)
        if not cue:
            continue
        statement = passage.text[:cue.start()].rstrip(", ")
        if (not 2 <= len(WORD.findall(statement)) <= 24 or len(passage.text) > 360
                or FOLLOW_UP.match(statement.lower())):
            continue
        question = ("What explains this?" if (cue["cause"] or "").lower() == "because"
                    else "What does the source contrast with this?")
        prompts.append({"prompt": f"{question} “{statement}”", "answer": passage.text})
        if len(prompts) == min(2, limit):
            break

    for entry in glossary[:limit - len(prompts)]:
        prompts.append({"prompt": f"Define “{entry['term']}” in your own words.", "answer": entry["definition"]})
    return prompts


def summarize(passages, length, glossary_limit):
    """Select a standalone overview and distinct points covering the document."""
    topics = [set(terms(passage.text)) for passage in passages]
    figures = [set(NUMBER.findall(passage.text)) for passage in passages]
    counts = Counter(word for topic in topics for word in topic)
    weights = {word: math.log1p(count) / (1 + 2 * count / len(passages))
               for word, count in counts.items()}
    relevance = []
    independence = []
    for passage, topic in zip(passages, topics):
        line = passage.text.lower()
        word_count = len(WORD.findall(line))
        quality = 0.18 * bool(DEFINITION.search(line)) + 0.12 * bool(EXPLANATION.search(line))
        quality -= 0.35 * bool(FOLLOW_UP.match(line))
        quality -= 0.28 * (word_count < 7) + max(0, word_count - 42) / 65
        independence.append(quality)
        focus = sum(weights[word] for word in topic) / max(1, len(topic)) ** 0.8
        relevance.append(focus + quality)

    overview = max(range(len(passages)), key=lambda index: (
        relevance[index] + independence[index] + 0.42 / (1 + index / 3), -index,
    ))
    glossary = glossary_entries(passages, relevance, overview, glossary_limit)
    selected = [overview]
    remaining = set(range(len(passages))) - {overview} - glossary.keys()
    redundancy = [0.0] * len(passages)
    covered = Counter()

    while remaining and len(selected) < length:
        previous = selected[-1]
        covered[passages[previous].group] += 1
        for index in remaining:
            count = len(topics[index] & topics[previous])
            size = min(len(topics[index]), len(topics[previous]))
            if size >= 3:
                similarity = count / size
                if figures[index] and figures[previous] and figures[index] != figures[previous]:
                    similarity = min(similarity, 0.6)
                redundancy[index] = max(redundancy[index], similarity)
        remaining = {index for index in remaining if redundancy[index] < 0.82}
        if not remaining:
            break
        best = max(remaining, key=lambda index: (
            relevance[index] - 0.8 * redundancy[index] - 0.22 * min(covered[passages[index].group], 2),
            -index,
        ))
        selected.append(best)
        remaining.remove(best)

    summary = [passages[index] for index in [overview, *sorted(selected[1:])]]
    return summary, [glossary[index] for index in sorted(glossary)]


def build_study_set(text, summary_length, question_count):
    if len(text) > MAX_TEXT:
        raise StudyError("This document is too long. Try uploading one section at a time.")
    sentences = sentences_from(text)
    passages = summary_passages(text)
    if not passages or len(WORD.findall(text)) < 15:
        raise StudyError("Add at least 15 words of readable study notes. Image-only PDFs need a text layer.")

    sentence_terms = [terms(sentence) for sentence in sentences]
    frequencies = Counter(word for words in sentence_terms for word in words)
    ranked = sorted(range(len(sentences)), key=lambda index: (
        sum(math.log1p(frequencies[word]) for word in set(sentence_terms[index]))
        / max(1, len(sentence_terms[index])) ** 0.65
        + 0.25 / (index + 1) - max(0, len(sentences[index]) - 350) / 350,
    ), reverse=True)

    glossary_limit, recall_limit = EXAM_LENGTHS[summary_length]
    summary, glossary = summarize(passages, SUMMARY_LENGTHS[summary_length], glossary_limit)

    questions = []
    used = set()
    rng = random.Random(text)
    vocabulary = frequencies.most_common(500)
    for index in ranked:
        sentence = sentences[index]
        if len(sentence) > 450:
            continue
        words = list(WORD.finditer(sentence))
        eligible = [match for match in words if len(match[0]) >= 4
                    and match[0].lower() in frequencies and match[0].lower() not in used]
        candidates = sorted(eligible, key=lambda match: (
            frequencies[match[0].lower()], len(match[0]), match.start() > 0,
        ), reverse=True)
        if not candidates:
            continue
        target = candidates[0][0]
        key = target.lower()
        excluded = set(sentence_terms[index])
        choices = [word for word, _ in vocabulary if word not in excluded and len(word) > 3
                   and not (key.startswith(word) or word.startswith(key))]
        choices.sort(key=lambda word: (word.endswith("s") != key.endswith("s"), abs(len(word) - len(key))))
        options = choices[:3]
        if target[0].isupper():
            options = [option.capitalize() for option in options]
        options.append(target)
        rng.shuffle(options)
        prompt = re.sub(rf"(?<!\w){re.escape(target)}(?!\w)", "____", sentence, flags=re.IGNORECASE)
        questions.append({"prompt": prompt, "options": options if len(options) >= 3 else [],
                          "answer": target, "source": sentence})
        used.add(key)
        if len(questions) == question_count:
            break

    return {
        "summary": [passage.text for passage in summary],
        "summary_headings": [passage.heading for passage in summary],
        "glossary": glossary,
        "recall": recall_prompts(summary, glossary, recall_limit),
        "questions": questions,
    }
