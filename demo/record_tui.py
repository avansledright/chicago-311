"""Record a real interactive Claude Code session for the demo video.

Drives `claude` in a pseudo-terminal, types each prompt into the real input
box, approves permission prompts, and logs every byte Claude Code draws, with
timestamps (asciicast-style JSON lines), plus scene markers for the voiceover.

    uv run --with pyte --with pexpect python demo/record_tui.py <workdir> <out.jsonl>

The plugin must NOT be installed beforehand (the session installs it).
Move ~/.config/chi311/api_key aside and unset CHI311_* for the recording (see
demo/README.md). Do NOT override XDG_CONFIG_HOME / XDG_DATA_HOME: the native
Claude Code launcher keeps its versions there and will re-point
~/.local/bin/claude into the folder you give it.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time

import pexpect
import pyte

COLS, ROWS = 100, 30
T = "mcp__plugin_chicago-311_chicago-311__"
READ_TOOLS = ",".join(T + t for t in [
    "search_services", "list_services", "get_service", "geocode_address",
    "find_nearby_requests", "validate_request", "get_request_status", "list_my_requests",
]) + ",Skill"

SCENES = [
    ("install", ["/plugin marketplace add avansledright/chicago-311",
                 "/plugin install chicago-311@chicago-311"]),
    ("pothole", ["There's a big pothole in the curb lane in front of 121 N LaSalle St, "
                 "it's been there about a week. Can you report it to 311?"]),
    ("status", ["It's probably the same one. What's the status of that existing request?"]),
    ("track", ["Keep an eye on that one for me."]),
    ("updates", ["Any updates on my 311 requests?"]),
    ("clear", ["/clear"]),
    ("graffiti", ["Someone spray-painted graffiti all over the mailbox on the corner by "
                  "50 W Washington St. Can you get the city to clean it?"]),
    ("answers", ["NE corner of Washington and Clark. Black spray-paint tags all over the front "
                 "of the box, nothing offensive. Anonymous is fine."]),
]


class Recorder:
    def __init__(self, workdir: str, out: str):
        self.screen = pyte.Screen(COLS, ROWS)
        self.stream = pyte.ByteStream(self.screen)
        self.out = open(out, "w")
        self.t0 = time.time()
        self.out.write(json.dumps({"cols": COLS, "rows": ROWS}) + "\n")
        env = dict(os.environ, TERM="xterm-256color")
        self.child = pexpect.spawn(
            os.environ.get("CLAUDE_BIN", "claude"), ["--permission-mode", "default", "--allowedTools", READ_TOOLS,
                       "--disallowedTools", "CronCreate"],
            cwd=workdir, env=env, dimensions=(ROWS, COLS))

    def now(self) -> float:
        return round(time.time() - self.t0, 3)

    def pump(self, seconds: float):
        end = time.time() + seconds
        while time.time() < end:
            try:
                data = self.child.read_nonblocking(65536, timeout=0.1)
            except pexpect.TIMEOUT:
                continue
            except pexpect.EOF:
                return
            self.stream.feed(data)
            self.out.write(json.dumps({"t": self.now(), "o": base64.b64encode(data).decode()}) + "\n")

    def mark(self, name: str):
        self.out.write(json.dumps({"t": self.now(), "mark": name}) + "\n")
        self.out.flush()

    def text(self) -> str:
        return "\n".join(self.screen.display)

    def paste(self, s: str):
        """Bracketed paste: the slash-command menu only ever shows matches for
        the whole command, never the full list of the user's commands/skills."""
        self.child.send("\x1b[200~" + s + "\x1b[201~")
        self.pump(1.2)
        self.child.send("\r")

    def type(self, s: str):
        if s.startswith("/"):
            return self.paste(s)
        for ch in s:
            self.child.send(ch)
            self.pump(0.035 if ch != " " else 0.06)
        self.pump(0.6)
        self.child.send("\r")

    def busy(self) -> bool:
        t = self.text()
        return "esc to interrupt" in t or "Esc to interrupt" in t

    def wait_turn(self, timeout: float = 360) -> None:
        """Approve permission prompts; return once Claude is idle for 3 s."""
        start, idle_since = time.time(), None
        self.pump(1.5)
        while time.time() - start < timeout:
            self.pump(0.4)
            t = self.text()
            if "Install for you (user scope)" in t and "❯ Install for you" in t:
                self.pump(2.5)          # show the scope menu, then pick user scope
                self.child.send("\r")
                self.pump(1.0)
                idle_since = None
                continue
            if "Do you want to proceed?" in t or "Do you want to allow" in t:
                self.pump(1.8)          # let viewers read the prompt
                self.child.send("\r")    # option 1: Yes
                self.pump(0.8)
                idle_since = None
                continue
            if self.busy():
                idle_since = None
                continue
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 3:
                return
        print("turn timed out", file=sys.stderr)

    def run(self):
        self.pump(7)
        self.mark("start")
        for scene, prompts in SCENES:
            self.mark(scene)
            for p in prompts:
                self.type(p)
                self.wait_turn(60 if p.startswith("/") else 360)
            self.pump(1.0)
        self.mark("end")
        self.child.send("\x03")
        self.pump(0.5)
        self.child.send("\x03")
        self.pump(1)
        self.child.terminate(force=True)
        self.out.close()
        print("final screen:\n" + self.text())


if __name__ == "__main__":
    Recorder(sys.argv[1], sys.argv[2]).run()
