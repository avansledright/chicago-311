"""Render a recorded Claude Code session (demo/record_tui.py) into a narrated MP4.

    uv run --with pyte --with pillow --with numpy --with soundfile python demo/render_tui.py \
        session.jsonl voiceover_dir demo/narration.json out.mp4 key-form.png

key-form.png is a screenshot of the City's empty key request form (see demo/README.md).

- Replays the real terminal output through a VT emulator (pyte), so the frame
  shows exactly what Claude Code drew: input box, status line, colors.
- Redacts the working-directory path and the plugin author's full name on
  every frame, then refuses to finish if anything private survives.
- Plays at 4x while Claude is working, 3x while a prompt is typed, 1x otherwise, and holds each scene
  until its narration has finished. Narration is burned in as subtitles.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import numpy as np
import pyte
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

FPS = 24
W, H = 1920, 1080
FONT_DIR = "/usr/share/fonts/truetype/dejavu/"
SIZE = 25
F_REG = ImageFont.truetype(FONT_DIR + "DejaVuSansMono.ttf", SIZE)
F_BOLD = ImageFont.truetype(FONT_DIR + "DejaVuSansMono-Bold.ttf", SIZE)
F_IT = ImageFont.truetype(FONT_DIR + "DejaVuSansMono-Oblique.ttf", SIZE)
F_BOLDIT = ImageFont.truetype(FONT_DIR + "DejaVuSansMono-BoldOblique.ttf", SIZE)
F_SUB = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
F_TITLE = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 70)
F_TSUB = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 36)
F_BAR = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
CW = int(round(F_REG.getlength("M")))
LH = 28

BG_OUTER = (14, 14, 18)
TERM_BG = (30, 30, 30)
TERM_FG = (215, 215, 215)
BAR_BG = (48, 48, 52)
SUB_FG = (245, 245, 245)
ACCENT = (217, 119, 87)

PALETTE = {
    "black": (0, 0, 0), "red": (205, 70, 70), "green": (90, 190, 110), "brown": (205, 170, 70),
    "yellow": (205, 170, 70), "blue": (90, 140, 230), "magenta": (190, 110, 200),
    "cyan": (80, 180, 200), "white": (215, 215, 215),
    "brightblack": (120, 120, 120), "brightred": (240, 100, 100), "brightgreen": (120, 220, 140),
    "brightbrown": (235, 200, 100), "brightyellow": (235, 200, 100), "brightblue": (120, 170, 250),
    "brightmagenta": (220, 140, 230), "brightcyan": (110, 210, 230), "brightwhite": (255, 255, 255),
}
SUBSTITUTE = {"⎿": "└", "⏸": "‖", "📍": "◎", "️": ""}

# --- privacy --------------------------------------------------------------
REDACT = [
    (re.compile(r"/tmp/claude-\d+/\S*chicago-demo"), "~/chicago-demo"),
    (re.compile(r"/…/\S*chicago-demo"), "~/chicago-demo"),
    (re.compile(r"Aaron VanSledright"), "avansledright"),
]
# Anything matching this aborts the render. Generic patterns live here; put
# your own (name, street, email) in DEMO_PRIVATE_PATTERNS, a regex kept out
# of the repo, e.g.  DEMO_PRIVATE_PATTERNS='Jane|Doe|Elm St|@example\.com'
_GENERIC = r"(?i:/tmp/claude-\d+|scratchpad|/home/|/Users/|@gmail\.com)"
_PRIVATE = os.environ.get("DEMO_PRIVATE_PATTERNS", "")
FORBIDDEN = re.compile(_GENERIC + ("|" + _PRIVATE if _PRIVATE else ""))
if not _PRIVATE:
    print("note: DEMO_PRIVATE_PATTERNS is unset; only generic privacy checks run", file=sys.stderr)


class DimScreen(pyte.Screen):
    """pyte has no 'dim' (SGR 2); map it onto the unused blink attribute."""

    def select_graphic_rendition(self, *attrs, **kw):
        out, i, attrs = [], 0, list(attrs)
        while i < len(attrs):
            a = attrs[i]
            if a in (38, 48) and i + 1 < len(attrs):   # extended colors: copy verbatim
                n = 3 if attrs[i + 1] == 5 else 5
                out.extend(attrs[i:i + n]); i += n; continue
            if a == 2:
                out.append(5)
            elif a == 22:
                out.extend([22, 25])
            else:
                out.append(a)
            i += 1
        super().select_graphic_rendition(*out, **kw)


def color(c: str, default):
    if c == "default":
        return default
    if c in PALETTE:
        return PALETTE[c]
    if re.fullmatch(r"[0-9a-fA-F]{6}", c):
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return default


def blend(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


class Term:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.screen = DimScreen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        self.tw, self.th = cols * CW + 48, rows * LH + 40 + 36
        self.x0 = (W - self.tw) // 2
        self.y0 = 34

    def typing(self):
        """True while text sits in the input box (the ❯ row right under a ─── rule)."""
        rows = self.screen.display
        for i in range(1, len(rows)):
            if rows[i].startswith("❯") and rows[i - 1].strip().startswith("────"):
                return rows[i][1:].replace("\xa0", " ").strip() != ""
        return False

    def busy(self):
        t = "\n".join(self.screen.display)
        return "esc to interrupt" in t.lower()

    def rows_redacted(self):
        """Per row: list of (char, Char attrs) after substitutions and redactions."""
        out = []
        for y in range(self.rows):
            line = self.screen.buffer[y]
            cells = [line[x] for x in range(self.cols)]
            text = "".join(c.data or " " for c in cells)
            for pat, rep in REDACT:
                for m in list(pat.finditer(text))[::-1]:
                    s, e = m.span()
                    attrs = cells[s]
                    new = [attrs._replace(data=ch) for ch in rep.ljust(e - s)]
                    cells[s:e] = new
                    text = "".join(c.data or " " for c in cells)
            if FORBIDDEN.search(text):
                raise SystemExit(f"privacy check failed on row {y}: {text.strip()!r}")
            out.append(cells)
        return out

    def draw(self, img: Image.Image):
        d = ImageDraw.Draw(img)
        x0, y0 = self.x0, self.y0
        d.rounded_rectangle([x0, y0, x0 + self.tw, y0 + self.th], radius=14, fill=TERM_BG)
        d.rounded_rectangle([x0, y0, x0 + self.tw, y0 + 40], radius=14, fill=BAR_BG)
        d.rectangle([x0, y0 + 26, x0 + self.tw, y0 + 40], fill=BAR_BG)
        for i, c in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
            d.ellipse([x0 + 18 + i * 26, y0 + 13, x0 + 32 + i * 26, y0 + 27], fill=c)
        label = "~/chicago-demo — claude"
        d.text((x0 + (self.tw - F_BAR.getlength(label)) / 2, y0 + 8), label, font=F_BAR, fill=(170, 170, 175))
        tx, ty = x0 + 24, y0 + 40 + 18
        for y, cells in enumerate(self.rows_redacted()):
            x = 0
            while x < self.cols:
                c = cells[x]
                fg = color(c.fg, TERM_FG)
                bg = color(c.bg, TERM_BG)
                if c.reverse:
                    fg, bg = bg, fg
                if c.blink:  # dim
                    fg = blend(fg, bg, 0.45)
                # group a run of identical attributes
                run, x2 = [], x
                while x2 < self.cols and (cells[x2].fg, cells[x2].bg, cells[x2].bold, cells[x2].italics,
                                          cells[x2].reverse, cells[x2].blink) == \
                        (c.fg, c.bg, c.bold, c.italics, c.reverse, c.blink):
                    run.append(SUBSTITUTE.get(cells[x2].data, cells[x2].data) or " ")
                    x2 += 1
                px, py = tx + x * CW, ty + y * LH
                if bg != TERM_BG:
                    d.rectangle([px, py, px + (x2 - x) * CW, py + LH], fill=bg)
                font = (F_BOLDIT if c.italics else F_BOLD) if c.bold else (F_IT if c.italics else F_REG)
                for i, ch in enumerate(run):          # per-cell placement keeps the grid exact
                    if ch != " ":
                        d.text((px + i * CW, py + 2), ch, font=font, fill=fg)
                x = x2
        cur = self.screen.cursor
        if not cur.hidden:
            px, py = tx + cur.x * CW, ty + cur.y * LH
            d.rectangle([px, py + 2, px + CW - 2, py + LH - 2], outline=TERM_FG)


def subtitle_lines(text: str, dur: float):
    """Split narration into sentence chunks timed by length."""
    chunks = []
    for p in re.split(r"(?<=[.!?:])\s+", text):
        if len(p) > 150:                       # very long sentence: split at a comma
            cut = p.find(", ", len(p) // 3)
            chunks += [p[:cut + 1], p[cut + 2:]] if cut > 0 else [p]
        else:
            chunks.append(p)
    total = sum(len(c) for c in chunks)
    t, out = 0.0, []
    for c in chunks:
        dt = dur * len(c) / total
        out.append((t, t + dt, c))
        t += dt
    return out


def draw_subtitle(img, text):
    if not text:
        return
    d = ImageDraw.Draw(img)
    lines = textwrap.wrap(text, 78)
    y = H - 26 - len(lines) * 44
    for ln in lines:
        w = F_SUB.getlength(ln)
        d.rounded_rectangle([(W - w) / 2 - 16, y - 4, (W + w) / 2 + 16, y + 42], radius=8, fill=(0, 0, 0))
        d.text(((W - w) / 2, y), ln, font=F_SUB, fill=SUB_FG)
        y += 44


def title_frame(title, sub):
    img = Image.new("RGB", (W, H), BG_OUTER)
    d = ImageDraw.Draw(img)
    d.text(((W - F_TITLE.getlength(title)) / 2, H / 2 - 150), title, font=F_TITLE, fill=(250, 250, 250))
    d.rectangle([W / 2 - 70, H / 2 - 52, W / 2 + 70, H / 2 - 47], fill=ACCENT)
    for i, ln in enumerate(textwrap.wrap(sub, 70)):
        d.text(((W - F_TSUB.getlength(ln)) / 2, H / 2 - 20 + i * 50), ln, font=F_TSUB, fill=(170, 170, 178))
    return img


F_STEP = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 46)
F_BODY = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40)
F_BODYB = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 40)


def step_heading(d, n, text):
    label = f"Get an API key  ·  Step {n} of 3"
    d.text((140, 46), label, font=F_BAR, fill=ACCENT)
    d.text((140, 76), text, font=F_STEP, fill=(250, 250, 250))


def window(d, x0, y0, w, h, title, bg):
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=14, fill=bg)
    d.rounded_rectangle([x0, y0, x0 + w, y0 + 44], radius=14, fill=BAR_BG)
    d.rectangle([x0, y0 + 30, x0 + w, y0 + 44], fill=BAR_BG)
    for i, c in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
        d.ellipse([x0 + 18 + i * 26, y0 + 15, x0 + 32 + i * 26, y0 + 29], fill=c)
    return y0 + 44


def slide_form(shot_path):
    """Step 1: the City's (empty) key request form, in a browser frame."""
    img = Image.new("RGB", (W, H), BG_OUTER)
    d = ImageDraw.Draw(img)
    step_heading(d, 1, "Request one from the City")
    shot = Image.open(shot_path).convert("RGB")
    shot = shot.crop((0, 0, shot.width, min(shot.height, 1110)))
    h = 760
    shot = shot.resize((int(shot.width * h / shot.height), h), Image.LANCZOS)
    x0, y0 = 140, 160
    top = window(d, x0, y0, shot.width, h + 44 + 40, "", (255, 255, 255))
    d.rounded_rectangle([x0 + 110, y0 + 8, x0 + shot.width - 20, y0 + 36], radius=8, fill=(30, 30, 33))
    d.text((x0 + 126, y0 + 10), "chicago.spotreporters.com/open311/v2/apps/new", font=F_BAR, fill=(200, 200, 205))
    img.paste(shot, (x0, top))
    tx = x0 + shot.width + 70
    for i, ln in enumerate(["You'll enter:", "• app name and URL", "• your contact details",
                            "• accept the terms", "", "The key appears at once."]):
        d.text((tx, 260 + i * 64), ln, font=F_BODYB if i in (0, 5) else F_BODY,
               fill=(250, 250, 250) if i in (0, 5) else (190, 190, 198))
    return img


