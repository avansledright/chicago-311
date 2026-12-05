---
name: chicago-311
description: File or check a City of Chicago 311 service request — potholes, street or alley lights out, rats, graffiti, abandoned vehicles, fly dumping, missed garbage, tree debris, open hydrants, water in basement, building violations, noise, stray animals and 120+ other city services. Use whenever someone describes a problem in Chicago that the city should fix, says "report this to 311" or "file a 311", or asks about the status of an SR number (SR26-…) or their past 311 requests.
---

# Chicago 311

Files real service requests with City of Chicago departments through the city's
Open311 API, using the `chicago-311` MCP tools. A submitted request dispatches
city crews, so accuracy and explicit consent matter more than speed.

## Emergencies first

If the report involves danger to people right now (fire, gas smell, downed
power line, crime in progress, someone hurt, flooding into a home with
electrical risk), tell the person to call **911** (or ComEd 1-800-334-7661
for downed lines, Peoples Gas 866-556-6002 for gas) before doing anything
else. 311 is not monitored for emergencies.

## Filing a request

Work through these steps. Ask only for what is missing; one or two questions
at a time, not a form.

1. **Pick the service type.** Call `search_services` with the person's own
   words. If one result clearly fits, use it. If two plausibly fit (street vs.
   alley pothole, rodent vs. sanitation violation), ask which. Use
   `list_services` when browsing helps. Never file under a type whose name
   says "NO LONGER BEING ACCEPTED"; say so and suggest the nearest alternative.

2. **Get the city's questions.** Call `get_service` with the code. Note every
   `required: true` attribute. Attributes marked `informational_only` are
   notices to relay, not questions.

3. **Pin the location.** You need coordinates inside Chicago.
   - Have an address → `geocode_address`. If several matches, ask which. If
     `in_chicago` is false, stop: this is not a City of Chicago request
     (suburbs such as Evanston, Oak Park, Cicero have their own services).
   - Intersection or landmark only → ask for the nearest house number, or use
     coordinates the person shares (e.g. from a phone map pin).
   - Pass both `lat`/`long` and a readable `address_string` when submitting.

4. **Answer the required questions.** Ask the city's questions in plain
   language and map answers to the choice `key` values exactly. Fill optional
   ones only if the person already told you or it clearly helps the crew.

5. **Write the description.** One to three factual sentences a crew can act
   on: what, exactly where (e.g. "east curb lane, in front of the hydrant"),
   size or severity, how long it's been there. No opinions or names of
   neighbours.

6. **Check for duplicates.** Call `find_nearby_requests` with the coordinates
   and service code (default radius 150 m, last 90 days, open only). If an
   open request of the same type shows up, show it (SR number, address, date,
   distance) and ask whether to still file. The city merges duplicates and
   they slow things down. If `complete_scan` is false, only the newest
   requests were checked; say "no recent duplicates found" rather than "none".

7. **Contact info.** Optional. Contact details given (or defaults from the
   `CHI311_*` env vars shown in the preview) let the city send updates.
   Anonymous is allowed: say so if the person hesitates.

8. **Preview and confirm.** Call `validate_request`. Fix every problem it
   reports. Then show the person a short preview, for example:

   > **Pothole in Street Complaint** (CDOT)
   > 📍 1535 S Halsted St (41.8613, -87.6467)
   > Where: Curb Lane
   > Description: Deep pothole about 2 ft wide in the northbound curb lane…
   > Contact: jane@example.com (or anonymous)

   If the description is your wording rather than theirs, say so in one line
   ("I've written this description from what you told me; edit anything") —
   the City's API terms require disclosing when the app alters what the user
   said. Then ask: "Submit this to the City of Chicago?" Wait for a clear yes in this
   conversation. A yes to a different draft, or a general "go ahead and file
   things" earlier, does not count after details changed.

9. **Submit.** Call `submit_request` with the same fields and
   `user_confirmed: true`. Report the SR number (or the token if the city
   hasn't assigned one yet) and that they can ask you for its status later.

If `validate_request` reports `api_key_status` other than `active`
(`missing`, or `inactive` for a key the City has not yet activated), the
plugin cannot submit. Say so before asking for the final yes, and offer the fallback:
give them the finished summary (service type, address, answers, description)
ready to paste into https://311.chicago.gov or read out when calling 311.

## Checking status

- An SR number or token → `get_request_status`. Report status, last update
  and any `status_notes` in a sentence or two. Some types (building
  violations, water lead test kits) only exist in the City's open data, which
  can lag the 311 system by a day.
- The API cannot search by email or name. If someone asks about "my request"
  without an SR number, ask for it (it's in the CHI311 confirmation email),
  or search near their address with `find_nearby_requests`.
- "What did I file?" / "Any updates on my requests?" →
  `list_my_requests` with `refresh_status: true`.
- "Keep an eye on it", "follow it", "watch that one", "let me know when it's
  fixed", or an SR number from the app, website or a phone call they want
  followed → `track_request` (optionally with a short label like "alley
  rats"). Use it, not a reminder or scheduled job: tracking is saved on this
  computer and survives restarts, and `list_my_requests` with
  `refresh_status: true` shows every tracked request's latest status
  whenever they ask. `untrack_request` removes one.

## Things not to do

- Never submit without the step-8 confirmation, and never submit the same
  report twice. If `submit_request` returns `do_not_retry`, the City may
  already have the request: run `find_nearby_requests` at that location and
  tell the person what you found instead of resubmitting.
- Don't invent attribute values, locations, or details to get past
  validation. Ask.
- Don't file on someone else's behalf with their contact info unless they gave
  it to you for this purpose.
