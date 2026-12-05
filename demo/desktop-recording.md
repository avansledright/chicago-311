# Recording the Claude desktop demo

Target: about 2 minutes, 1920×1080, recorded with OBS (or any screen recorder).

## Privacy checklist (do this before pressing record)

The desktop app shows things a terminal render doesn't. Check each one:

- [ ] **Capture only the Claude window** (OBS: *Window Capture*, not *Screen
      Capture*), so notifications, the taskbar and other apps stay out.
- [ ] **Turn on Do Not Disturb.**
- [ ] **Collapse the sidebar.** It lists your past chat titles, and your name
      and avatar sit at its bottom-left.
- [ ] **Stay out of *Settings → Account / Profile*** (they show your email).
      Only open *Extensions* and *Capabilities*.
- [ ] **Hide other extensions and connectors.** The Extensions page lists
      everything you've installed. Record that shot with the list scrolled so
      only Chicago 311 shows, or crop it in editing.
- [ ] **Leave the API key field empty** in the extension settings. If you type
      a key on camera, it's leaked; rotate it.
- [ ] **Leave email, name and phone empty** too, so the preview says
      "Anonymous".
- [ ] **Tracked requests:** if you've used `track_request` on this computer,
      your own requests would appear in shot 6. Move
      `~/.local/share/chi311/submitted.jsonl` aside before recording and
      restore it after.
- [ ] **Use only the public addresses below**, never your own.
- [ ] **Memory and project instructions:** start a chat outside any Project,
      so instructions with personal details aren't loaded.

## Files

From the [latest release](https://github.com/avansledright/chicago-311/releases/latest):
`chicago-311-<version>.mcpb` and `chicago-311-skill.zip`.

## Shot list

| # | Shot | What to do / type | Hold |
|---|---|---|---|
| 1 | Title | Card: "Chicago 311 for Claude, desktop app" | 3s |
| 2 | Install extension | Double-click the `.mcpb` → *Install* → show the settings form, all fields empty (point at the optional API key field) → *Save* / *Enable* | ~15s |
| 3 | Add the skill | *Settings → Capabilities → Skills → Upload skill* → choose `chicago-311-skill.zip` → toggle on | ~10s |
| 4 | Duplicate check | New chat: `There's a big pothole in the curb lane in front of 121 N LaSalle St, it's been there about a week. Can you report it to 311?` Allow the tool calls when asked. It should find the existing open request near City Hall | until the reply finishes, +4s |
| 5 | Status and tracking | `What's the status of that existing request?` then `Keep an eye on that one for me.` | +3s each |
| 6 | Updates | `Any updates on my 311 requests?` | +3s |
| 7 | New report and preview | New chat: `Someone spray-painted graffiti all over the mailbox on the corner by 50 W Washington St. Can you get the city to clean it?` Answer: `NE corner of Washington and Clark. Black spray-paint tags all over the front of the box, nothing offensive. Anonymous is fine.` Scroll slowly through the preview | +5s |
| 8 | End card | "github.com/avansledright/chicago-311 · Not affiliated with the City of Chicago · For emergencies call 911" | 4s |

Tips:

- When the app asks to allow a tool, choose *Allow once*. It shows viewers
  that nothing runs without permission.
- Each run is live, so Claude's wording differs from the terminal demo, and
  City data changes (the City Hall pothole may get fixed). If shot 4 finds no
  duplicate, keep going: it will ask the City's questions and show a
  preview instead.
- Mobile and claude.ai on the web can't run local extensions, so there's no
  mobile shot until a hosted connector exists.