def slide_activate():
    """Step 2: new keys start inactive."""
    img = Image.new("RGB", (W, H), BG_OUTER)
    d = ImageDraw.Draw(img)
    step_heading(d, 2, "Ask the City to activate it")
    y = 250
    d.text((140, y), "New keys start out inactive  (authorized: no).", font=F_BODY, fill=(190, 190, 198))
    d.text((140, y + 110), "Email", font=F_BODY, fill=(190, 190, 198))
    d.text((140 + F_BODY.getlength("Email "), y + 110), "chi311@cityofchicago.org", font=F_BODYB, fill=ACCENT)
    d.text((140 + F_BODY.getlength("Email ") + F_BODYB.getlength("chi311@cityofchicago.org "), y + 110), "with:",
           font=F_BODY, fill=(190, 190, 198))
    for i, ln in enumerate(["your app name", "what it does", "a link to your privacy policy"]):
        d.text((200, y + 200 + i * 70), "•  " + ln, font=F_BODY, fill=(250, 250, 250))
    d.text((140, y + 470), "Until then, Claude gives you a ready-to-paste version instead.",
           font=F_BODY, fill=(150, 150, 158))
    return img


SAVE_LINES = [
    ("# option A: a file only you can read", "c"),
    ("mkdir -p ~/.config/chi311 && chmod 700 ~/.config/chi311", "$"),
    ("(umask 077; echo 'YOUR_KEY' > ~/.config/chi311/api_key)", "$"),
    ("", ""),
    ("# option B: an environment variable", "c"),
    ("export CHI311_API_KEY='YOUR_KEY'", "$"),
    ("", ""),
    ("# then restart Claude Code", "c"),
]


