# Steps file schema

The steps file is a JSON object that `scripts/record.py` runs against the live app. Read this
file when writing or debugging a steps file. `record.py` validates the whole file before it
opens the browser and lists every problem at once, so a typo costs one run, not one per typo.

## Top level

| Key | Required | Meaning |
| --- | --- | --- |
| `steps` | yes | Non-empty list of steps, run in order. The first one must be a `goto`. |
| `title` | no | Shown above the player and as the page title. Default: `Walkthrough`. |
| `base_url` | no | Prefix for relative `goto` urls, for example `http://localhost:3000`. `--base-url` overrides it. |
| `viewport` | no | `{"width": 1280, "height": 800}` by default. Integers from 200 to 4000. Use `{"width": 390, "height": 844}` for a phone layout. |

Unknown keys are rejected on purpose, at every level: a misspelled `captoin` would otherwise be
silently ignored and the step would play without its text.

## Keys every step accepts

| Key | Meaning |
| --- | --- |
| `action` | One of the actions below. |
| `caption` | Text shown under the screen while the step plays. The step stays on screen long enough to read it (about 200 words a minute, at least 2.4 s). |
| `chapter` | Starts a new chapter with this name. Steps without it belong to the chapter before. If no step has a chapter, the side list shows every step by its caption. |

## Actions

| Action | Keys | What is recorded |
| --- | --- | --- |
| `goto` | `url` | Navigates and waits for the load event. The frame after load. |
| `click` | `target` | Frame before (with the element's box), click, frame after. The player moves the cursor there and shows a click ripple. |
| `fill` | `target`, `value`, optional `secret` | Replaces the field's value. The player types `value` letter by letter over the field. With `"secret": true` the player shows dots, but the frame after still shows whatever the app renders for the field. |
| `select` | `target`, `value` | Picks an option of a native `select` by value or label. For custom dropdowns use two `click` steps. |
| `hover` | `target` | Moves the mouse onto the element, for tooltips and hover menus. Cursor moves, no ripple. |
| `press` | `key`, optional `target` | Presses a key (`Enter`, `Escape`, `Tab`, `Control+K`). With a target it focuses that element first. The player shows the key name as a keycap. |
| `wait` | `ms` or `for` | Waits a number of milliseconds (0 to 60000), or until the `for` target is visible. Use `for` after actions that load data, so the frame shows the result and not a spinner. |
| `scroll` | `target` or `y` | Brings an element to the top of the screen, and the cursor and zoom move to it; or scrolls the page by `y` pixels (negative scrolls up) with no focus point. |

After every action the recorder waits for the page to settle (load event, a short network idle
window, then `--settle` ms, 400 by default) before taking the frame.

## Targets

A target is either a Playwright selector string or an object with exactly one locator kind.
Prefer the object forms: they find elements the way a person does, and they keep working when
markup and class names change.

| Form | Example | Finds |
| --- | --- | --- |
| `role` (+ `name`, `exact`) | `{"role": "button", "name": "Save"}` | Elements by ARIA role and accessible name. The best default. |
| `label` | `{"label": "Email"}` | Form fields by their label text. |
| `placeholder` | `{"placeholder": "Search"}` | Inputs by placeholder. |
| `text` (+ `exact`) | `{"text": "Invoice #1042"}` | Elements by visible text. Substring match unless `exact` is true. |
| `testid` | `{"testid": "revenue-chart"}` | `data-testid` attribute. |
| `alt` | `{"alt": "Company logo"}` | Images by alt text. |
| `title` | `{"title": "Close"}` | Elements by title attribute. |
| `css` | `{"css": "#sidebar .active"}` | CSS selector. Last resort. |
| string | `"text=Sign in"`, `"#save"` | Any Playwright selector string. |

Add `"nth": 0` (any target) when several elements match and you want one of them. Without it
the recorder stops with an error, which is usually the better outcome: it means the selector
was ambiguous and might have clicked the wrong thing.

## Example

```json
{
  "title": "Invite a teammate",
  "base_url": "http://localhost:3000",
  "viewport": {"width": 1280, "height": 800},
  "steps": [
    {"action": "goto", "url": "/settings/team", "chapter": "Open the team page",
     "caption": "Team settings lists everyone with access to the workspace."},
    {"action": "click", "target": {"role": "button", "name": "Invite"}, "chapter": "Send the invite",
     "caption": "Invite opens a short form."},
    {"action": "fill", "target": {"label": "Email address"}, "value": "ana.costa@example.com",
     "caption": "Enter the person's work email."},
    {"action": "select", "target": {"label": "Role"}, "value": "Editor",
     "caption": "Pick what they can do. Editors can change content but not billing."},
    {"action": "click", "target": {"role": "button", "name": "Send invite"}},
    {"action": "wait", "for": {"text": "Invite sent"},
     "caption": "A confirmation appears and the invite shows as pending in the list."}
  ]
}
```

## When a step fails

`record.py` stops at the first failing step, prints the step number, action and target, and
saves `failed-step-N.png` in the output folder showing the screen at that moment. Open that
image before changing the selector: the cause is often visible (a modal still open, a login
page, a spinner), and a different selector would not help.
