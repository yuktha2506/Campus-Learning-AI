import base64
import io
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont

from study import StudyError

MAX_PROMPT = 4000
MAX_NOTES = 7200
MAX_SECTIONS = 12
PALETTES = {
    "purple": "#633bc1", "lavender": "#633bc1", "violet": "#633bc1", "blue": "#195cb6",
    "teal": "#00776e", "green": "#327146", "orange": "#a34d20", "amber": "#a34d20",
    "red": "#ac3450", "pink": "#a93676", "yellow": "#986500", "black": "#262834",
}
LAYOUTS = {"overview", "process", "comparison", "timeline"}
FIELD = re.compile(r"^(title|layout|palette|colors?|theme)\s*:\s*(.*)$", re.IGNORECASE)
INLINE = re.compile(r"(?:^|(?<=\s))(?:include|content|facts|key points|steps|sections|events)\s*:\s*", re.IGNORECASE)
BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
COUNTS = {word: index for index, word in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
COUNT = re.compile(r"\b(\d{1,2}|" + "|".join(COUNTS) + r")\s+(?:steps?|facts?|sections?|stages?|events?|points?|cards?)\b", re.IGNORECASE)
COLOR_REQUEST = re.compile(r"\b(?:in|use|using|with)\s+(?:a\s+)?(#[\da-f]{6}|" + "|".join(PALETTES) + r")\b", re.IGNORECASE)
COLOR_PREFIX = re.compile(r"\b(#[\da-f]{6}|" + "|".join(PALETTES) + r")\s+(?:process\s+|comparison\s+|timeline\s+)?(?:infographic|flowchart|poster|diagram)\b", re.IGNORECASE)
EXCLUDED_COLOR = re.compile(r"\b(?:no|without|avoid|do not use|don't use)\s+(#[\da-f]{6}|" + "|".join(PALETTES) + r")\b", re.IGNORECASE)
EXCLUDED_LAYOUT = re.compile(r"\b(?:no|without|avoid|not a)\s+(?:a\s+)?(?:overview|timeline|comparison|flowchart|process)\b", re.IGNORECASE)
DESIGN_LINE = re.compile(r"^(?:create|make|design|generate|show|illustrate|use|using|keep|avoid|omit|exclude|do not|don't|no|without|format|limit|for)\b", re.IGNORECASE)
TOPIC = re.compile(
    r"^.*?\b(?:infographic|flowchart|timeline|poster|diagram|comparison|overview)\s+(?:on|about|of|showing|explaining)\s+(.+)$",
    re.IGNORECASE,
)
AUDIENCE = re.compile(r"\s+(?:for|aimed at)\s+(?:grade|class|year|(?:middle|high|primary|secondary) school|students?|beginners?)\b.*$", re.IGNORECASE)


class DraftError(Exception):
    """An optional remote draft could not be completed."""


def layout_from(text):
    for layout, cues in (
        ("timeline", r"timeline|chronolog\w*|milestones?"),
        ("comparison", r"compar\w*|versus|side.by.side"),
        ("process", r"flowchart|process|workflow|steps?|stages?|cycles?"),
        ("overview", r"overview|summary|fact cards?"),
    ):
        if re.search(rf"\b(?:{cues})\b", text, flags=re.IGNORECASE):
            return layout
    return None


def accent_from(text):
    text = text.lower()
    match = re.search(r"#[\da-f]{6}\b", text)
    if match:
        return match[0]
    return next((color for label, color in PALETTES.items() if re.search(rf"\b{label}\b", text)), None)


def parse_prompt(prompt, notes):
    fields = {}
    lines = []
    inline_notes = []
    for line in prompt.splitlines():
        line = line.strip()
        match = FIELD.fullmatch(line)
        inline = INLINE.search(line)
        if match:
            fields[match[1].lower()] = match[2].strip()
        elif inline:
            if line[:inline.start()].strip():
                lines.append(line[:inline.start()].strip())
            inline_notes.extend(item.strip() for item in line[inline.end():].split(";"))
        elif line:
            lines.append(line)

    explicit_title = fields.get("title", "")
    title = explicit_title
    intro = lines[0] if lines else ""
    if not title and intro and not BULLET.match(intro):
        match = TOPIC.fullmatch(intro)
        title = intro.strip("# ")
        if match:
            title = AUDIENCE.split(match[1], maxsplit=1)[0]
            title = COLOR_REQUEST.split(title, maxsplit=1)[0]
            count_cue = COUNT.search(title)
            if count_cue:
                title = re.sub(r"\b(?:with|in|using)\s*$", "", title[:count_cue.start()], flags=re.IGNORECASE)
            title = title.strip(" .,;")
        lines = lines[1:]
    elif title and DESIGN_LINE.match(intro):
        lines = lines[1:]
    directions = [line for line in lines if DESIGN_LINE.match(line)]
    sections = notes.splitlines() if notes.strip() else [line for line in lines if line not in directions] + inline_notes
    items = []
    for line in sections:
        line = BULLET.sub("", line).strip()
        if not line:
            continue
        parts = re.split(r":\s+", line, maxsplit=1)
        if len(parts) == 2 and 0 < len(parts[0].strip()) <= 80:
            heading, detail = parts
            items.append({"label": heading.strip(), "detail": detail.strip()})
        else:
            items.append({"label": "", "detail": line})

    # Explicit design fields take precedence over wording in the prompt.
    design_intro = intro if not explicit_title or DESIGN_LINE.match(intro) else ""
    cues = " ".join([design_intro, *directions])
    style = fields.get("layout") or fields.get("theme") or EXCLUDED_LAYOUT.sub("", cues)
    color = fields.get("palette") or fields.get("color") or fields.get("colors") or fields.get("theme")
    permitted_cues = EXCLUDED_COLOR.sub("", cues)
    color_cue = COLOR_REQUEST.search(permitted_cues) or COLOR_PREFIX.search(permitted_cues)
    accent = accent_from(color) if color else (accent_from(color_cue[1]) if color_cue else None)
    forbidden = {accent_from(match[1]) for match in EXCLUDED_COLOR.finditer(cues)}
    if not color and (accent or PALETTES["purple"]) in forbidden:
        accent = next((value for value in PALETTES.values() if value not in forbidden), "#475569")
    count = COUNT.search(" ".join([cues, *fields.values()]))
    expected = (int(count[1]) if count[1].isdigit() else COUNTS[count[1].lower()]) if count else None
    numbered = not re.search(r"\b(?:(?:no|without)\s+(?:step\s+)?(?:numbers?|numbering)|(?:do not|don't)\s+number)\b", cues, re.IGNORECASE)
    linked = not re.search(r"\b(?:no|without)\s+(?:arrows?|connectors?|lines?)\b", cues, re.IGNORECASE)
    return title, items, layout_from(style), accent, expected, numbered, linked, explicit_title


def infographic_setting(name):
    try:
        config = Path(__file__).with_name(".env").read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        config = ""
    except (OSError, UnicodeError) as error:
        raise DraftError("Save the project's .env file as UTF-8 and try again.") from error

    for line in config.splitlines():
        setting, separator, value = line.partition("=")
        if separator and setting.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
                value = value[1:-1].strip()
            if value:
                return value
    return os.environ.get(name, "").strip()


def openai_error_message(error):
    try:
        payload = json.loads(error.read(8192))
        details = payload.get("error") if isinstance(payload, dict) else None
    except (ValueError, OSError):
        details = None
    identifiers = (details.get("code"), details.get("type")) if isinstance(details, dict) else ()
    if any(code in identifiers for code in ("credit_balance_exhausted", "insufficient_quota", "billing_hard_limit_reached")):
        return "OpenAI API credits or quota are exhausted. Check API Billing, or enter your facts to generate the image locally."
    if error.code == 401:
        return "OpenAI rejected the API key. Replace OPENAI_API_KEY in the project's .env file."
    if "model_not_found" in identifiers or error.code in {403, 404}:
        return "This API key or project cannot access the configured model. Check your OpenAI project's permissions and model access."
    if error.code == 429:
        return "OpenAI is rate-limiting requests. Wait a moment and try again."
    if error.code >= 500:
        return "OpenAI could not process the draft right now. Try again later or enter your own facts."
    return "OpenAI rejected the draft request. Try a shorter prompt or enter your own facts."


def draft_schema():
    item_schema = {"type": "object", "properties": {"label": {"type": "string"}, "detail": {"type": "string"}},
                   "required": ["label", "detail"], "additionalProperties": False}
    return {
        "type": "object", "additionalProperties": False, "required": ["title", "layout", "sections"],
        "properties": {
            "title": {"type": "string"},
            "layout": {"type": "string", "enum": sorted(LAYOUTS)},
            "sections": {"type": "array", "items": item_schema},
        },
    }


def draft_instructions(requested_title, expected):
    return (
        "Write content for a student infographic. Follow the user's topic, grade level, language, requested order, "
        "exact wording when requested, and exclusions. Stay on topic. Do not invent facts or figures. "
        "Explain each point in plain language. Use short labels and no more than two sentences per section. "
        "Use 2 to 6 sections unless the user requests a different count from 1 to 12. "
        f"Title constraint: {json.dumps(requested_title)}. Section count constraint: {json.dumps(expected)}."
    )


def draft_with_openai(prompt, requested_title, expected, api_key):
    payload = {
        "model": os.environ.get("OPENAI_INFOGRAPHIC_MODEL", "gpt-5.4-mini"),
        "store": False,
        "instructions": draft_instructions(requested_title, expected),
        "input": prompt,
        "max_output_tokens": 3000,
        "text": {"format": {"type": "json_schema", "name": "student_infographic", "schema": draft_schema(), "strict": True}},
    }
    request = Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                      headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=55) as response:
            result = json.load(response)
        blocks = [part for item in result.get("output", []) for part in item.get("content", [])]
        for block in blocks:
            if block.get("type") == "output_text" and result.get("status") == "completed":
                return json.loads(block["text"])
    except HTTPError as error:
        raise DraftError(openai_error_message(error)) from error
    except (URLError, ValueError, TimeoutError) as error:
        raise DraftError("The AI draft service could not be reached or returned an invalid result. Try again or enter your own notes.") from error
    raise DraftError("No complete AI draft was returned. Try a shorter prompt or enter your own notes.")