def slide_save():
    """Step 3: install the key (placeholder value, same commands as the README)."""
    img = Image.new("RGB", (W, H), BG_OUTER)
    d = ImageDraw.Draw(img)
    step_heading(d, 3, "Save it where the plugin can find it")
    x0, y0, w = 140, 190, 1640
    top = window(d, x0, y0, w, 44 + 60 + len(SAVE_LINES) * 50, "", TERM_BG)
    label = "~ — bash"
    d.text((x0 + (w - F_BAR.getlength(label)) / 2, y0 + 10), label, font=F_BAR, fill=(170, 170, 175))
    f = ImageFont.truetype(FONT_DIR + "DejaVuSansMono.ttf", 32)
    for i, (ln, kind) in enumerate(SAVE_LINES):
        y = top + 30 + i * 50
        if kind == "$":
            d.text((x0 + 36, y), "$", font=f, fill=PALETTE["green"])
            x = x0 + 36 + f.getlength("$ ")
            for part in re.split(r"('YOUR_KEY')", ln):
                d.text((x, y), part, font=f, fill=ACCENT if part == "'YOUR_KEY'" else TERM_FG)
                x += f.getlength(part)
        elif kind == "c":
            d.text((x0 + 36, y), ln, font=f, fill=(130, 130, 138))
    return img


