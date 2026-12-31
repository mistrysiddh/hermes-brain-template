---
type: skill-note
tags: [adhd, obsidian, setup, plugins]
created: 2026-12-26
---

# ADHD capture setup: plugin by plugin

Which Obsidian plugins the ADHD capture and upkeep tools expect, what each one is for, and the settings that actually matter. Plugin ids and settings follow the setup doc in [pholbo/getting-things-adhdone](https://github.com/pholbo/getting-things-adhdone) (MIT). We have not re-tested every plugin in this vault, so use the check at the bottom.

## Required

**Templater** (`templater-obsidian`)
Runs the `<%* ... %>` blocks in templates (date stamps, prompts).
- Settings → Templater → **Template folder location**: the folder that holds your templates.
- Settings → Templater → **Folder templates**: map folders to templates, for example `Daily notes → Daily`.
- If a template silently does nothing, look for curly "smart quotes" inside the script. They break the JavaScript.

**Dataview** (`dataview`)
Runs the `dataview` and `dataviewjs` query blocks in dashboard notes. No settings needed beyond turning it on.

## Only if you track tasks inside the vault

**Tasks** (`obsidian-tasks-plugin`)
Skip it if your tasks live in another app. If you use it:
- Settings → Tasks → **Global filter** must be `#task`. Without it every checkbox in the vault counts as tracked and the loose-end scan finds nothing.
- The three date emoji are separate fields: `📅` due, `⏳` scheduled, `🛫` start. A query for `scheduled today` will not match a line that only has `📅`. Put the emoji on the task line that matches the field in your query.

## Recommended

| Plugin | Id | What it does |
|---|---|---|
| Natural Language Dates | `nldates-redux` | Type "next friday", get a real date. Convenience only. |
| Force note view mode | `obsidian-view-mode-by-frontmatter` | Locks a note to Reading view with `obsidianUIMode: preview`. See below. |
| Homepage | `homepage` | Opens one chosen note when Obsidian starts. Skip it if you don't want a fixed landing page. |
| Minimal Settings | `obsidian-minimal-settings` | Settings screen for the Minimal theme. Cosmetic. |

## Dashboards are locked to Reading view, templates never are

- A note that only holds query blocks (Home, an all-tasks list, a brag list) gets `obsidianUIMode: preview` in its frontmatter, so a stray keystroke can't break a query. Cmd/Ctrl+E still opens it for editing.
- A **template** never gets that line. Templates start with a Templater block, and Reading view would show the block as text instead of running it.
- Leave the plugin's **folder rules** empty. A folder rule overrides the per-note setting, which defeats the point of setting it note by note.

## Check your vault

From the vault folder, read-only, nothing is changed:

```
python3 _System/Scripts/adhd_capture.py plugins --vault .
python3 _System/Scripts/adhd_capture.py dashboards --vault .
```

`plugins` lists missing required plugins and checks the Tasks global filter. `dashboards` lists query-only notes that are not locked, and templates that wrongly are. It cannot read the folder rules of Force note view mode, so check that one by hand.
