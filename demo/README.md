# Demo video

The demo is a **real interactive Claude Code session**, recorded in a
pseudo-terminal and rendered with a narrated voiceover, followed by a
three-step "get an API key" section. Nothing in the session is mocked up.

## 1. Record

```bash
# Start with the plugin NOT installed: the session installs it on camera.
claude plugin uninstall chicago-311@chicago-311; claude plugin marketplace remove chicago-311
# Keep your API key and tracked requests out of the session for the duration:
mv ~/.config/chi311/api_key /somewhere/safe
CLAUDE_BIN="$(command -v claude)" CHI311_API_KEY= CHI311_EMAIL= \
  uv run --with pyte --with pexpect python demo/record_tui.py /path/to/empty/folder session.jsonl
mv /somewhere/safe ~/.config/chi311/api_key
```

`record_tui.py`:

- types each prompt into the real input box
- pastes slash commands in one go, so the command menu never lists your other skills
- answers the plugin-install scope menu and approves permission prompts
- logs every byte with timestamps, plus scene markers

Don't override `XDG_DATA_HOME` / `XDG_CONFIG_HOME` for the session. The native
Claude Code launcher keeps its versions there, and its updater will re-point
`~/.local/bin/claude` into whatever folder you give it.

## 2. Screenshot the key form

The key section shows the City's **empty** request form. Take it with a
throwaway browser profile, so no autofill or sign-ins appear:

```bash
google-chrome --headless=new --user-data-dir="$(mktemp -d)" --window-size=1280,1500 \
  --hide-scrollbars --screenshot=key-form.png https://chicago.spotreporters.com/open311/v2/apps/new
```

## 3. Voiceover

```bash
uv run --python 3.12 --with kokoro --with soundfile --with "misaki[en]" \
  python demo/make_voiceover.py demo/narration.json vo/
```

This runs local [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) TTS and
writes one WAV per line. In `narration.json`, each line can have:

- `after`: wait for this text to appear on screen before speaking
- `say`: text to speak when it differs from the subtitle
- `slide`: which key slide to show

Pronunciation:

- 311 and 911 are always read digit by digit.
- Kokoro reads a lone "a" as "uh". For a letter, use a phoneme override:
  `[A](/ˈA/)`.
- Re-check the `after` triggers whenever you re-record.

## 4. Render

```bash
uv run --with pyte --with pillow --with numpy --with soundfile \
  python demo/render_tui.py session.jsonl vo/ demo/narration.json dist/chicago-311-demo.mp4 key-form.png
```

The renderer:

- replays the terminal through a VT emulator (pyte), with colors, dim text,
  the input box and the status line
- redacts the working folder and the plugin author's name on every frame
- **aborts if anything private survives**. Set `DEMO_PRIVATE_PATTERNS` to a
  regex of your own details (name, street, email) before rendering; keep it
  out of the repo
- plays at 4× while Claude works and 3× while prompts are typed
- holds each scene until its narration ends, and burns in subtitles
- normalizes loudness to −16 LUFS

## Claude desktop app

That demo is screen-recorded by hand; see [desktop-recording.md](desktop-recording.md).