class Video:
    def __init__(self, path):
        self.n = 0
        self.p = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
             "-preset", "medium", path], stdin=subprocess.PIPE)

    @property
    def t(self):
        return self.n / FPS

    def write(self, img, frames=1):
        b = img.tobytes()
        for _ in range(frames):
            self.p.stdin.write(b)
        self.n += frames

    def close(self):
        self.p.stdin.close(); self.p.wait()


def normalize(raw: str) -> str:
    """Terminal output -> plain words (cursor moves become spaces)."""
    raw = re.sub(r"\x1b\[\d*G|\x1b\[\d+C|\r|\n", " ", raw)
    raw = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b[()][A-Z0-9]", "", raw)
    return re.sub(r"\s+", " ", raw)


def main(session, vodir, narration, out, form_shot):
    vodir = Path(vodir)
    narr = json.load(open(narration))["scenes"]
    durs = json.load(open(vodir / "durations.json"))
    lines = [json.loads(l) for l in open(session)]
    hdr, events = lines[0], lines[1:]
    term = Term(hdr["cols"], hdr["rows"])

    tmp = Path(tempfile.mkdtemp())
    video = Video(str(tmp / "v.mp4"))
    cues, subs = [], []          # (start, key) for audio; (start, end, text) subtitles
    state = {"busy_until": 0.0, "queue": [], "scene_text": "", "current": {}}

    def load_scene(scene):
        state["queue"] = [(f"{scene}_{i}", ln) for i, ln in enumerate(narr.get(scene, []))]
        state["scene_text"] = ""

    def try_schedule(force=False):
        while state["queue"] and video.t >= state["busy_until"] + 0.35:
            key, ln = state["queue"][0]
            trig = ln.get("after")
            if trig and not force and trig not in state["scene_text"]:
                return
            at = video.t + 0.1
            cues.append((at, key))
            subs.extend((at + a, at + b, txt) for a, b, txt in subtitle_lines(ln["text"], durs[key]))
            state["busy_until"] = at + durs[key]
            state["current"] = ln
            state["queue"].pop(0)

    def sub_at(t):
        return next((txt for a, b, txt in subs if a <= t < b), "")

    def frame(img):
        f = img.copy(); draw_subtitle(f, sub_at(video.t)); video.write(f)

    def card_scene(scene, img, tail):
        """img: one image, or a dict of slide name -> image picked by each line's "slide"."""
        load_scene(scene)
        while state["queue"] or video.t < state["busy_until"] + tail:
            try_schedule(force=True)
            frame(img[state["current"].get("slide")] if isinstance(img, dict) else img)

    card_scene("intro", title_frame("Chicago 311 for Claude",
               "Report and track City of Chicago 311 requests by describing the problem"), 0.8)

    marks = [(e["t"], e["mark"]) for e in events if "mark" in e]
    start_t = next(t for t, m in marks if m == "start")
    end_t = next(t for t, m in marks if m == "end")
    outputs = [(e["t"], base64.b64decode(e["o"])) for e in events if "o" in e]
    oi = 0
    while oi < len(outputs) and outputs[oi][0] <= start_t:   # pre-roll: startup screen
        term.stream.feed(outputs[oi][1]); oi += 1

    pending_marks = [(t, m) for t, m in marks if start_t < t <= end_t or (t == start_t and m != "start")]
    real, last_img = start_t, None
    while real < end_t:
        while pending_marks and pending_marks[0][0] <= real:
            _, m = pending_marks.pop(0)
            # finish the previous scene's narration before moving on
            while last_img is not None and (state["queue"] or video.t < state["busy_until"] + 0.6):
                try_schedule(force=True)
                frame(last_img)
            load_scene(m)
        while oi < len(outputs) and outputs[oi][0] <= real:
            term.stream.feed(outputs[oi][1])
            state["scene_text"] += normalize(outputs[oi][1].decode("utf-8", "replace"))
            oi += 1
        if term.screen.dirty or last_img is None:
            img = Image.new("RGB", (W, H), BG_OUTER)
            term.draw(img)
            term.screen.dirty.clear()
            last_img = img
        try_schedule()
        frame(last_img)
        real += (4.0 if term.busy() else 3.0 if term.typing() else 1.0) / FPS
    while state["queue"] or video.t < state["busy_until"] + 2.5:   # let the final preview breathe
        try_schedule(force=True)
        frame(last_img)

    card_scene("apikey", {"form": slide_form(form_shot), "activate": slide_activate(),
                          "save": slide_save()}, 1.0)
    card_scene("outro", title_frame("github.com/avansledright/chicago-311",
               "Not affiliated with the City of Chicago  ·  For emergencies call 911"), 1.5)
    video.close()

    # audio track
    sr = 24000
    audio = np.zeros(int((video.t + 1) * sr), dtype=np.float32)
    for at, key in cues:
        clip, _ = sf.read(vodir / f"{key}.wav", dtype="float32")
        i = int(at * sr)
        audio[i:i + len(clip)] += clip[: len(audio) - i]
    sf.write(tmp / "a.wav", np.clip(audio * 0.95, -1, 1), sr)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp / "v.mp4", "-i", tmp / "a.wav",
                    "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out],
                   check=True)
    for at, key in cues:
        print(f"  {at:6.1f}s  {key}")
    print(f"{out}: {video.t:.0f}s")


if __name__ == "__main__":
    main(*sys.argv[1:6])
