# Privacy Policy

**Chicago 311 for Claude** ("the plugin"), registered with the City of Chicago
as "311 Assistant for Claude"

Effective December 5, 2026

The plugin is open-source software that runs on your own computer. It helps
you file and track City of Chicago 311 service requests through the City's
Open311 API. This policy explains what information it handles, where that
information goes, and what stays on your computer.

## The short version

- The plugin's author runs **no servers** and receives **none of your data**.
  There are no analytics, no telemetry and no tracking.
- Information leaves your computer only to do what you asked: look up an
  address, check a request, or file one.
- Nothing is submitted to the City until you have seen a preview and said yes.
- Your contact details are optional. You can file anonymously.

## Information the plugin handles

| Information | When | Where it goes |
|---|---|---|
| The problem you describe, its location, and your answers to the City's questions about it | When you file a request | The City of Chicago Open311 API, after you confirm the preview |
| Your email, first and last name, and phone | Only if you give them, or set them as defaults (`CHI311_EMAIL` etc.) | The City, with the request. They are shown in every preview, and you can remove them for any request. |
| Street addresses | When you ask the plugin to find a location | The U.S. Census Bureau geocoder, to turn the address into coordinates |
| Locations and service types | When the plugin checks for existing reports nearby | The City's Open311 API (a read-only search) |
| Service request (SR) numbers | When you check a request's status | The City's Open311 API and, for some request types, the City's open data portal (data.cityofchicago.org) |
| Your Open311 API key | When you submit | The City's Open311 API, which uses it to identify the app |

## Who receives it

- **The City of Chicago** receives the requests you choose to file, through
  its Open311 service, which Connected Bits LLC (SpotReporters) operates for
  the City at chicago.spotreporters.com. The City handles requests under its
  own policies. **The City may publish service requests, including their
  location and description, in its public 311 data.** Don't put personal
  information in a description.
- **The U.S. Census Bureau** receives addresses you ask the plugin to look up.
  The plugin sends only the address.
- **Anthropic**, or another AI provider, processes your conversation with the
  AI assistant that uses the plugin. That is governed by your agreement with
  that provider, not by this plugin.

The plugin's author does not receive, see, sell or share any of this
information.

## What stays on your computer

- **A log of requests**, in `~/.local/share/chi311/submitted.jsonl`. It holds
  requests filed through the plugin and requests you ask it to track: service
  type, address, coordinates, description, SR number and dates. **It does not
  store your contact details.** It exists so you can ask "any updates on my
  requests?". Delete the file at any time to clear it, or ask the plugin to
  stop tracking a request.
- **A cache of the City's service list**, in `~/.cache/chi311/`. It contains
  no personal information.
- **Your API key and contact defaults**, if you set them, in
  `~/.config/chi311/api_key` or in environment variables that you control.

## Your choices

- **File anonymously:** leave the contact fields empty.
- **Review before sending:** every request is previewed. When the AI wrote or
  reworded the description for you, the preview says so.
- **Remove local data:** delete the files listed above, or uninstall the
  plugin.
- **Correct or remove a submitted request:** contact the City through
  [311.chicago.gov](https://311.chicago.gov) or by calling 311. The plugin
  can't change a request after it's filed.

## Children

The plugin is not directed at children under 13 and does not knowingly
collect their information.

## Not affiliated with the City

This is an independent project. It is not affiliated with or endorsed by the
City of Chicago.

## Changes

Changes to this policy are published in this file, and the
[commit history](https://github.com/avansledright/chicago-311/commits/main/PRIVACY.md)
shows every revision.

## Contact

Questions about this policy:
[open an issue](https://github.com/avansledright/chicago-311/issues) on the
project's GitHub repository.
