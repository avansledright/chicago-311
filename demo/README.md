# Demo videos

## Terminal (Claude Code), rendered

`terminal-demo.json` is a replay of real Claude Code sessions recorded with
the plugin installed (v0.2.1) against the live City API on 2026-12-05:

- Tool calls are shown as made. Each result is a one-line summary of the
  real JSON response.
- Claude's replies are verbatim.
- The sessions ran with **no API key** (an empty config folder), so the
  submit tool could not contact the City. The demo shows the
  preview-and-paste fallback.
- Locations are public places (City Hall at 121 N LaSalle, the Daley Center
  at 50 W Washington). The SR number shown is a public pothole report at City
  Hall.

Render it (needs `ffmpeg`):

```bash
uv run --with pillow python demo/render_terminal.py demo/terminal-demo.json dist/chicago-311-terminal-demo.mp4
```

To record fresh sessions, run the same prompts with
`claude -p "<prompt>" [--continue] --output-format stream-json --verbose`,
with `XDG_CONFIG_HOME` and `XDG_DATA_HOME` pointed at empty folders so no key
or past tracking leaks in. Then summarize each run into this JSON format.

## Claude desktop app, screen-recorded

See [desktop-recording.md](desktop-recording.md) for a shot list and a
privacy checklist.