def draft_with_gemini(prompt, requested_title, expected, api_key):
    payload = {
        "model": os.environ.get("GEMINI_INFOGRAPHIC_MODEL", "gemini-3.6-flash"),
        "store": False,
        "system_instruction": draft_instructions(requested_title, expected),
        "input": prompt,
        "generation_config": {"max_output_tokens": 3000},
        "response_format": {"type": "text", "mime_type": "application/json", "schema": draft_schema()},
    }
    request = Request("https://generativelanguage.googleapis.com/v1beta/interactions", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "Api-Revision": "2026-05-20"})
    request.add_unredirected_header("x-goog-api-key", api_key)
    try:
        with urlopen(request, timeout=55) as response:
            result = json.load(response)
        if result.get("status") == "completed":
            text = "".join(part.get("text", "") for step in result.get("steps", [])
                           if step.get("type") == "model_output" for part in step.get("content", [])
                           if part.get("type") == "text")
            if text:
                return json.loads(text)
    except HTTPError as error:
        messages = {
            400: "Gemini rejected the request. Check that GEMINI_API_KEY is a key from Google AI Studio and try again.",
            401: "Gemini rejected the API key. Check GEMINI_API_KEY in the project's .env file.",
            403: "This Gemini key or project lacks permission. Check the key and project in Google AI Studio.",
            404: "The configured Gemini model is unavailable to this project. Check model access in Google AI Studio.",
            429: "Gemini reached a rate or usage limit. Check your project's usage in Google AI Studio or enter your own facts.",
        }
        raise DraftError(messages.get(error.code, "Gemini could not generate the draft. Try again later or enter your own facts.")) from error
    except (URLError, ValueError, TimeoutError) as error:
        raise DraftError("Gemini could not be reached or returned an invalid result. Try again or enter your own facts.") from error
    raise DraftError("Gemini returned no complete draft. Try a shorter prompt or enter your own facts.")


