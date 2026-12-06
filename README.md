# chicago-311

A [Claude Code](https://claude.com/claude-code) plugin for filing and tracking
**City of Chicago 311 service requests** in plain conversation.

[![Watch the 3-minute demo: install, report a pothole, track it, file a new request, get an API key](https://img.youtube.com/vi/oHVVvc5ws9U/maxresdefault.jpg)](https://www.youtube.com/watch?v=oHVVvc5ws9U)

▶ **[Watch the 3-minute demo](https://www.youtube.com/watch?v=oHVVvc5ws9U)**: install, report a pothole,
track it, file a new request, and get an API key.

> **You:** there's a huge pothole in front of 1535 S Halsted, been there two weeks
>
> **Claude:** That's a *Pothole in Street Complaint* (CDOT). Is it in the traffic
> lane, the curb lane, or the intersection? … No open pothole reports within
> 150 m. Here's what I'd send — submit this to the City of Chicago?

It covers all ~120 service types the city accepts online: potholes, street and
alley lights, rats, graffiti, abandoned vehicles, fly dumping, missed garbage,
tree debris, open hydrants, water in basements, building violations, noise,
stray animals and more.

> **Not affiliated with the City of Chicago.** This is an independent,
> open-source client for the City's public Open311 API. For emergencies call
> **911**.

---

## How it works

The plugin has two parts:

- **A skill** (`skills/chicago-311/SKILL.md`): the instructions Claude
  follows whenever you describe a problem in Chicago or mention an SR number.
- **An MCP server** (`server/`): small Python tools that talk to the City's
  [Open311 GeoReport v2](https://wiki.open311.org/GeoReport_v2/) API and the
  US Census geocoder.

When you describe a problem, Claude walks through these steps:

1. **Safety check.** Anything dangerous right now (fire, gas, downed lines,
   someone hurt) gets sent to 911 first.
2. **Picks the service type.** It searches the City's live catalog with your
   own words. If two types plausibly fit (street vs. alley pothole), it asks.
3. **Asks the City's questions.** Each type has its own questions, such as
   "Where is the pothole located?", with fixed choices. Claude asks only the
   required ones you haven't already answered.
4. **Pins the location.** It geocodes the address and refuses anything
   outside city limits (Evanston, Oak Park and Cicero have their own services).
5. **Checks for duplicates.** It looks for open requests of the same type
   nearby. If one exists, it shows you the SR number and asks before filing
   another.
6. **Previews.** It shows exactly what will be sent, notes if it wrote the
   description for you, and waits for an explicit **yes**.
7. **Submits** and gives you the SR number.

Later, ask *"what's the status of SR26-01234567?"* or *"any updates on my 311
requests?"*. Requests you file are logged locally in
`~/.local/share/chi311/submitted.jsonl`.

Safeguards in the code, not just the instructions:

- `submit_request` refuses unless called with `user_confirmed=true`.
- It re-validates every required answer, allowed choice and location against
  the City's definition before sending anything.
- It's annotated as a non-idempotent, outward-facing tool, and Claude Code
  asks your permission before MCP tool calls unless you've allowed them.

### Tools

| Tool | What it does |
|---|---|
| `search_services` / `list_services` | Find the right service type |
| `get_service` | The City's questions for a type: required flags, allowed choices |
| `geocode_address` | Address → lat/long; flags anything outside Chicago |
| `find_nearby_requests` | Open requests of the same type within N metres |
| `validate_request` | Dry run: the exact payload plus any problems, nothing sent |
| `submit_request` | Files the request (needs an API key) |
| `get_request_status` | Status by SR number or submission token (falls back to City open data) |
| `track_request` / `untrack_request` | Follow a request filed elsewhere (app, website, phone) by SR number |
| `list_my_requests` | Requests filed or tracked on this machine, with refreshed status |

---

## Install

**Requirements:** Claude Code, and [`uv`](https://docs.astral.sh/uv/getting-started/installation/)
(Python dependencies install automatically on first use).

In Claude Code:

```
/plugin marketplace add avansledright/chicago-311
/plugin install chicago-311@chicago-311
```

Restart Claude Code, then try: *"Is there already a pothole reported near
1535 S Halsted?"*

Everything except submitting works immediately, with no key and no sign-up:
finding service types, the City's questions, duplicate checks, status lookups.

### Claude desktop app

1. Download `chicago-311-<version>.mcpb` and `chicago-311-skill.zip` from the
   [latest release](https://github.com/avansledright/chicago-311/releases/latest).
2. **Install the extension:** double-click the `.mcpb` file, or drag it into
   *Settings → Extensions*. Fill in the optional fields: your API key (if you
   have one) and contact details for status updates.
3. **Add the skill:** *Settings → Capabilities → Skills → Upload skill*, and
   choose `chicago-311-skill.zip`.
4. Start a new chat: *"Is there already a pothole reported near 121 N LaSalle?"*

The extension runs on your computer. It uses `uv`, which the desktop app
manages; this bundle format is still marked experimental in the MCPB spec.
claude.ai on the web and the mobile apps can't run local extensions; a hosted
connector for those isn't available yet.

To build the desktop files yourself: `./scripts/build-desktop.sh` (needs
`node`/`npx` and `zip`). The output goes in `dist/`.

---

## Getting an API key (needed to submit)

The City requires a key to **create** requests. Without one, the API answers
`403 Invalid or missing api_key`, and the plugin instead gives you a
finished summary to paste into [311.chicago.gov](https://311.chicago.gov) or
read out on a 311 call.

1. **Read the terms.** They're at
   <http://dev.cityofchicago.org/docs/open311/tos/>
   ([archived copy](https://web.archive.org/web/2023/http://dev.cityofchicago.org/docs/open311/tos/)
   if the City's site is down). Accepting them is a legally binding agreement.
   Key points:
   - You need a **privacy policy** that discloses collecting personal info.
     This project's is [PRIVACY.md](PRIVACY.md). If you register your own
     key for a fork, publish your own.
   - You must **tell users when the app changes their words** (the skill
     does this in its preview).
   - **No implied City endorsement**, and no use of the City seal.
   - **Don't share your key.**
2. **Request the key** at
   <https://chicago.spotreporters.com/open311/v2/apps/new>. You'll enter an
   app name, product URL, organization, name, email and phone, and accept the
   terms.
3. **You get a key at once, but it isn't active.** The confirmation page shows
   the key with **"authorized: no"**. The City reviews applications and
   activates keys at its discretion. Until then submissions still return 403.
4. **Ask for activation.** Email **chi311@cityofchicago.org** with your app
   name and a short description of what it does, and link your privacy policy.
5. **Install the key** with one of these:

   ```bash
   # option A: a file only you can read
   mkdir -p ~/.config/chi311 && chmod 700 ~/.config/chi311
   (umask 077; echo 'YOUR_KEY' > ~/.config/chi311/api_key)

   # option B: an environment variable
   export CHI311_API_KEY='YOUR_KEY'
   ```

   Then restart Claude Code. The plugin checks `CHI311_API_KEY` first, then
   the file.

### Optional contact defaults

The City can send status updates if you include contact details. Set any of
these to have them pre-filled, shown in every preview, and removable per
request:

```bash
export CHI311_EMAIL='you@example.com'
export CHI311_FIRST_NAME='Jane'
export CHI311_LAST_NAME='Doe'
export CHI311_PHONE='312-555-0100'
```

Anonymous requests are allowed: leave these unset.

---

## Notes on the City's API (verified December 2026)

- Production endpoint: `https://chicago.spotreporters.com/open311/v2`
  ([docs page](https://chicago.spotreporters.com/open311)), run by the City's
  vendor. The older host `311api.cityofchicago.org` serves the same data, but
  its HTTPS certificate doesn't match its name, so this plugin doesn't use it.
  Override with `CHI311_BASE_URL` if needed.
- `GET /requests.json` **ignores `lat`/`long`/`radius`**. It does honor
  `service_code`, `status`, `start_date`/`end_date` and `page`, with
  `page_size` capped at 200. The duplicate check scans up to 1,000 recent
  requests of the same type and filters by distance locally.
- Attribute choice labels arrive as Ruby hash strings
  (`{"en"=>"Asphalt"}`). Submit the choice `key`.
- Attributes are posted as `attribute[CODE]=value`, or `attribute[CODE][]=`
  for multi-select.
- `media_url` must point to a jpg, png or gif. `jurisdiction_id` is optional;
  if sent, it must be `cityofchicago.org`.
- `GET /tokens/{token}.json` maps a submission token to its SR number once
  the City assigns one.
- Some request types (Building Violation, Water Lead Test Kit Request, info
  calls) are **not exposed through Open311** and return 404.
  `get_request_status` then falls back to the City's open-data copy of all
  311 requests ([`v6vf-nfxy`](https://data.cityofchicago.org/resource/v6vf-nfxy.json)).
- There is no lookup by email or name: you need the SR number from the
  CHI311 confirmation email.
- A newly issued key is rejected (403) until the City activates it.
  `validate_request` reports `api_key_status` (`missing` / `inactive` /
  `active`) by sending the key alone, with no service code or location, so no
  request can be created.

## Development

```bash
cd server
uv run --group dev pytest -q      # offline unit tests against a real catalog snapshot
```

Refresh the catalog snapshot:

```bash
curl -s https://chicago.spotreporters.com/open311/v2/services.json > server/tests/services_fixture.json
```

To try a local checkout instead of the GitHub version:
`/plugin marketplace add /path/to/chicago-311`.

## Privacy

The plugin runs on your computer and sends nothing to its author. See
[PRIVACY.md](PRIVACY.md) for what goes to the City and the Census geocoder, and
what stays on your computer.

## License

[MIT](LICENSE)
