"""Build source-grounded study trailers and encode them as MP4 videos."""

import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore

from PIL import Image, ImageDraw

from infographic import font, wrap
from study import HEADING, MAX_TEXT, TERM_DEFINITION, WORD, StudyError, summary_passages, summarize

WIDTH, HEIGHT = 1280, 720
FPS = 24
SAMPLE_RATE = 22050
NARRATION_LEAD = 0.38
RENDER_SLOT = BoundedSemaphore(1)
FILENAME = "study-trailer.mp4"
SUBJECT = re.compile(r"^(.{2,65}?)\s+(?:is|are|was|were|can|consists?|contains?|describes?|decreases?|increases?|gets?|changes?|connects?|requires?|captures?|provide[sd]?|occurs?|report(?:s|ed)?)\b", re.IGNORECASE)
PALETTES = [
    ((20, 17, 39), (53, 36, 97), "#c5aeff"),
    ((14, 27, 43), (23, 58, 81), "#9bddfd"),
    ((19, 34, 38), (30, 75, 65), "#9ef1c5"),
    ((32, 22, 46), (68, 43, 89), "#ebbdff"),
    ((38, 27, 32), (84, 52, 58), "#ffbdab"),
]

WINDOWS_NARRATION = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$folder = $env:CAMPUS_TRAILER_WORK
$lines = [string[]](Get-Content -LiteralPath (Join-Path $folder 'narration.json') -Raw -Encoding UTF8 | ConvertFrom-Json)
$voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
$format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
    22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono
)
try {
    $voice.Rate = 0
    for ($index = 0; $index -lt $lines.Count; $index++) {
        $voice.SetOutputToWaveFile((Join-Path $folder "voice-$index.wav"), $format)
        $voice.Speak([string]$lines[$index])
        $voice.SetOutputToNull()
    }
} finally {
    $voice.Dispose()
}
"""


class TrailerError(Exception):
    """The local renderer could not create the video."""


@dataclass(frozen=True)
class Scene:
    label: str
    title: str
    caption: str
    narration: str
    kind: str


def shorten(text, limit):
    if len(text) <= limit:
        return text
    prefix = text[:limit - 1]
    if " " in prefix and len(prefix.rsplit(" ", 1)[0]) >= limit // 2:
        prefix = prefix.rsplit(" ", 1)[0]
    return prefix.rstrip(" ,;:") + "…"


def document_title(filename, text):
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    heading = HEADING.fullmatch(first)
    if heading:
        return shorten(heading[1], 110)
    words = WORD.findall(first)
    if (1 <= len(words) <= 11 and not first.endswith((".", "?", "!"))
            and (first.isupper() or sum(word[0].isupper() for word in words) >= 2)):
        return shorten(first, 110)
    filename_title = re.sub(r"[_-]+", " ", Path(filename).stem).strip()
    return shorten(filename_title or "Study preview", 110)


def scene_title(passage, document, fallback):
    definition = TERM_DEFINITION.fullmatch(passage.text)
    subject = SUBJECT.match(passage.text)
    if definition:
        label = definition["term"]
    elif subject:
        label = subject[1]
    elif passage.heading and passage.heading.casefold() != document.casefold():
        label = passage.heading
    else:
        label = " ".join(passage.text.split()[:4]).rstrip(" ,;:.")
    label = re.sub(r"^(?:a|an|the)\s+", "", label.strip(), flags=re.IGNORECASE)
    return shorten(label[0].upper() + label[1:] if label else fallback, 64)


def build_storyboard(filename, text):
    if len(text) > MAX_TEXT:
        raise StudyError("This document is too long. Upload one chapter or a shorter selection.")
    title = document_title(filename, text)
    passages = [passage for passage in summary_passages(text) if passage.text.casefold() != title.casefold()]
    if not passages or len(WORD.findall(text)) < 10:
        raise StudyError("Add a document with readable notes and at least 10 words. Scanned PDFs need a text layer.")
    concise = [passage for passage in passages if 5 <= len(WORD.findall(passage.text)) <= 34 and len(passage.text) <= 260]
    selected, _ = summarize(concise or passages, 4, 0)
    count = len(selected)
    count_label = f"{count} key idea{'s' if count != 1 else ''} from the document"
    scenes = [Scene("STUDY TRAILER", title, count_label, f"Here's a short preview of {title}.", "cover")]
    for index, passage in enumerate(selected, 1):
        label = scene_title(passage, title, "Key idea")
        caption = shorten(passage.text, 270)
        scenes.append(Scene(f"KEY IDEA  {index:02d} / {count:02d}", label, caption, caption, "idea"))
    ending = "Read the full document, then explain the key ideas in your own words."
    scenes.append(Scene("NEXT STEP", "Keep studying", ending, ending, "end"))
    return scenes


def draw_lines(draw, text, face, position, width, leading, color):
    x, y = position
    for line in wrap(text, face, width):
        draw.text((x, y), line, font=face, fill=color, anchor="lt")
        y += leading
    return y


def draw_motif(draw, scene, accent, index):
    x, y = 1006, 355
    orbit = "#655b83"
    for offset in (0, 25, 50):
        radius = 106 + offset
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), outline=orbit, width=1)
    for point in ((1088, 142), (1161, 224), (887, 209), (940, 523), (1120, 500)):
        px, py = point
        draw.ellipse((px - 3, py - 3, px + 3, py + 3), fill=accent)

    if scene.kind == "cover":
        for offset, fill in ((32, "#463b68"), (16, "#6d5e95"), (0, accent)):
            draw.rounded_rectangle((891 + offset, 226 + offset, 1080 + offset, 464 + offset), radius=19, fill=fill)
        draw.polygon(((979, 305), (979, 378), (1035, 342)), fill="#21173a")
        return
    if scene.kind == "end":
        draw.rounded_rectangle((911, 255, 1101, 449), radius=28, outline=accent, width=4)
        draw.line((953, 355, 988, 389, 1059, 315), fill=accent, width=12, joint="curve")
        return

    angles = [index * .32 + phase * math.tau / 5 for phase in range(5)]
    points = [(round(x + 112 * math.cos(angle)), round(y + 112 * math.sin(angle))) for angle in angles]
    for px, py in points:
        draw.line((x, y, px, py), fill=orbit, width=2)
        draw.ellipse((px - 9, py - 9, px + 9, py + 9), fill=accent)
    draw.rounded_rectangle((x - 62, y - 56, x + 62, y + 56), radius=21, fill=accent)
    for line in range(3):
        py = y - 20 + 19 * line
        draw.rounded_rectangle((x - 33, py, x + (27 if line < 2 else 12), py + 6), radius=3, fill="#292139")


def paint_scene(path, scene, index, total):
    start, stop, accent = PALETTES[index % len(PALETTES)]
    image = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)
    for y in range(HEIGHT):
        ratio = y / (HEIGHT - 1)
        shade = tuple(round(a + (b - a) * ratio) for a, b in zip(start, stop))
        draw.line((0, y, WIDTH, y), fill=shade)
    draw_motif(draw, scene, accent, index)

    left = 74
    kicker = font(20, True)
    draw.rounded_rectangle((left, 68, left + 39, 75), radius=3, fill=accent)
    draw.text((left, 96), scene.label, font=kicker, fill=accent, anchor="lt")
    title_size = 82 if scene.kind != "idea" else 66
    title_face = font(title_size, True)
    while len(wrap(scene.title, title_face, 729)) > 3 and title_size > 47:
        title_size -= 5
        title_face = font(title_size, True)
    start_y = 167 if scene.kind != "idea" else 157
    body_y = draw_lines(draw, scene.title, title_face, (left, start_y), 729, title_size + 6, "#fff9ff")
    body_size = 36
    body_face = font(body_size)
    while body_y + 24 + len(wrap(scene.caption, body_face, 701)) * (body_size + 10) > 611 and body_size > 24:
        body_size -= 3
        body_face = font(body_size)
    draw_lines(draw, scene.caption, body_face, (left, body_y + 24), 701, body_size + 10, "#eee8f7")

    bar_right = WIDTH - left
    draw.rounded_rectangle((left, 647, bar_right, 652), radius=2, fill="#665b7d")
    progress = left + round((bar_right - left) * (index + 1) / total)
    draw.rounded_rectangle((left, 647, progress, 652), radius=2, fill=accent)
    draw.text((left, 670), "CAMPUS LEARNING AI", font=font(14, True), fill="#e4d9f5", anchor="lt")
    image.save(path)


def run_command(args, **options):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True, **options)


def windows_narration(folder, scenes):
    if os.name != "nt":
        return [array("h") for _ in scenes]
    powershell = shutil.which("powershell.exe")
    if not powershell:
        return [array("h") for _ in scenes]
    (folder / "narration.json").write_text(json.dumps([scene.narration for scene in scenes]), encoding="utf-8")
    command = base64.b64encode(WINDOWS_NARRATION.encode("utf-16-le")).decode("ascii")
    try:
        run_command([powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", command], timeout=75,
                    env={**os.environ, "CAMPUS_TRAILER_WORK": str(folder)})
        voices = []
        for index in range(len(scenes)):
            with wave.open(str(folder / f"voice-{index}.wav"), "rb") as audio:
                if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, SAMPLE_RATE):
                    raise wave.Error("Unexpected narration format")
                samples = array("h")
                samples.frombytes(audio.readframes(audio.getnframes()))
                if sys.byteorder != "little":
                    samples.byteswap()
                voices.append(samples)
        return voices
    except (OSError, EOFError, wave.Error, subprocess.SubprocessError):
        return [array("h") for _ in scenes]


def durations(scenes, voices):
    frames = []
    for scene, voice in zip(scenes, voices):
        minimum = 4.5 if scene.kind == "idea" else 3.3
        read_time = len(WORD.findall(scene.caption)) / 3.0 + 0.65
        narration_time = len(voice) / SAMPLE_RATE + NARRATION_LEAD + 0.48
        frames.append(math.ceil(max(minimum, read_time, narration_time) * FPS))
    return frames


def write_soundtrack(path, frames, voices):
    chords = [(130.81, 164.81, 196.00), (110.00, 130.81, 164.81), (87.31, 130.81, 174.61), (98.00, 146.83, 196.00)]
    spoken = any(voices)
    gain = 720 if spoken else 2150
    lead = round(NARRATION_LEAD * SAMPLE_RATE)
    previous_frame = 0
    with wave.open(str(path), "wb") as track:
        track.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        for index, (frame_count, voice) in enumerate(zip(frames, voices)):
            end_frame = previous_frame + frame_count
            sample_count = round(end_frame * SAMPLE_RATE / FPS) - round(previous_frame * SAMPLE_RATE / FPS)
            previous_frame = end_frame
            frequencies = [math.tau * value / SAMPLE_RATE for value in chords[index % len(chords)]]
            result = array("h")
            for sample in range(sample_count):
                fade = min(1, sample / (SAMPLE_RATE * .6), (sample_count - sample) / (SAMPLE_RATE * .6))
                pad = sum(math.sin(rate * sample) for rate in frequencies) / len(frequencies)
                pulse = .68 + .32 * math.cos(math.tau * sample / (SAMPLE_RATE * 1.8))
                voice_index = sample - lead
                narration = voice[voice_index] * .86 if 0 <= voice_index < len(voice) else 0
                result.append(round(max(-32768, min(32767, narration + gain * pad * fade * pulse))))
            if sys.byteorder != "little":
                result.byteswap()
            track.writeframesraw(result.tobytes())


def encode_video(folder, frames):
    from imageio_ffmpeg import get_ffmpeg_exe

    output = folder / FILENAME
    inputs = []
    filters = []
    for index, frame_count in enumerate(frames):
        inputs.extend(("-i", str(folder / f"scene-{index}.png")))
        length = frame_count / FPS
        zoom = f"1+0.042*on/{frame_count}" if index % 2 == 0 else f"1.042-0.042*on/{frame_count}"
        fade_in = "fade=t=in:st=0:d=0.23," if index else ""
        filters.append(
            f"[{index}:v]scale=1920:-2,zoompan=z='{zoom}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2'"
            f":d={frame_count}:s={WIDTH}x{HEIGHT}:fps={FPS},setsar=1,"
            f"{fade_in}fade=t=out:st={length - .26:.4f}:d=0.26[v{index}]"
        )
    clips = "".join(f"[v{i}]" for i in range(len(frames)))
    filters.append(f"{clips}concat=n={len(frames)}:v=1:a=0[video]")
    try:
        encoder = get_ffmpeg_exe()
        run_command([encoder, "-hide_banner", "-loglevel", "error", "-y", *inputs,
                     "-i", str(folder / "soundtrack.wav"), "-filter_complex_threads", "2",
                     "-filter_complex", ";".join(filters), "-map", "[video]", "-map", f"{len(frames)}:a:0",
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-threads", "3",
                     "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "112k", "-movflags", "+faststart", str(output)],
                    timeout=120)
        return output.read_bytes()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise TrailerError("The local video encoder could not finish. Try a shorter document and generate again.") from error


def render_trailer(filename, text):
    scenes = build_storyboard(filename, text)
    if not RENDER_SLOT.acquire(blocking=False):
        raise TrailerError("A trailer is already rendering. Try again when it finishes.")
    try:
        with tempfile.TemporaryDirectory(prefix="campus-trailer-") as work:
            folder = Path(work)
            for index, scene in enumerate(scenes):
                paint_scene(folder / f"scene-{index}.png", scene, index, len(scenes))
            voices = windows_narration(folder, scenes)
            frames = durations(scenes, voices)
            write_soundtrack(folder / "soundtrack.wav", frames, voices)
            return encode_video(folder, frames), any(voices)
    finally:
        RENDER_SLOT.release()
