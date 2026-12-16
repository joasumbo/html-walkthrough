---
name: html-walkthrough
description: Record a real flow in a running web app with Playwright and deliver it as one self-contained HTML file that plays like a video, with an animated cursor, click ripples, typing letter by letter, captions, gentle zoom, chapters and keyboard controls. Offline, no video file, no external requests. For previews of the real app, recorded from a local or test server, so a new or changed screen can be approved before it ships; not for scripted tutorial videos built from mock screens. Use when the user asks to "record a walkthrough", "make a video of the flow", "demo the new screen", "preview before I approve", "screen recording for the PR" or "send a walkthrough to the team", and the same in other languages, such as "faz uma prévia em HTML", "grava o fluxo" or "mostra o ecrã novo para aprovar".
---

# HTML walkthrough

A reviewer approves a screen much faster by watching it work than by reading a diff or a list
of screenshots. A video file is heavy, needs a player, and is awkward to update. This skill
produces a single HTML file instead: frames of the real app, embedded in the page, played back
with a moving cursor and captions. It opens in any browser, works offline, and can be attached
to a message or a pull request.

Paths written as `<skill-dir>/...` point into this skill's own folder: the base directory
Claude Code shows when the skill loads (usually `~/.claude/skills/html-walkthrough`). Run the
scripts from the project root with that full path; the project does not contain them.

## When to use it

- A new screen or a changed flow is ready and needs someone's approval before it ships.
- The user asks for a walkthrough, a demo, a recording or "a video" of something in the app.
- A pull request changes UI behavior that is hard to judge from code.

If the user explicitly wants an MP4, this is the wrong tool; say so. The same goes for a
scripted tutorial built from mock screens: this skill records the real app as it is.

## The flow

1. **Make sure the app runs locally** with the change in place, and that you can reach the
   screen (test account, seeded data). Record against a local or test environment, never
   against production: the steps click real buttons. If nothing is running, start it in the
   background: `python -m http.server 8000` from a folder of static files, or the project's
   own dev command. If the browser-check skill is installed, its `with_server.py` starts the
   server, waits for the port, runs the recording and stops the server even when a step fails.
   Stop any server you started once the walkthrough is built; a leftover one holds the port
   and confuses the next run.
2. **Walk the flow once yourself** and note the exact labels and button names. Selectors built
   from what is on screen (role and name, label text) work first time far more often than
   guessed CSS.
3. **Write the steps file** in a temporary folder outside the project. Read
   `<skill-dir>/references/steps-schema.md` for the actions, targets and an example. Each step
   gets a caption that says what the viewer is looking at and why it matters, in plain words.
4. **Record and build:**

   ```bash
   python <skill-dir>/scripts/record.py steps.json --out walkthrough-frames --html walkthrough.html
   ```

   Put the outputs in a temporary folder. If a step fails, open the `failed-step-N.png` it
   saves before touching the selector.
5. **Check the result before handing it over:**

   ```bash
   python <skill-dir>/scripts/preview.py walkthrough.html --step 3 --step 6 --at 0.95 --out preview.png
   ```

   `--step` and `--at` repeat, and one browser run writes one file per moment
   (`preview-step-3.png` and so on). Pick the steps most likely to go wrong: one that zooms on
   an element near an edge, one after a scroll, and the end. Open each screenshot with the Read
   tool. Look for a frame showing a spinner instead of data, a cursor pointing at the wrong
   element, a caption that no longer matches the screen.
   `preview.py` also exits with 1 if the player logs an error or tries a network request.
6. **Hand it over.** Give the user the HTML path, its size, the number of steps and the
   duration, and wait for their approval before committing or opening a pull request for the
   screen itself. The point of the walkthrough is to catch problems while they are cheap.

## Writing good steps

- One idea per step. "Open settings, change the plan and save" is three steps; the viewer
  needs a beat to see each result.
- Captions describe what the user sees and why, not the mechanics: "The plan changes right
  away and the invoice preview updates" beats "Click the save button".
- Use `wait` with `for` after anything that loads data, so the frame shows the loaded state.
- Use `hover` only where the app has a hover state (a tooltip, a menu, a highlighted row). On
  an element without one, the frame does not change and the step only moves the cursor; a
  `scroll` or a caption on the next step usually says the same thing better.
- `scroll` with a target brings that element to the top of the screen, and the cursor and
  zoom move to it, so write the caption about that element. `scroll` with `y` moves the page
  without a focus point; use it only for a general look further down.
- Use realistic, neutral data (a plausible company name, an example.com email). The file may
  be forwarded, so never use real customer data, real names or real credentials. Mark
  passwords with `"secret": true`.
- Group steps into two to five chapters for flows longer than about eight steps, so a
  reviewer can jump to the part they care about.
- Keep the viewport the size the screen is designed for. For a mobile screen, set
  `"viewport": {"width": 390, "height": 844}`.

## Worked example

User: "Record a walkthrough of the new invite flow so the team can approve it."

Steps file (in a temporary folder):

```json
{
  "title": "Invite a teammate",
  "base_url": "http://localhost:3000",
  "steps": [
    {"action": "goto", "url": "/settings/team",
     "caption": "Team settings now shows pending invites above active members."},
    {"action": "click", "target": {"role": "button", "name": "Invite"},
     "caption": "Invite opens a short form instead of a separate page."},
    {"action": "fill", "target": {"label": "Email address"}, "value": "ana.costa@example.com",
     "caption": "Only the email is required."},
    {"action": "click", "target": {"role": "button", "name": "Send invite"}},
    {"action": "wait", "for": {"text": "Invite sent"},
     "caption": "The invite appears as pending straight away."}
  ]
}
```

Then record, preview step 3, look at the screenshot, and reply:

```
Walkthrough ready: /tmp/invite/walkthrough.html (410 KB, 5 steps, 21 s).
It shows the new inline form and the pending state after sending.
Open it in a browser; space pauses, arrows move between steps.
I will open the PR once you are happy with the flow.
```

## Options worth knowing

- `record.py --scale 2` records at double pixel density. Sharper on high density screens,
  with noticeably larger files. The default of 1 keeps files small enough to attach.
- `record.py --quality 70` lowers JPEG quality when the file is too large to send.
- `record.py --storage-state auth.json` records behind a login without showing the login.
- `record.py --headed` shows the browser while recording, useful when a step misbehaves.
- `build_player.py FRAMES -o out.html --title "..."` (next to `record.py` in
  `<skill-dir>/scripts/`) rebuilds the HTML from recorded frames without touching the app,
  for example to change the title.

To change a caption after recording, edit `walkthrough.json` in the frames folder and rerun
`build_player.py`; no need to record again.

## The player

The HTML file autoplays. The cursor glides to each element, clicks show a ripple, typed values
appear letter by letter over the field, and the view zooms gently toward the element being
used, without cropping the element or showing past the edges of the screenshot; large
elements get little or no zoom. Captions stay up for a time that grows with their length. Controls: play and pause,
previous and next step, a seekable progress bar with step marks, and a clickable chapter
list. Keyboard: space to pause, left and right arrows for steps, Home to restart. Motion is
reduced for viewers who ask their system for it. Identical frames are stored once, so a
twenty step flow is usually a few hundred kilobytes.
