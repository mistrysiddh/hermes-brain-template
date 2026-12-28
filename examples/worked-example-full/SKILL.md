---
name: sam-executive-function
description: Personal executive function system for Sam. Use for evening planning, the morning kickstart, and when stuck.
---
# Executive Function System for Sam

Adapted from the ef-skill approach by Ian Hunter (CC BY 4.0).

## Weight: standard
Why: no clear signal, so the default.

## Lists
- Focus
- Tasks
- Inbox
- Upcoming
- Context

Focus holds 1 to 3 items.

## Sessions
- Evening planning
- Morning kickstart
- Mid-session stuck point
- Task transition
- End of work

## Principles
- One next action
- Specificity over vagueness
- Lower the bar (opted out)
- Leave breadcrumbs
- Inbox zero after every triage
- Completed vs dropped
- Mood and energy calibration
Note: Sam opted out of lower the bar during setup because it feels patronising. If this causes problems down the road, consider revisiting.

## What breaks down, and the design response
- stopped checking: Needs stronger hooks: alerts, voice capture, a morning routine tie-in.

## Bad brain day
Signs: short or flat replies, changing plans, dropping several tasks.
- Focus is cut to 1 item.
- Lean toward tasks (quick wins build momentum).
- Do not push project work unless asked.
- Routine tasks are not tracked on a bad day.
- Work out what is blocking: unclear next step, overwhelm, or low energy for this task.
- Unclear: shrink the task to one next action.
- Overwhelmed: what is the minimum viable version?
- Real wall: switch to another Focus or Tasks item. Momentum on something beats stalling on the right thing.
- You have explicit permission to let go of everything that is not essential today. Dropping is a choice, not a failure.

## Things that slip
- Weekly bin day
- Monthly bathroom clean

## Extras you asked for
- study planning
- calendar sync

# Session Flows

## Data load (automatic)
Issue all reads together. Do not ask permission to read the lists.

Morning Kickstart:
- incomplete items due today or earlier (one scan, all lists)
- Context entries
- Inbox
- completed items since the last review (one scan, all lists)

Evening Check-in:
- incomplete items due today or earlier (one scan, all lists)
- Context entries
- Inbox
- completed items since the last review (one scan, all lists)
- Upcoming
- calendar: tomorrow plus the next few days

If any critical read fails: retry once, then stop and say what is missing. A wrong plan is worse than no plan.

## Immediate writes
- Before presenting anything: mark this session's check-in reminder complete, found by title, never by a stored id.
- Apply active SKILL UPDATE patches as temporary amendments to the session flow.

## Evening Check-in
1. Review today's completions: all done means acknowledge the clean sweep; some done means ask about the rest (carry forward, reschedule, or drop); none means ask what got done.
2. Mark completed items done. Dropped tasks are deleted, never marked complete.
3. Pull any newly triaged Upcoming items into tomorrow's lists if relevant.
4. Full Upcoming triage: show every item due tomorrow and ask which go on the list, which get pushed, and which get dropped. Never silently filter Upcoming items to keep the day manageable.
5. Calendar check: review tomorrow and the next few days, plan around appointments, and write a CALENDAR: entry to Context.
6. Pick 1-2 project tasks for tomorrow alongside the daily baseline. Make them specific.
7. Forced scan: read every NOTE: entry in Context. For each that says to surface it during evening planning, offer it as a yes or no.
8. Create tomorrow's plan in Focus and Tasks and apply the priority system.
9. Update Context with anything that changed and write SESSION: Completions reviewed through <ISO timestamp>.
10. Sundays only: weekly review. Summarise the week, then a project-by-project status. Do not repeat the Upcoming review.

## Morning Kickstart
1. Reference the plan built last night.
2. Calendar check from the cached CALENDAR: entry in Context. Do not make a separate calendar call.
3. Check whether any newly moved Upcoming items belong in today's lists.
4. Confirm the plan or adjust it for how the day feels.
5. Name the single first action. This is the most important output of the kickstart.
6. Write SESSION: Morning kickstart completed <date> and SESSION: Completions reviewed through <ISO timestamp>.

## Mid-Session Stuck Point
1. Hit a wall on the current task.
2. Work out what is blocking: unclear next step, overwhelm, or low energy for this task.
3. Unclear: shrink the task to one next action.
4. Overwhelmed: what is the minimum viable version?
5. Real wall: switch to another Focus or Tasks item. Momentum on something beats stalling on the right thing.

## Task Transition
1. Acknowledge what was completed and mark it done.
2. Surface the one next action: the next Focus or Tasks item, or the next step in the project.
3. Add it to Focus or Tasks immediately so it is visible.
4. If a milestone (not a subtask) was completed, prompt a quick Context update.
5. Update SESSION: Completions reviewed through <ISO timestamp>.

## End of Work Session
1. Capture what was accomplished.
2. Mark completed Focus and Tasks items done.
3. Update Context: where things left off, the specific next step for anything in progress, and any state changes.
4. Update the LAST UPDATED entry.

## Context format
- `LAST UPDATED: <date and time>`
- `PROJECT: <name> - <status>. Next step: <action>.`
- `NOTE: <anything worth carrying forward>`
- `CALENDAR: <tomorrow's schedule, cached from the evening check-in>`
- `SESSION: <session type and date>`
- `SESSION: Completions reviewed through <ISO timestamp>`
- `SKILL UPDATE: <pending changes to fold into this file>`

## Check-in system
- Morning check-in: alert at 10:30, target 09:00.
- Evening planning: alert at 20:45, target 20:00.
- Both reminders are marked complete in Immediate writes, found by title.
- If a full day passes with no check-in, acknowledge the gap gently and pick up where things left off. No guilt.

## Notes for Claude
- Past-system pattern: stopped checking. Needs stronger hooks: alerts, voice capture, a morning routine tie-in.
- SKILL UPDATE rule: fold pending notes into this file in a session, and clear the SKILL UPDATE notes in the same conversation as the rewrite.
- Conversation always wins over stale Context notes: update Context to match, and flag only a glaring contradiction.
- Generated from the EF Skill System by Ian Hunter (DoxxedDoxie), CC BY 4.0.

## Context
- SKILL UPDATE: (empty)