def draft_infographic(prompt, requested_title, expected):
    gemini_key = infographic_setting("GEMINI_API_KEY")
    if gemini_key:
        return draft_with_gemini(prompt, requested_title, expected, gemini_key)
    openai_key = infographic_setting("OPENAI_API_KEY")
    if openai_key:
        return draft_with_openai(prompt, requested_title, expected, openai_key)
    raise DraftError("Add GEMINI_API_KEY or OPENAI_API_KEY to the project's .env file, or provide your own facts.")


def font(size, bold=False):
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = (windows / ("segoeuib.ttf" if bold else "segoeui.ttf"),
                  Path("/usr/share/fonts/truetype/dejavu") / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"))
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size=size)


def wrap(text, face, max_width):
    lines = []
    for paragraph in text.splitlines():
        current = ""
        for word in paragraph.split():
            candidate = f"{current} {word}".strip()
            if face.getlength(candidate) <= max_width:
                current = candidate
                continue
            if current:
                lines.append(current)
            while face.getlength(word) > max_width:
                end = 1
                while end < len(word) and face.getlength(word[:end + 1]) <= max_width:
                    end += 1
                lines.append(word[:end])
                word = word[end:]
            current = word
        lines.append(current)
    return lines if text else []


def draw_infographic(title, sections, layout, accent, numbered, linked):
    width, margin, gap = 1200, 70, 30
    heading_face, label_face, detail_face = font(70, True), font(36, True), font(31)
    label_gap, detail_gap = 45, 42
    chained = layout in {"process", "timeline"}
    columns = 1 if chained or len(sections) == 1 else 2
    rail_space = 78 if chained and (numbered or linked) else 0
    card_width = (width - 2 * margin - gap * (columns - 1) - rail_space) // columns
    title_lines = wrap(title, heading_face, width - 2 * margin - 66)
    header_height = 112 + 85 * len(title_lines)
    cards = []
    for item in sections:
        labels = wrap(item["label"], label_face, card_width - 68)
        details = wrap(item["detail"], detail_face, card_width - 68)
        height = 70 + len(labels) * label_gap + len(details) * detail_gap + (9 if labels and details else 0)
        cards.append((max(124, height), labels, details))
    rows = [cards[index:index + columns] for index in range(0, len(cards), columns)]
    height = header_height + margin + sum(max(card[0] for card in row) + gap for row in rows) + margin - gap

    image = Image.new("RGB", (width, height), "#f4f3fa")
    draw = ImageDraw.Draw(image)
    color = tuple(int(accent[index:index + 2], 16) for index in (1, 3, 5))
    dark = tuple(round(channel * .42) for channel in color)
    header_color = tuple(round(channel * .58) for channel in color)
    for y in range(header_height):
        mix = y / header_height
        draw.line((0, y, width, y), fill=tuple(round(a * (1 - mix) + b * mix) for a, b in zip(dark, header_color)))
    draw.rounded_rectangle((margin, 48, margin + 70, 55), radius=4, fill="#ffffff")
    for index, line in enumerate(title_lines):
        draw.text((margin, 78 + index * 85), line, font=heading_face, fill="white", anchor="lt")

    y = header_height + margin
    centers = []
    for row in rows:
        row_height = max(card[0] for card in row)
        if rail_space:
            centers.append(y + 56)
        for col, (_, labels, details) in enumerate(row):
            x = margin + rail_space + col * (card_width + gap)
            draw.rounded_rectangle((x, y, x + card_width, y + row_height), radius=25, fill="white", outline="#dddcea", width=2)
            draw.rounded_rectangle((x + 16, y + 25, x + 22, y + row_height - 25), radius=3, fill=color)
            offset = y + 33
            for line in labels:
                draw.text((x + 34, offset), line, font=label_face, fill=dark, anchor="lt")
                offset += label_gap
            if labels and details:
                offset += 9
            for line in details:
                draw.text((x + 34, offset), line, font=detail_face, fill="#25263a", anchor="lt")
                offset += detail_gap
        y += row_height + gap

    if rail_space:
        rail_x = margin + 27
        if linked:
            draw.line((rail_x, centers[0], rail_x, centers[-1]), fill=color, width=5)
        number_face = font(25, True)
        for index, center in enumerate(centers, 1):
            draw.ellipse((rail_x - 25, center - 25, rail_x + 25, center + 25), fill=dark)
            if numbered and layout == "process":
                draw.text((rail_x, center), str(index), font=number_face, fill="white", anchor="mm")
            else:
                draw.ellipse((rail_x - 5, center - 5, rail_x + 5, center + 5), fill="white")

    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def build_infographic(prompt, notes, allow_draft=False):
    if not prompt.strip() or len(prompt) > MAX_PROMPT or len(notes) > MAX_NOTES:
        raise StudyError("Enter a prompt up to 4,000 characters and notes up to 7,200 characters.")
    title, sections, layout, accent, expected, numbered, linked, explicit_title = parse_prompt(prompt, notes)
    if expected is not None and not 1 <= expected <= MAX_SECTIONS:
        raise StudyError("Choose between 1 and 12 sections for the infographic.")

    drafted = False
    if not sections and allow_draft:
        result = draft_infographic(prompt, explicit_title, expected)
        title = explicit_title or result["title"]
        sections = result["sections"]
        layout = layout or result["layout"]
        drafted = True
    if not sections:
        raise StudyError("Add the facts or steps to your prompt, or enable AI drafting for a topic-only prompt.")
    if expected is not None and len(sections) != expected:
        message = f"The prompt asks for {expected} sections, but {len(sections)} were found. Match the number of facts or steps to your prompt."
        raise (DraftError(message) if drafted else StudyError(message))
    if (not title or len(title) > 150 or not 1 <= len(sections) <= MAX_SECTIONS
            or any(len(item["label"]) > 80 or len(item["detail"]) > 550 or not any(item.values()) for item in sections)):
        raise StudyError("Use a short title and at most 12 sections. Keep each explanation under 550 characters.")
    layout = layout if layout in LAYOUTS else "overview"
    palette = accent or PALETTES["purple"]
    return {"title": title, "sections": sections, "image": draw_infographic(title, sections, layout, palette, numbered, linked),
            "layout": layout, "drafted": drafted}
