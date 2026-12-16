# html-walkthrough

A Claude Code skill that records a flow in your running web app and turns it into one HTML file
that plays like a video.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

## What it does

Claude writes a short steps file (go to a page, click this button, type into that field, wait
for the confirmation), and the recorder runs it in Chromium through Playwright against your
app. After each step it saves a frame and the position of the element it used. The builder
then packs those frames into a single HTML file with its own player:

- autoplay, with a cursor that glides to each element and a ripple on every click
- typed values appear letter by letter over the field
- a gentle zoom toward the element in use, which never crops it
- a caption under the screen, shown for a time that grows with its length
- progress bar with step marks, play and pause, previous and next, clickable chapters
- keyboard: space, left and right arrows, Home
- no network requests at all (a Content Security Policy in the file enforces it), so it works
  offline and from an attachment

Identical frames are stored once and frames are JPEG, so a typical flow is a few hundred
kilobytes.

## Why

Approving a new screen from a diff or a handful of screenshots is slow and misses things: the
order of the steps, what happens after the click, whether the confirmation shows up. Screen
recordings fix that but cost time to make, produce heavy files, and have to be redone by hand
whenever the screen changes.

Here the recording comes from a script, so it is repeatable: change the screen, rerun one
command, send the new file. Since the frames are the real app, the reviewer sees exactly what
will ship.

## Install

```bash
git clone https://github.com/joasumbo/html-walkthrough ~/.claude/skills/html-walkthrough
```

On Windows:

```powershell
git clone https://github.com/joasumbo/html-walkthrough "$env:USERPROFILE\.claude\skills\html-walkthrough"
```

Then install Playwright for Python and its Chromium build:

```bash
pip install playwright
python -m playwright install chromium
```

## Usage

Ask Claude in plain words, with the app running locally:

- "Record a walkthrough of the new checkout so I can approve it."
- "Make a video of the onboarding flow for the PR."
- "Faz uma prévia em HTML do ecrã novo para eu aprovar." (other languages work too)

Claude walks the flow, writes the steps file, records, checks a few frames of the result, and gives
you the path of the HTML file with its size and duration. Open it in any browser.

You can also run the scripts directly:

```bash
python scripts/record.py steps.json --out frames --html walkthrough.html
python scripts/preview.py walkthrough.html --step 3 --at 0.9 --out preview.png
python scripts/build_player.py frames -o walkthrough.html --title "New checkout"
```

A minimal steps file:

```json
{
  "title": "Create a project",
  "base_url": "http://localhost:3000",
  "steps": [
    {"action": "goto", "url": "/projects", "caption": "Projects lists everything in the workspace."},
    {"action": "fill", "target": {"label": "Project name"}, "value": "Quarterly report",
     "caption": "Name the new project."},
    {"action": "click", "target": {"role": "button", "name": "Create project"},
     "caption": "It appears at the top of the list straight away."}
  ]
}
```

The full schema (actions, targets, chapters) is in
[references/steps-schema.md](references/steps-schema.md).

## What's inside

```
html-walkthrough/
  SKILL.md                     instructions Claude follows: when to record, writing steps, checking, handing over
  references/steps-schema.md   every action and target form, with an example
  scripts/steps.py             loads and validates steps files, reporting all problems at once
  scripts/record.py            runs the steps with Playwright, saves frames and element boxes
  scripts/build_player.py      packs frames and the player into one HTML file
  scripts/preview.py           opens a built file in Chromium and screenshots chosen moments
  assets/player.html           the player template (HTML, CSS and JavaScript, no dependencies)
  tests/                       unittest suite, including an end to end recording of a fixture page
```

## Testing

```bash
python -m unittest discover -s tests
```

Validation and HTML building are tested with tiny images generated in the test, no browser
needed. The integration test serves a fixture page locally, records a six step flow, builds the
player, plays it back in Chromium and checks it rendered without errors or network requests. It
is skipped when Chromium for Playwright is not installed.

## Requirements

- Python 3.10 or newer
- Playwright for Python, with Chromium installed
- Windows, macOS or Linux
- Any current browser to watch the result

## Contributing

Issues and pull requests are welcome. Keep the player free of external dependencies and
requests, keep the scripts on the standard library plus Playwright, and add a test for any
behavior you change.

## License

MIT, see [LICENSE](LICENSE).
