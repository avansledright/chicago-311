"""Render demo/terminal-demo.json into an MP4 that looks like a Claude Code session.

    uv run --with pillow python demo/render_terminal.py demo/terminal-demo.json dist/chicago-311-terminal-demo.mp4

The script is a replay of real recorded sessions (see demo/README.md): tool
results are one-line summaries of the real API responses and Claude's replies
are verbatim. Requires ffmpeg on PATH.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import textwrap

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 24
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SIZE = 25
FONT = ImageFont.truetype(FONT_PATH, SIZE)
BOLD = ImageFont.truetype(BOLD_PATH, SIZE)
TITLE = ImageFont.truetype(BOLD_PATH, 64)
SUB = ImageFont.truetype(FONT_PATH, 32)
CW = FONT.getbbox("M")[2]
LH = int(SIZE * 1.45)
PAD_X, TOP, BOTTOM = 56, 96, 60
COLS = (W - 2 * PAD_X) // CW
ROWS = (H - TOP - BOTTOM) // LH

BG = (24, 24, 27)
BAR = (39, 39, 44)
FG = (220, 220, 225)
DIM = (140, 140, 150)
WHITE = (250, 250, 250)
ORANGE = (217, 119, 87)
GREEN = (120, 200, 140)
BLUE = (130, 170, 230)
QUOTE = (170, 170, 185)

# Claude Code's own markers and emoji aren't in DejaVu Sans Mono; swap them for
# close equivalents, and replace anything else the font lacks.
SUBSTITUTE = {"⏺": "●", "⎿": "└", "📍": "◎", "✔": "✓"}
def _glyph_bytes(ch: str) -> bytes:
    img = Image.new("L", (SIZE * 2, SIZE * 2), 0)
    ImageDraw.Draw(img).text((2, 2), ch, font=FONT, fill=255)
    return img.tobytes()


_MISSING = _glyph_bytes("\U0010FFFD")


def has_glyph(ch: str) -> bool:
    return ch.isspace() or _glyph_bytes(ch) != _MISSING


def clean(text: str) -> str:
    out = []
    for ch in text:
        ch = SUBSTITUTE.get(ch, ch)
        if ch == "\ufe0f":
            continue
        out.append(ch if has_glyph(ch) else "?")
    return "".join(out)


# A rendered line is a list of (text, color, bold) runs.
Line = list[tuple[str, tuple[int, int, int], bool]]


def runs_from_markdown(text: str, color, bold_color=WHITE) -> Line:
    parts = re.split(r"(\*\*[^*]+\*\*)", text)
    out: Line = []
    for p in parts:
        if p.startswith("**") and p.endswith("**"):
            out.append((p[2:-2], bold_color, True))
        elif p:
            out.append((p, color, False))
    return out


def wrap_runs(runs: Line, width: int, indent: str = "") -> list[Line]:
    """Word-wrap a run list to `width` columns, continuing lines with `indent`."""
    words: list[tuple[str, tuple, bool]] = []
    for text, col, b in runs:
        for tok in re.findall(r"\S+\s*|\s+", text):
            words.append((tok, col, b))
    lines: list[Line] = [[]]
    used = 0
    for tok, col, b in words:
        if used + len(tok.rstrip()) > width and used > len(indent):
            lines.append([(indent, FG, False)] if indent else [])
            used = len(indent)
            tok = tok.lstrip()
        lines[-1].append((tok, col, b))
        used += len(tok)
    return lines


def assistant_lines(text: str) -> list[Line]:
    out: list[Line] = []
    first = True
    for raw in text.split("\n"):
        if not raw.strip():
            out.append([])
            continue
        lead = [("⏺ ", WHITE, False)] if first else [("  ", FG, False)]
        first = False
        if raw.startswith(">"):
            body = raw.lstrip("> ").rstrip()
            for i, l in enumerate(wrap_runs(runs_from_markdown(body, QUOTE), COLS - 6, "")):
                out.append([("  ", FG, False), ("▏ ", DIM, False)] + l)
            continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", raw)
        if m:
            bullet = "• " if m.group(2) in "-*" else m.group(2) + " "
            ind = "  " + " " * len(m.group(1)) + " " * len(bullet)
            ls = wrap_runs([("  " + m.group(1) + bullet, FG, False)] + runs_from_markdown(m.group(3), FG),
                           COLS, ind)
            out.extend(ls)
            continue
        ls = wrap_runs(runs_from_markdown(raw, FG), COLS - 2, "  ")
        ls[0] = lead + ls[0]
        out.extend(ls)
    return out


class Screen:
    def __init__(self):
        self.lines: list[Line] = []
        self.proc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-crf", "20", "-preset", "medium", "-movflags", "+faststart", OUT],
            stdin=subprocess.PIPE)
        self.frames = 0

    def chrome(self, d: ImageDraw.ImageDraw):
        d.rectangle([0, 0, W, 56], fill=BAR)
        for i, c in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
            d.ellipse([24 + i * 30, 19, 42 + i * 30, 37], fill=c)
        label = "claude — chicago-311 demo"
        d.text(((W - FONT.getlength(label)) / 2, 14), label, font=FONT, fill=DIM)

    def draw(self, extra: list[Line] | None = None, cursor: bool = False) -> Image.Image:
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        self.chrome(d)
        lines = self.lines + (extra or [])
        lines = lines[-ROWS:]
        y = TOP
        for ln in lines:
            x = PAD_X
            for text, col, b in ln:
                f = BOLD if b else FONT
                text = clean(text)
                d.text((x, y), text, font=f, fill=col)
                x += f.getlength(text)
            y += LH
        if cursor:
            yy = TOP + (len(lines) - 1) * LH
            xx = PAD_X + sum((BOLD if b else FONT).getlength(clean(t)) for t, _, b in (lines[-1] if lines else []))
            d.rectangle([xx + 2, yy + 3, xx + CW, yy + LH - 6], fill=FG)
        return img

    def emit(self, img: Image.Image, seconds: float):
        n = max(1, round(seconds * FPS))
        raw = img.tobytes()
        for _ in range(n):
            self.proc.stdin.write(raw)
        self.frames += n

    def hold(self, seconds: float, **kw):
        self.emit(self.draw(**kw), seconds)

    def close(self):
        self.proc.stdin.close()
        self.proc.wait()


def title_card(s: Screen, text: str, sub: str, seconds: float = 2.6):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text(((W - TITLE.getlength(text)) / 2, H / 2 - 80), text, font=TITLE, fill=WHITE)
    d.rectangle([W / 2 - 60, H / 2 + 6, W / 2 + 60, H / 2 + 10], fill=ORANGE)
    for i, l in enumerate(textwrap.wrap(sub, 80)):
        d.text(((W - SUB.getlength(l)) / 2, H / 2 + 40 + i * 46), l, font=SUB, fill=DIM)
    s.emit(img, seconds)


def type_prompt(s: Screen, text: str, color=FG):
    """Type `text` after a '> ' prompt, then commit it to the screen."""
    prompt: Line = [("> ", ORANGE, True)]
    typed = ""
    for ch in text:
        typed += ch
        ls = wrap_runs(prompt + [(typed, color, False)], COLS, "  ")
        if ch in " ,.?" or len(typed) % 2 == 0:
            s.emit(s.draw(extra=ls, cursor=True), 1 / 28 if ch != " " else 1 / 20)
    s.hold(0.45, extra=wrap_runs(prompt + [(typed, color, False)], COLS, "  "), cursor=True)
    s.lines += wrap_runs(prompt + [(text, color, False)], COLS, "  ")
    s.lines.append([])


SPIN = "✳✶✻✽✻✶"


def tool_call(s: Screen, name: str, args: str, result: str):
    label = "Skill" if name == "Skill" else f"chicago-311 · {name}"
    head = wrap_runs([("⏺ ", GREEN, False), (label, WHITE, True), (f"({args})", DIM, False)], COLS, "  ")
    for i in range(10):
        spin = [[("  ", FG, False), (SPIN[i % len(SPIN)] + " running…", DIM, False)]]
        s.emit(s.draw(extra=head + spin), 0.06)
    res = wrap_runs([("  ⎿  ", DIM, False), (result, FG, False)], COLS, "     ")
    s.lines += head + res
    s.hold(1.0)


def assistant(s: Screen, text: str):
    ls = assistant_lines(text)
    for ln in ls:
        s.lines.append(ln)
        s.emit(s.draw(), 0.07)
    s.lines.append([])
    words = len(text.split())
    s.hold(min(14.0, max(2.5, words / 4.2)))


def command(s: Screen, text: str, result: str):
    type_prompt(s, text, color=BLUE)
    s.lines.pop()  # no blank line between a command and its output
    s.hold(0.5)
    s.lines += [[("  ⎿  ", DIM, False), (result, GREEN if result.startswith("✓") else FG, False)], []]
    s.hold(1.6)


def main():
    script = json.load(open(sys.argv[1]))
    s = Screen()
    for ev in script:
        t = ev["type"]
        if t == "title":
            title_card(s, ev["text"], ev.get("sub", ""))
        elif t == "clear":
            s.lines = []
        elif t == "command":
            command(s, ev["text"], ev["result"])
        elif t == "user":
            type_prompt(s, ev["text"])
        elif t == "tool":
            tool_call(s, ev["name"], ev["args"], ev["result"])
        elif t == "assistant":
            assistant(s, ev["text"])
    s.close()
    print(f"{OUT}: {s.frames / FPS:.0f}s, {s.frames} frames")


if __name__ == "__main__":
    OUT = sys.argv[2]
    main()
