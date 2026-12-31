#!/usr/bin/env python3
"""
Hermes Brain — ADHD Planning (Table 3, section "Planning", issue #98).

Rule-based planning helpers for ADHD-friendly daily and weekly planning.
Stdlib only, deterministic, no network, never writes files unless asked.
Multi-harness compatible: no module-level path resolution, --test built in,
reporting tool (exit code 0 unless --test fails).

Source for the rows: Tom's ADHD design draft (#37), Table 3, section Planning.
Row -> function map (the self-test checks every row has a callable):

   1 Generates a daily plan                     plan_day
   2 Night-before planning                      night_before
   3 Start-of-day ritual                        start_of_day
   4 End-of-day ritual                          end_of_day
   5 Weekly review                              weekly_review
   6 The system decides what's next             decide_next, no_permission_ask, spare_time_options, detect_boredom
   7 One next action at transitions             next_action_at_transition
   8 Momentum ordering                          momentum_order
   9 Energy-aware                               plan_day (energy=...), ENERGY_TAGS
  10 Time estimate per item                     plan_day (total_line)
  11 Meeting prep                               meeting_prep
  12 Meeting follow-ups                         meeting_followups
  13 List-size limits                           plan_day (overloaded=True)
  14 7 triage routes                            triage, TRIAGE_ROUTES
  15 RETRO without a NEXT is stuck              project_health
  16 Parent heading must have no SCHEDULED date lint_org_parent_scheduled
  17 Task and project state machines            validate_task, validate_project,
                                                can_move_task, can_move_project
  18 Habit-design principles                    HABIT_PRINCIPLES, check_habit

Added from Tom's comment on #100 (not a table row): burnout_check, velocity,
feeling_trend, sustainable_load, plan_with_check. The thresholds are my choices.

Honest limits:
  - The STATES come from the draft. The allowed TRANSITIONS between them are my
    own design, not taken from any of the four source repos. Review them.
  - Triage is ordered keyword rules. When no rule fits it returns a question
    instead of guessing.
  - The habit principles are text plus two small checks; they cannot enforce
    behaviour.
  - Nothing here reads or writes the vault by itself. Callers pass data in.
"""

import argparse
import datetime
import json
import random
import re
import sys

# ---------------------------------------------------------------------------
# Row 17: state machines
# ---------------------------------------------------------------------------
TASK_STATES = ("TODO", "NEXT", "DOING", "WAITING", "DONE", "CANCELLED")
PROJECT_STATES = ("PLAN", "ACTIVE", "PAUSED", "RETRO", "COMPLETED", "ABANDONED")

# Transitions are a design choice (see module docstring).
TASK_TRANSITIONS = {
    "TODO": {"NEXT", "DOING", "WAITING", "DONE", "CANCELLED"},
    "NEXT": {"TODO", "DOING", "WAITING", "DONE", "CANCELLED"},
    "DOING": {"NEXT", "WAITING", "DONE", "CANCELLED"},
    "WAITING": {"TODO", "NEXT", "DONE", "CANCELLED"},
    "DONE": set(),
    "CANCELLED": set(),
}
PROJECT_TRANSITIONS = {
    "PLAN": {"ACTIVE", "ABANDONED"},
    "ACTIVE": {"PAUSED", "RETRO", "ABANDONED"},
    "PAUSED": {"ACTIVE", "ABANDONED"},
    "RETRO": {"ACTIVE", "COMPLETED", "ABANDONED"},
    "COMPLETED": set(),
    "ABANDONED": set(),
}


def can_move_task(old, new):
    return new in TASK_TRANSITIONS.get(old, set())


def can_move_project(old, new):
    return new in PROJECT_TRANSITIONS.get(old, set())


def validate_task(task):
    """Return a list of problems. NEXT lives only in the on-deck queue;
    WAITING needs who/what plus a timestamp."""
    problems = []
    state = task.get("state")
    if state not in TASK_STATES:
        problems.append("unknown task state: %r" % (state,))
        return problems
    if state == "NEXT" and not task.get("on_deck"):
        problems.append("NEXT is only allowed in the on-deck queue")
    if state == "WAITING":
        if not task.get("who"):
            problems.append("WAITING needs who/what you are waiting on")
        if not task.get("since"):
            problems.append("WAITING needs a timestamp (since)")
    return problems


def validate_project(project):
    state = project.get("state")
    if state not in PROJECT_STATES:
        return ["unknown project state: %r" % (state,)]
    return []


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _date(value):
    if not value:
        return None
    if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
        return value
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _datetime(value):
    if not value:
        return None
    if isinstance(value, datetime.datetime):
        return value
    try:
        return datetime.datetime.fromisoformat(str(value))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Rows 8, 9, 10, 13, 1: ordering, energy, estimates, limits, daily plan
# ---------------------------------------------------------------------------
ENERGY_TAGS = ("Quick Win", "Deep Focus", "People", "Admin")
DEFAULT_CURVE = ("Quick Win", "Deep Focus", "People", "Admin")
FOCUS_LIMIT_OVERLOADED = 3   # "2-3 Focus items if big lists overwhelmed you"
LIGHT_DAY_LIMIT = 5          # lighter load on a bad day
RATING_MIN, RATING_MAX = 1, 5  # 5-point Likert scale for mood and energy (#98)
_ENERGY_WORDS = ("low", "normal", "high")


def parse_rating(value):
    """Return an int 1..5, or None when `value` is not a valid rating.
    Accepts 3 or "3". Rejects bool, 3.5, 0, 6 and text, so a typo never
    turns into a guess."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        n = value
    elif isinstance(value, str) and re.fullmatch(r"\s*[1-5]\s*", value):
        n = int(value)
    else:
        return None
    return n if RATING_MIN <= n <= RATING_MAX else None


def energy_label(value):
    """Map a 1-5 rating (or the old words low/normal/high) to low/normal/high.
    1-2 low, 3 normal, 4-5 high. Raises ValueError on anything else."""
    if isinstance(value, str) and value.strip().lower() in _ENERGY_WORDS:
        return value.strip().lower()
    n = parse_rating(value)
    if n is None:
        raise ValueError("energy must be 1-5 or low/normal/high, got %r" % (value,))
    return "low" if n <= 2 else "normal" if n == 3 else "high"


UNKNOWN_EST = 10 ** 6  # an item with no estimate is never assumed to be quick


def _est(task):
    return task.get("estimate_min") or UNKNOWN_EST


def _hardness(task):
    return (1 if task.get("energy") == "Deep Focus" else 0, _est(task))


def momentum_order(tasks, curve=DEFAULT_CURVE):
    """Quick wins first; never start with the hardest item. Sections after
    the first item follow the energy curve."""
    rank = {e: i for i, e in enumerate(curve)}
    ordered = sorted(
        tasks,
        key=lambda t: (rank.get(t.get("energy"), len(curve)),
                       _est(t),
                       str(t.get("title", ""))),
    )
    if len(ordered) > 1:
        easiest = min(ordered, key=_hardness)
        ordered.remove(easiest)
        ordered.insert(0, easiest)
    return ordered


def _is_today_candidate(task, today):
    state = task.get("state")
    if state in ("NEXT", "DOING"):
        return True
    if state == "TODO":
        due = _date(task.get("due"))
        return due is not None and due <= today
    return False


def _fmt_item(t):
    est = t.get("estimate_min")
    tag = t.get("energy") or "untagged"
    return "[%s] %s (%s)" % (tag, t.get("title", "?"),
                             "~%d min" % est if est else "no estimate")


def plan_day(tasks, today, energy="normal", overloaded=False,
             curve=DEFAULT_CURVE, mood=None, load_cap=None):
    """Build today's plan.

    energy: a 1-5 rating or low/normal/high. Low (1-2) drops Deep Focus items
    that are not due today and caps the list at 5; rating 1 caps it at 3.
    Normal/high keep everything. overloaded=True caps the focus list at 3 and
    moves the rest to `deferred`.
    mood: optional 1-5 rating. 1-2 caps the list at 5 but never drops Deep
    Focus, because a low mood is not low energy. A bad rating raises
    ValueError instead of being guessed.
    load_cap: optional whole number >= 1, the most items worth planning today
    (see sustainable_load). It only ever lowers the limit.
    """
    if load_cap is not None and (isinstance(load_cap, bool) or not isinstance(load_cap, int) or load_cap < 1):
        raise ValueError("load_cap must be a whole number of 1 or more, got %r" % (load_cap,))
    energy_rating = parse_rating(energy)
    energy = energy_label(energy)
    mood_rating = None
    if mood is not None:
        mood_rating = parse_rating(mood)
        if mood_rating is None:
            raise ValueError("mood must be 1-5, got %r" % (mood,))
    today = _date(today)
    cands = [t for t in tasks if _is_today_candidate(t, today)]
    deferred = []
    if energy == "low":
        keep = []
        for t in cands:
            due = _date(t.get("due"))
            if t.get("energy") == "Deep Focus" and not (due and due <= today):
                deferred.append(t)
            else:
                keep.append(t)
        cands = keep
    ordered = momentum_order(cands, curve)
    limits = []
    if overloaded or energy_rating == 1:
        limits.append(FOCUS_LIMIT_OVERLOADED)
    if energy == "low" or (mood_rating is not None and mood_rating <= 2):
        limits.append(LIGHT_DAY_LIMIT)
    if load_cap is not None:
        limits.append(load_cap)
    limit = min(limits) if limits else None
    if limit is not None and len(ordered) > limit:
        deferred.extend(ordered[limit:])
        ordered = ordered[:limit]
    estimated = [t for t in ordered if t.get("estimate_min")]
    total = sum(t["estimate_min"] for t in estimated)
    missing = [t.get("id") for t in ordered if not t.get("estimate_min")]
    line = "Today: ~%d min, %d actions" % (total, len(ordered))
    if missing:
        line += " (+%d without an estimate)" % len(missing)
    return {
        "date": today.isoformat(),
        "focus": ordered,
        "lines": [_fmt_item(t) for t in ordered],
        "deferred": deferred,
        "total_min": total,
        "count": len(ordered),
        "total_line": line,
        "missing_estimates": missing,
        "next_action": ordered[0].get("title") if ordered else None,
        "energy_rating": energy_rating,
        "mood_rating": mood_rating,
        "load_cap": load_cap,
    }


# ---------------------------------------------------------------------------
# Burnout check and task velocity (Tom's comment on #100)
# ---------------------------------------------------------------------------
# Tom: a 5-point Likert is useful to assess how one feels, coupled with task
# velocity: how much is loaded on the list vs how fast things actually get done
# without the feeling dropping, again and again. The numbers below are MY
# choices, not from any source. They are named so they can be changed.
VELOCITY_WINDOW = 14     # days looked back
MIN_DAYS = 3             # fewer recorded days than this: say "not enough data"
LOW_FEELING = 2          # a check-in at or below this counts as low
BURNOUT_STREAK = 3       # this many low check-ins in a row: recover
SLIP_RATE = 0.5          # finishing under half of what was loaded is a slip


def _recent(records, today, window, label):
    """{date: record} for records inside the window ending today. The last
    record for a date wins. A record with no usable date is an error."""
    today = _date(today)
    if today is None:
        raise ValueError("today must be a date")
    lo = today - datetime.timedelta(days=window - 1)
    out = {}
    for r in records or []:
        d = _date(r.get("date")) if isinstance(r, dict) else None
        if d is None:
            raise ValueError("%s record needs a date: %r" % (label, r))
        if lo <= d <= today:
            out[d] = r
    return out


def _count(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("%s must be a whole number of 0 or more, got %r" % (label, value))
    return value


def velocity(history, today, window=VELOCITY_WINDOW):
    """How much was loaded vs finished. history: [{"date", "loaded", "done"}], one
    per day. Returns days, loaded, done, rate (done/loaded) and the daily
    averages. With fewer than MIN_DAYS recorded days, or nothing ever loaded,
    the numbers are None: it does not guess."""
    days = _recent(history, today, window, "history")
    rows = [(d, _count(r.get("loaded"), "loaded"), _count(r.get("done"), "done")) for d, r in sorted(days.items())]
    out = {"days": len(rows), "enough_data": len(rows) >= MIN_DAYS, "loaded": None, "done": None,
           "rate": None, "avg_loaded": None, "avg_done": None}
    if not out["enough_data"]:
        return out
    loaded = sum(r[1] for r in rows)
    done = sum(r[2] for r in rows)
    out.update(loaded=loaded, done=done, avg_loaded=round(loaded / len(rows), 2), avg_done=round(done / len(rows), 2),
               rate=round(done / loaded, 2) if loaded else None)
    return out


def feeling_trend(ratings, today, window=VELOCITY_WINDOW):
    """The 1-5 check-ins. ratings: [{"date", "rating"}]. Returns how many there
    are, the mean, the latest, and low_streak: how many of the most recent
    check-ins in a row were LOW_FEELING or lower. A rating outside 1-5 raises."""
    days = _recent(ratings, today, window, "rating")
    vals = []
    for d, r in sorted(days.items()):
        n = parse_rating(r.get("rating"))
        if n is None:
            raise ValueError("rating must be 1-5, got %r" % (r.get("rating"),))
        vals.append(n)
    streak = 0
    for n in reversed(vals):
        if n > LOW_FEELING:
            break
        streak += 1
    return {"n": len(vals), "mean": round(sum(vals) / len(vals), 2) if vals else None,
            "latest": vals[-1] if vals else None, "low_streak": streak}


def sustainable_load(history, ratings, today, window=VELOCITY_WINDOW):
    """The load that was actually finished on days that felt OK (rating 3 or
    more): the average done on those days, rounded, at least 1. None when fewer
    than MIN_DAYS such days exist. This is a cap on how many items to plan."""
    hist = _recent(history, today, window, "history")
    feel = _recent(ratings, today, window, "rating")
    done = []
    for d, r in hist.items():
        f = feel.get(d)
        if f is None:
            continue
        n = parse_rating(f.get("rating"))
        if n is None:
            raise ValueError("rating must be 1-5, got %r" % (f.get("rating"),))
        if n > LOW_FEELING:
            done.append(_count(r.get("done"), "done"))
    if len(done) < MIN_DAYS:
        return None
    return max(1, int(sum(done) / len(done) + 0.5))


def burnout_check(history, ratings, today, window=VELOCITY_WINDOW):
    """Couple the 1-5 check-ins with velocity. Status:
      unknown: not enough data to say anything
      ok:      no signal
      watch:   one signal (latest check-in low, or finishing under SLIP_RATE of the load)
      recover: BURNOUT_STREAK low check-ins in a row, or slipping on load while the mean
               feeling is 2.5 or under
    The advice is about the plan, never about effort: plan less, not try harder."""
    v = velocity(history, today, window)
    f = feeling_trend(ratings, today, window)
    reasons = []
    if f["low_streak"] >= BURNOUT_STREAK:
        reasons.append("the last %d check-ins were %d or lower" % (f["low_streak"], LOW_FEELING))
    slipping = v["rate"] is not None and v["rate"] < SLIP_RATE
    if slipping and f["mean"] is not None and f["mean"] <= 2.5:
        reasons.append("about %d%% of the load gets finished while the feeling averages %s" % (round(v["rate"] * 100), f["mean"]))
    if not v["enough_data"] and f["n"] == 0:
        status = "unknown"
    elif reasons:
        status = "recover"
    elif slipping or (f["latest"] is not None and f["latest"] <= LOW_FEELING):
        status = "watch"
    else:
        status = "ok"
    cap = sustainable_load(history, ratings, today, window)
    advice = {"unknown": "Not enough check-ins or history yet. Keep recording; nothing is inferred.",
              "ok": "No signal. Keep the current load.",
              "watch": "One signal: plan a little lighter today." + (" Recent good days finished about %d." % cap if cap else ""),
              "recover": "Plan a light day: few items, no Deep Focus unless due." + (" Recent good days finished about %d." % cap if cap else "")}[status]
    return {"status": status, "reasons": reasons, "velocity": v, "feeling": f, "sustainable_load": cap, "advice": advice}


def plan_with_check(tasks, today, history, ratings, energy="normal", mood=None, overloaded=False, curve=DEFAULT_CURVE):
    """plan_day, adjusted by the burnout check. recover: low energy and the
    overloaded cap (3 items). watch: the sustainable load as a cap, if known.
    ok / unknown: plan_day unchanged. Returns the plan plus the check."""
    bc = burnout_check(history, ratings, today)
    cap = bc["sustainable_load"] if bc["status"] in ("watch", "recover") else None
    if bc["status"] == "recover":
        energy, overloaded = "low", True
    plan = plan_day(tasks, today, energy=energy, overloaded=overloaded, curve=curve, mood=mood, load_cap=cap)
    plan["burnout_check"] = bc
    return plan


# ---------------------------------------------------------------------------
# Rows 2, 3, 4: rituals
# ---------------------------------------------------------------------------
def night_before(tasks, tomorrow, fallback=None):
    """Pre-decide at planning time, execute without deliberation."""
    plan = plan_day(tasks, tomorrow)
    first = plan["next_action"]
    out = {
        "date": plan["date"],
        "first_action": first,
        "pre_decided": [
            "First action: %s" % first if first else "No planned action: choose one tomorrow",
            "Fallback if the anchor does not happen: %s"
            % (fallback or "do the first action at the next natural break"),
        ],
        "recovery": "Evening recovery is legitimate: nothing else is due tonight.",
        "plan": plan,
    }
    return out


def start_of_day(plan, tasks, today, stale_days=14):
    today = _date(today)
    stale = []
    for t in tasks:
        if t.get("state") in ("DONE", "CANCELLED"):
            continue
        touched = _date(t.get("touched"))
        if touched and (today - touched).days >= stale_days:
            stale.append(t.get("title"))
    out = {
        "chat_name": "Daily %s" % today.isoformat(),
        "daily_note": "Daily/%s.md" % today.isoformat(),
        "steps": ["Review the plan: %s" % plan["total_line"],
                  "Pick the first action: %s" % (plan["next_action"] or "none planned")],
    }
    if stale:
        out["stale_review"] = {"offered": True, "default": "no", "count": len(stale)}
    return out


def end_of_day(tasks, today):
    today = _date(today)
    done = [t for t in tasks if t.get("state") == "DONE" and _date(t.get("done")) == today]
    return {
        "loose_ends": [t.get("title") for t in tasks if t.get("state") == "DOING"],
        "completed": [t.get("title") for t in done],
        "effort_min": sum(t.get("estimate_min") or 0 for t in done),
        "brag_items": [t.get("title") for t in done if "brag" in (t.get("tags") or [])],
        "needs_verification": [t.get("title") for t in done if not t.get("verified")],
    }


# ---------------------------------------------------------------------------
# Row 5: weekly review (4 phases)
# ---------------------------------------------------------------------------
def weekly_review(tasks, projects, habits, today):
    today = _date(today)
    open_tasks = [t for t in tasks if t.get("state") not in ("DONE", "CANCELLED")]
    horizon = []
    for t in open_tasks:
        d = _date(t.get("due"))
        if d and 0 <= (d - today).days <= 14:
            horizon.append(t)
    horizon.sort(key=lambda t: _date(t.get("due")))
    slipping = []
    for h in habits or []:
        last = _date(h.get("last_done"))
        if last is None or (today - last).days > 7:
            slipping.append(h.get("name"))
    tickler = [t for t in open_tasks
               if _date(t.get("tickler")) and 0 <= (_date(t.get("tickler")) - today).days <= 7]
    singles = [t for t in open_tasks if not t.get("project")]
    return {
        "phase_1_deadline_horizon_14d": [(t.get("title"), t.get("due")) for t in horizon],
        "phase_2_routines_and_habits": {"not_done_in_7d": slipping},
        "phase_3_tickler": [t.get("title") for t in tickler],
        "phase_4_active_board": {
            "single_actions": [t.get("title") for t in singles],
            "project_health": project_health(projects, tasks),
        },
    }


# ---------------------------------------------------------------------------
# Rows 6, 7: the system decides what's next
# ---------------------------------------------------------------------------
_PERMISSION_ASKS = (
    r"\bwould you like me to\b", r"\bdo you want me to\b", r"\bshall i\b",
    r"\bshould i\b", r"\bwant me to\b", r"\blet me know if you('d| would) like\b",
)


def no_permission_ask(text):
    """Flag phrases that hand the decision back instead of deciding."""
    low = text.lower()
    return [p for p in _PERMISSION_ASKS if re.search(p, low)]


_STOP = frozenset("this that with from have will your what when then than them they were been into just also about need want should would could there their".split())
_INTENT = re.compile(
    r"\b(?:need to|have to|got to|gotta|must|want to|going to|should|supposed to|plan to|trying to)\s+"
    r"([^.!?\n]{3,80})", re.I)
_TIE_NOTE = "tie on energy and estimate"


def _words(text):
    return {w for w in re.findall(r"[a-z0-9]{4,}", (text or "").lower()) if w not in _STOP}


def _history_score(task, history):
    """How strongly recent chat points at this task. Later lines weigh more.
    0 means the chat never mentions it."""
    mine = _words(task.get("title"))
    if not mine or not history:
        return 0.0
    n = len(history)
    return sum(len(mine & _words(line)) * (i + 1) / n for i, line in enumerate(history))


def _stated_intention(history):
    """Most recent 'I need to ...' style phrase in the chat, or None."""
    for line in reversed(history or []):
        found = _INTENT.findall(line or "")
        if found:
            return found[-1].strip().rstrip(",;:")
    return None


def decide_next(tasks, today, energy="normal", history=None, mood=None):
    """Pick one next action and say why. Infer first: when items tie, or the
    plan is empty, use recent chat `history` (list of strings, newest last).
    Ask at most one short question, and only when the chat gives nothing.
    energy and mood take a 1-5 rating. Never offers a menu."""
    plan = plan_day(tasks, today, energy=energy, overloaded=True, mood=mood)
    focus = plan["focus"]
    if focus:
        key = lambda t: (t.get("energy"), _est(t))
        tied = [t for t in focus if key(t) == key(focus[0])]
        if len(tied) > 1:
            scored = sorted(((_history_score(t, history), -i, t) for i, t in enumerate(tied)),
                            key=lambda x: (x[0], x[1]), reverse=True)
            if scored[0][0] > 0 and scored[0][0] > scored[1][0]:
                return {"next": scored[0][2].get("title"),
                        "why": "tied on energy and estimate; you talked about this one most recently",
                        "inferred": True, "question": None}
            return {"next": focus[0].get("title"),
                    "why": "%s, chat does not separate them; kept plan order" % _TIE_NOTE,
                    "inferred": False, "question": None}
        return {"next": focus[0].get("title"),
                "why": "easiest live item that keeps momentum",
                "inferred": False, "question": None}
    if history:
        pool = [t for t in tasks if t.get("state") in ("TODO", "NEXT", "DOING")]
        best = max(pool, key=lambda t: _history_score(t, history), default=None)
        if best is not None and _history_score(best, history) > 0:
            return {"next": best.get("title"),
                    "why": "nothing is due or on deck; this open item matches what you said in chat",
                    "inferred": True, "question": None}
        intent = _stated_intention(history)
        if intent:
            return {"next": intent,
                    "why": "nothing is due or on deck; taken from what you said you need to do",
                    "inferred": True, "question": None}
    return {"next": None, "why": "no live item is due or on deck, and the chat gives no lead",
            "inferred": False,
            "question": "What is the one thing that must move today?"}


SPARE_OPTIONS = 5        # Tom on #98: 5-8 is ideal, "5 seems better"
SPARE_WILDCARDS = 1      # of those, how many are random picks outside the user's taste
SPARE_BORED_WILDCARDS = 2



# Tom on #98: "assume it is the case [boredom] when the user isn't responding or
# interacting enough." The numbers are MY choices; he gave no figures.
UNANSWERED_MIN = 10      # an offer with no answer for this long counts
QUIET_WINDOW_MIN = 30    # the look-back window for "interacting enough"
MIN_INTERACTIONS = 2     # fewer than this many in the window counts as quiet
ACTIVITY_KINDS = ("offer", "reply", "task_change")


def detect_boredom(events, now):
    """Is the user bored, going by how much they are responding or interacting?
    events: [{"time": ISO datetime, "kind": "offer" | "reply" | "task_change"}]
    for the current session. An offer is something the system put in front of
    the user. A reply is a message from them, a task_change is a task they moved.
    Bored when the last offer has had no reply or task change for UNANSWERED_MIN
    minutes, or when the session is older than QUIET_WINDOW_MIN minutes and has
    fewer than MIN_INTERACTIONS replies or task changes inside that window.
    With no events nothing is known, so it says not bored and known=False. A bad
    kind, a bad time, a future event, or mixed time zones raise ValueError."""
    now_dt = _datetime(now)
    if now_dt is None:
        raise ValueError("now must be an ISO datetime, got %r" % (now,))
    evs = []
    for e in events or []:
        t = _datetime(e.get("time")) if isinstance(e, dict) else None
        if t is None:
            raise ValueError("event needs an ISO datetime time: %r" % (e,))
        if e.get("kind") not in ACTIVITY_KINDS:
            raise ValueError("event kind must be one of %s, got %r" % (", ".join(ACTIVITY_KINDS), e.get("kind")))
        if (t.tzinfo is None) != (now_dt.tzinfo is None):
            raise ValueError("events and now must both have a time zone or both have none")
        if t > now_dt:
            raise ValueError("event is after now: %r" % (e,))
        evs.append((t, e["kind"]))
    evs.sort()
    out = {"bored": False, "known": bool(evs), "reasons": []}
    if not evs:
        return out
    inter = [t for t, k in evs if k != "offer"]
    offers = [t for t, k in evs if k == "offer"]
    if offers:
        last = offers[-1]
        waited = (now_dt - last).total_seconds() / 60
        if waited >= UNANSWERED_MIN and not any(t > last for t in inter):
            out["reasons"].append("the last offer has had no answer for %d minutes" % waited)
    if (now_dt - evs[0][0]).total_seconds() / 60 >= QUIET_WINDOW_MIN:
        recent = [t for t in inter if (now_dt - t).total_seconds() / 60 <= QUIET_WINDOW_MIN]
        if len(recent) < MIN_INTERACTIONS:
            out["reasons"].append("%d interaction(s) in the last %d minutes" % (len(recent), QUIET_WINDOW_MIN))
    out["bored"] = bool(out["reasons"])
    return out


def spare_time_options(candidates, taste=(), today=None, recent=(), bored=None, n=SPARE_OPTIONS, activity=None, now=None):
    """Tom's answer on #98: when there is a lot of spare time and the choice is
    not project-centric, it is 'to each their own'. The user picks between a few
    options curated by their own taste, with a bit of randomness mixed in so a
    bored user gets variety. This is the one place a short menu is right; for
    project work decide_next still picks one thing and never offers a menu.

    candidates: [{"title", "tags": [...]}]. taste: the user's own words/tags.
    Curated picks are the best matches to taste. Wildcards are drawn from the rest
    with a random generator seeded by the date, so a day's options are stable
    and a new day gives new ones. Items offered recently are left out while
    there are enough others. `bored` swaps in more wildcards.
    bored=None means: work it out from `activity` and `now` with detect_boredom when both are
    given, otherwise not bored. An explicit True or False always wins. Returns the options
    with which kind each is, and never invents a candidate."""
    if bored is None:
        bored = bool(activity is not None and now is not None and detect_boredom(activity, now)["bored"])
    taste_set = {w.lower() for w in taste}
    seen = {r.lower() for r in recent}

    def score(c):
        words = {t.lower() for t in c.get("tags", [])} | set(re.findall(r"[a-z0-9']{3,}", c.get("title", "").lower()))
        return len(words & taste_set)
    fresh = [c for c in candidates if c.get("title", "").lower() not in seen]
    pool = fresh if len(fresh) >= n else list(candidates)
    ranked = sorted(pool, key=lambda c: (-score(c), c.get("title", "")))
    wild_n = min(SPARE_BORED_WILDCARDS if bored else SPARE_WILDCARDS, max(0, n - 1))
    curated_n = n - wild_n
    curated = [c for c in ranked if score(c) > 0][:curated_n] if taste_set else []
    rest = [c for c in ranked if c not in curated]
    if len(curated) < curated_n:           # not enough taste matches: fill with the next best, labelled honestly
        extra = rest[:curated_n - len(curated)]
        rest = rest[len(extra):]
        curated += extra
    rng = random.Random(str(today if today is not None else "no-date"))
    wild = rng.sample(rest, min(wild_n, len(rest)))
    out = [{"title": c["title"], "kind": "your taste" if taste_set and score(c) > 0 else "next best"} for c in curated]
    out += [{"title": c["title"], "kind": "something different"} for c in wild]
    return out[:n]


def next_action_at_transition(tasks, just_finished_id=None):
    """After finishing or switching, return exactly one next action."""
    live = [t for t in tasks
            if t.get("id") != just_finished_id and t.get("state") in ("NEXT", "DOING")]
    if not live:
        return None
    return momentum_order(live)[0].get("title")


# ---------------------------------------------------------------------------
# Row 14: 7 triage routes
# ---------------------------------------------------------------------------
TRIAGE_ROUTES = ("operational", "active", "someday-work", "someday-personal",
                 "waiting", "brain-note", "delete")


def triage(item, today):
    """Ordered keyword rules. Returns {route, reason} or {route: None,
    question} when no rule fits."""
    today = _date(today)
    text = (item.get("text") or "").strip()
    low = text.lower()
    if not low or re.search(r"\b(spam|junk|unsubscribe|duplicate)\b", low):
        return {"route": "delete", "reason": "empty or junk"}
    if re.search(r"\b(waiting (for|on)|pending reply|asked \w+ to)\b", low):
        return {"route": "waiting", "reason": "depends on someone else"}
    due = _date(item.get("due"))
    if re.search(r"\b(someday|maybe|one day|eventually)\b", low):
        work = item.get("area") == "work" or re.search(
            r"\b(work|client|project|team|meeting)\b", low)
        return {"route": "someday-work" if work else "someday-personal",
                "reason": "not committed yet"}
    if re.search(r"\b(note|idea|remember|fyi|reference|quote|link)\b", low) and not due:
        return {"route": "brain-note", "reason": "information, no action"}
    if re.search(r"\b(jira|sprint|on-?call|sre|incident|outage|pager|ticket|standup)\b", low):
        return {"route": "operational", "reason": "operational work (tickets, sprint, on-call)"}
    if re.search(r"\b(daily|weekly|every)\b", low):
        # The source files recurring items in a tickler, which is not one of the
        # 7 buckets, so they stay in Active with the reason stated.
        return {"route": "active", "reason": "recurring (a tickler in the source; kept in Active here)"}
    if item.get("project") or due:
        return {"route": "active", "reason": "belongs to live work or has a date"}
    return {"route": None,
            "question": "Is this part of a live project, or just something for this week?"}


# ---------------------------------------------------------------------------
# Rows 11, 12: meetings
# ---------------------------------------------------------------------------
def meeting_prep(meeting, tasks):
    start = _datetime(meeting.get("start"))
    tag = meeting.get("tag")
    matched = [t.get("title") for t in tasks
               if tag and tag in (t.get("tags") or [])
               and t.get("state") not in ("DONE", "CANCELLED")]
    stamp = start.date().isoformat() if start else "undated"
    return {
        "note": "Meetings/%s %s.md" % (stamp, meeting.get("title", "meeting")),
        "tasks": matched,
        "section": "Deep Focus",
        "ask_first": True,  # prep is offered, never created silently
    }


def meeting_followups(meetings, now):
    now = _datetime(now)
    out = []
    for m in meetings:
        end = _datetime(m.get("end"))
        if not end or m.get("followup_drafted"):
            continue
        if datetime.timedelta(0) <= now - end <= datetime.timedelta(hours=48):
            out.append({
                "meeting": m.get("title"),
                "ended": end.isoformat(),
                "draft": "Follow-up on %s: decisions, owners, next dates." % m.get("title"),
            })
    return out


# ---------------------------------------------------------------------------
# Rows 15, 16: project health, org lint
# ---------------------------------------------------------------------------
def project_health(projects, tasks):
    findings = []
    for p in projects or []:
        mine = [t for t in tasks if t.get("project") == p.get("id")]
        nexts = [t for t in mine if t.get("state") == "NEXT"]
        state = p.get("state")
        if state == "RETRO":
            if all(t.get("state") in ("DONE", "CANCELLED") for t in mine) and mine:
                findings.append({"project": p.get("id"), "finding": "ready: may be marked COMPLETED"})
            elif not nexts:
                findings.append({"project": p.get("id"), "finding": "stuck: RETRO work needs a scheduled NEXT"})
        elif state == "ACTIVE" and not nexts:
            findings.append({"project": p.get("id"), "finding": "no live next action"})
    return findings


def lint_org_parent_scheduled(text):
    """A heading that has child headings must not carry SCHEDULED, or the
    parent bleeds into the daily agenda."""
    lines = text.split("\n")
    heads = []  # (index, level, title)
    for i, line in enumerate(lines):
        m = re.match(r"^(\*+)\s+(.*)", line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2).strip()))
    bad = []
    for k, (i, level, title) in enumerate(heads):
        has_child = k + 1 < len(heads) and heads[k + 1][1] > level
        end = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        scheduled = any("SCHEDULED:" in lines[j] for j in range(i + 1, end))
        if has_child and scheduled:
            bad.append({"line": i + 1, "heading": title})
    return bad


# ---------------------------------------------------------------------------
# Row 18: habit design
# ---------------------------------------------------------------------------
HABIT_PRINCIPLES = (
    "Daily rituals are themselves tracked habits.",
    "Behavioural anchors beat clock alerts.",
    "Outcome measures without upstream triggers are decoration.",
    "Pre-define fallbacks for uncertain anchors.",
    "Pre-decide at planning time, execute without deliberation.",
    "Evening recovery is legitimate.",
    "Relocate, don't inhibit (inhibition is ADHD's weakest executive function).",
)


def check_habit(habit):
    """habit: {name, anchor, anchor_kind, fallback, outcome, trigger}"""
    problems = []
    if not habit.get("anchor"):
        problems.append("no anchor: pick a thing that already happens")
    elif habit.get("anchor_kind") == "clock":
        problems.append("clock alert as anchor: prefer a behavioural anchor")
    if habit.get("anchor") and not habit.get("fallback"):
        problems.append("no fallback if the anchor does not happen")
    if habit.get("outcome") and not habit.get("trigger"):
        problems.append("outcome measure has no upstream trigger")
    return problems


# ---------------------------------------------------------------------------
# Row map and self-test
# ---------------------------------------------------------------------------
ROW_MAP = {
    1: "plan_day", 2: "night_before", 3: "start_of_day", 4: "end_of_day",
    5: "weekly_review", 6: "decide_next", 7: "next_action_at_transition",
    8: "momentum_order", 9: "plan_day", 10: "plan_day", 11: "meeting_prep",
    12: "meeting_followups", 13: "plan_day", 14: "triage",
    15: "project_health", 16: "lint_org_parent_scheduled",
    17: "validate_task", 18: "check_habit",
}


def run_self_test():
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))

    T = datetime.date(2026, 12, 24).isoformat()

    def task(i, title, energy, est, state="NEXT", **kw):
        d = {"id": i, "title": title, "energy": energy, "estimate_min": est,
             "state": state, "on_deck": True}
        d.update(kw)
        return d

    # row map is complete and callable
    check("row map covers rows 1-18", sorted(ROW_MAP) == list(range(1, 19)))
    check("every mapped function exists", all(callable(globals().get(n)) for n in ROW_MAP.values()))

    # 17 state machines
    check("task has 6 states", len(TASK_STATES) == 6)
    check("project has 6 states", len(PROJECT_STATES) == 6)
    check("DONE is terminal", not can_move_task("DONE", "TODO"))
    check("TODO -> NEXT allowed", can_move_task("TODO", "NEXT"))
    check("RETRO -> COMPLETED allowed", can_move_project("RETRO", "COMPLETED"))
    check("ACTIVE -> COMPLETED blocked", not can_move_project("ACTIVE", "COMPLETED"))
    check("ABANDONED exists and is terminal",
          "ABANDONED" in PROJECT_STATES and not PROJECT_TRANSITIONS["ABANDONED"])
    check("NEXT off the on-deck queue is a problem",
          validate_task({"state": "NEXT", "on_deck": False}) != [])
    check("WAITING needs who and since",
          len(validate_task({"state": "WAITING"})) == 2)
    check("WAITING with who+since is valid",
          validate_task({"state": "WAITING", "who": "Sam", "since": "2026-12-20T09:00"}) == [])
    check("unknown task state rejected", validate_task({"state": "LATER"}) != [])

    # 8 momentum, 9 energy, 10 estimates, 13 limits, 1 daily plan
    tasks = [
        task(1, "Write report", "Deep Focus", 90),
        task(2, "Reply to Sam", "Quick Win", 10),
        task(3, "Call vendor", "People", 20),
        task(4, "File receipts", "Admin", 15),
    ]
    order = momentum_order(tasks)
    check("quick win goes first", order[0]["title"] == "Reply to Sam")
    check("hardest item is not first", order[0]["title"] != "Write report")
    only_hard = [task(1, "Big", "Deep Focus", 120), task(2, "Medium", "Deep Focus", 45)]
    check("all-hard day starts with the shortest",
          momentum_order(only_hard)[0]["title"] == "Medium")
    mixed = [task(1, "Deep", "Deep Focus", 60), task(2, "Chat", "People", 20)]
    check("easier People task beats Deep Focus as first",
          momentum_order(mixed)[0]["title"] == "Chat")
    unk = momentum_order([task(1, "Unsized", "Admin", None), task(2, "Sized", "Admin", 30)])
    check("an item with no estimate is not assumed to be quick", unk[0]["title"] == "Sized")
    check("an unsized item can still be planned",
          plan_day([task(1, "Unsized", "Admin", None)], T)["count"] == 1)
    plan = plan_day(tasks, T)
    check("plan keeps all 4", plan["count"] == 4)
    check("total is the sum of estimates", plan["total_min"] == 135)
    check("total line format", plan["total_line"] == "Today: ~135 min, 4 actions")
    check("next action is the first item", plan["next_action"] == "Reply to Sam")
    nest = plan_day([task(1, "A", "Quick Win", None), task(2, "B", "Admin", 30)], T)
    check("missing estimate is flagged, not invented",
          nest["missing_estimates"] == [1] and "without an estimate" in nest["total_line"])
    low = plan_day(tasks, T, energy="low")
    check("low energy defers undue Deep Focus",
          all(t["energy"] != "Deep Focus" for t in low["focus"])
          and any(t["title"] == "Write report" for t in low["deferred"]))
    due_deep = [task(1, "Due deep", "Deep Focus", 60, state="TODO", due=T)]
    check("low energy keeps Deep Focus that is due today",
          plan_day(due_deep, T, energy="low")["count"] == 1)
    many = [task(i, "t%d" % i, "Admin", 5) for i in range(10)]
    check("overloaded caps focus at 3", plan_day(many, T, overloaded=True)["count"] == 3)
    check("overloaded keeps the rest as deferred",
          len(plan_day(many, T, overloaded=True)["deferred"]) == 7)
    check("low energy caps at 5", plan_day(many, T, energy="low")["count"] == 5)

    # 1-5 rating for mood and energy (#98)
    check("parse_rating accepts 1..5 and numeric strings",
          [parse_rating(x) for x in (1, 3, 5, "2", " 4 ")] == [1, 3, 5, 2, 4])
    check("parse_rating rejects 0, 6, 3.5, bool, text, None",
          all(parse_rating(x) is None for x in (0, 6, -1, 3.5, True, False, "high", "", "3.5", "10", None)))
    check("energy 1-2 is low, 3 normal, 4-5 high",
          [energy_label(x) for x in (1, 2, 3, 4, 5)] == ["low", "low", "normal", "high", "high"])
    check("old words still work", [energy_label(x) for x in ("low", "Normal", "HIGH")] == ["low", "normal", "high"])
    bad = []
    for x in (0, 6, "tired", None, 2.5):
        try:
            energy_label(x)
        except ValueError:
            bad.append(x)
    check("an invalid energy raises instead of being guessed", len(bad) == 5)
    check("energy rating 2 behaves like low: cap 5, defers undue Deep Focus",
          plan_day(many, T, energy=2)["count"] == 5
          and all(t["energy"] != "Deep Focus" for t in plan_day(tasks, T, energy=2)["focus"]))
    check("energy rating 1 is stricter than 2: cap 3", plan_day(many, T, energy=1)["count"] == 3)
    check("energy rating 3, 4 and 5 keep the full list", all(plan_day(many, T, energy=n)["count"] == 10 for n in (3, 4, 5)))
    check("energy rating 1 still keeps Deep Focus that is due today",
          plan_day(due_deep, T, energy=1)["count"] == 1)
    check("rating is echoed back in the plan",
          plan_day(many, T, energy="4", mood=2)["energy_rating"] == 4 and plan_day(many, T, mood=2)["mood_rating"] == 2)
    check("word energy has no numeric rating", plan_day(many, T, energy="low")["energy_rating"] is None)
    check("mood 1 and 2 cap at 5, mood 3-5 do not",
          [plan_day(many, T, mood=m)["count"] for m in (1, 2, 3, 4, 5)] == [5, 5, 10, 10, 10])
    check("low mood does not drop Deep Focus when energy is fine",
          any(t["energy"] == "Deep Focus" for t in plan_day(tasks, T, energy=4, mood=1)["focus"]))
    check("mood and energy never loosen each other's cap", plan_day(many, T, energy=1, mood=5)["count"] == 3)
    check("overloaded still wins with a good mood", plan_day(many, T, energy=5, mood=5, overloaded=True)["count"] == 3)
    mbad = []
    for x in (0, 6, "sad", 3.5):
        try:
            plan_day(many, T, mood=x)
        except ValueError:
            mbad.append(x)
    check("an invalid mood raises instead of being guessed", len(mbad) == 4)
    check("decide_next accepts ratings", decide_next(tasks, T, energy=2, mood=2)["next"] is not None)
    check("future TODO is not planned today",
          plan_day([task(1, "Later", "Admin", 5, state="TODO", due="2027-01-05")], T)["count"] == 0)

    # 2, 3, 4 rituals
    nb = night_before(tasks, T, fallback="do it after lunch")
    check("night-before pre-decides first action", "Reply to Sam" in nb["pre_decided"][0])
    check("night-before names the fallback", "after lunch" in nb["pre_decided"][1])
    stale = [task(9, "Old", "Admin", 5, state="TODO", touched="2026-11-01")]
    sod = start_of_day(plan, stale, T)
    check("start-of-day names chat and note",
          sod["chat_name"] == "Daily 2026-12-24" and sod["daily_note"] == "Daily/2026-12-24.md")
    check("stale review offered, default no",
          sod["stale_review"] == {"offered": True, "default": "no", "count": 1})
    check("no stale tasks -> no stale review", "stale_review" not in start_of_day(plan, tasks, T))
    eod = end_of_day([
        task(1, "Shipped", "Admin", 30, state="DONE", done=T, tags=["brag"]),
        task(2, "Half", "Deep Focus", 60, state="DOING"),
    ], T)
    check("end-of-day lists loose ends", eod["loose_ends"] == ["Half"])
    check("end-of-day logs completed + effort", eod["completed"] == ["Shipped"] and eod["effort_min"] == 30)
    check("end-of-day brag + verification",
          eod["brag_items"] == ["Shipped"] and eod["needs_verification"] == ["Shipped"])

    # 5 weekly review
    wk = weekly_review(
        [task(1, "Soon", "Admin", 5, state="TODO", due="2026-12-30"),
         task(2, "Far", "Admin", 5, state="TODO", due="2027-03-01"),
         task(3, "Tick", "Admin", 5, state="TODO", tickler="2026-12-26")],
        [{"id": "P1", "state": "ACTIVE"}],
        [{"name": "Walk", "last_done": "2026-12-01"}, {"name": "Read", "last_done": "2026-12-23"}], T)
    check("review phase 1 uses a 14 day horizon",
          [x[0] for x in wk["phase_1_deadline_horizon_14d"]] == ["Soon"])
    check("review phase 2 flags slipping habits",
          wk["phase_2_routines_and_habits"]["not_done_in_7d"] == ["Walk"])
    check("review phase 3 tickler", wk["phase_3_tickler"] == ["Tick"])
    check("review phase 4 has single actions and health",
          len(wk["phase_4_active_board"]["single_actions"]) == 3
          and wk["phase_4_active_board"]["project_health"][0]["finding"] == "no live next action")

    # 6, 7 decide, no permission asks
    check("permission ask is caught", no_permission_ask("Would you like me to draft a reply?") != [])
    check("a decision passes", no_permission_ask("Reply to Sam now. Draft below.") == [])
    check("decide_next picks one item", decide_next(tasks, T)["next"] == "Reply to Sam")
    check("empty plan asks one short question",
          decide_next([], T)["question"] and decide_next([], T)["next"] is None)
    check("transition returns exactly one next action, never the finished one",
          next_action_at_transition(tasks, just_finished_id=2) == "File receipts")
    check("transition with nothing live returns None", next_action_at_transition([], None) is None)

    # 6b infer first (#98): chat history breaks ties and fills an open plan
    tie = [task(11, "Update budget sheet", "Admin", 15), task(12, "Renew passport form", "Admin", 15)]
    plain = decide_next(tie, T)
    check("tie without chat keeps plan order (title order) and does not ask",
          plain["next"] == "Renew passport form" and plain["question"] is None and plain["inferred"] is False)
    hint = decide_next(tie, T, history=["morning", "the passport appointment is Friday", "ugh"])
    check("tie is broken by what the chat mentioned", hint["next"] == "Renew passport form" and hint["inferred"] is True)
    flip = decide_next(tie, T, history=["need the budget numbers"])
    check("the same rule picks the other item when the chat points there", flip["next"] == "Update budget sheet")
    both = decide_next(tie, T, history=["budget passport"])
    check("a chat that mentions both equally falls back to plan order, no question",
          both["next"] == "Renew passport form" and both["question"] is None and both["inferred"] is False)
    recent = decide_next(tie, T, history=["passport", "passport", "lunch plans", "budget"])
    check("a later mention outweighs two earlier ones (recency, not raw count)", recent["next"] == "Update budget sheet")
    check("a clear winner is not second-guessed by chat",
          decide_next(tasks, T, history=["I keep thinking about the big report"])["next"] == "Reply to Sam")
    openplan = [task(21, "Book dentist", "Admin", 10, state="TODO")]
    got = decide_next(openplan, T, history=["need to sort out the dentist soon"])
    check("empty plan uses an open item the chat mentions",
          got["next"] == "Book dentist" and got["inferred"] is True and got["question"] is None)
    intent = decide_next([], T, history=["long day", "I have to email the landlord about the heating."])
    check("empty plan uses a stated intention",
          intent["next"] == "email the landlord about the heating" and intent["question"] is None)
    check("the newest stated intention wins",
          decide_next([], T, history=["I need to call mum", "I want to finish the slides"])["next"] == "finish the slides")
    check("empty plan and a chat with no lead still asks one short question",
          decide_next([], T, history=["hello", "nice weather"])["question"] is not None
          and decide_next([], T, history=["hello"])["next"] is None)
    fun = [{"title": "Sketch something", "tags": ["art", "drawing"]}, {"title": "Watch a film", "tags": ["film"]},
           {"title": "Play guitar", "tags": ["music"]}, {"title": "Go for a walk", "tags": ["outside"]},
           {"title": "Read a novel", "tags": ["books"]}, {"title": "Cook something new", "tags": ["food"]}]
    so = spare_time_options(fun, taste=["art", "music"], today="2026-12-26")
    check("98 spare time: five options (Tom: 5 seems better) follow the user's own taste, plus one different pick, and never more than asked for",
          len(so) == 5 and [o["kind"] for o in so].count("something different") == 1
          and {o["title"] for o in so if o["kind"] == "your taste"} == {"Sketch something", "Play guitar"})
    ranked_opts = spare_time_options([{"title": "Alpha", "tags": ["art"]}, {"title": "Beta", "tags": ["art"]},
                                      {"title": "Zed", "tags": ["art", "music"]}, {"title": "Mid", "tags": []}, {"title": "Odd", "tags": []}],
                                     taste=["art", "music"], today="d")
    check("98 the best taste match comes first, ahead of an alphabetically earlier weaker one",
          [o["title"] for o in ranked_opts if o["kind"] == "your taste"] == ["Zed", "Alpha", "Beta"])
    check("98 the same day gives the same options; another day can give a different wildcard",
          so == spare_time_options(fun, taste=["art", "music"], today="2026-12-26")
          and len({tuple(o["title"] for o in spare_time_options(fun, taste=["art", "music"], today="2026-12-%02d" % d)) for d in range(1, 29)}) > 1)
    check("98 recently offered items are left out, so it does not repeat itself",
          all(o["title"] not in ("Sketch something", "Play guitar", "Watch a film")
              for o in spare_time_options(fun, taste=["art"], today="d", n=3, recent=["Sketch something", "Play guitar", "Watch a film"])))
    bo = spare_time_options(fun, taste=["art", "music"], today="2026-12-26", bored=True)
    check("98 a bored user gets more variety: two wildcards instead of one",
          len(bo) == 5 and [o["kind"] for o in bo].count("something different") == 2)
    # #98: boredom from how much the user is responding or interacting
    NOW = "2026-12-24T15:00:00"

    def raises(fn):
        try:
            fn()
        except ValueError:
            return True
        return False

    def ev(*pairs):
        return [{"time": "2026-12-24T%s:00" % t, "kind": k} for t, k in pairs]
    check("98 boredom: an offer with no answer for 10 minutes counts",
          detect_boredom(ev(("14:30", "reply"), ("14:35", "reply"), ("14:40", "offer")), NOW)["bored"]
          and not detect_boredom(ev(("14:30", "reply"), ("14:35", "reply"), ("14:55", "offer")), NOW)["bored"])
    check("98 boredom: a reply or a task change after the offer answers it",
          not detect_boredom(ev(("14:40", "offer"), ("14:45", "reply"), ("14:50", "task_change")), NOW)["bored"]
          and not detect_boredom(ev(("14:20", "reply"), ("14:30", "offer"), ("14:45", "reply"), ("14:50", "task_change")), NOW)["bored"])
    check("98 boredom: a session older than 30 minutes with under 2 interactions in the window counts",
          detect_boredom(ev(("13:00", "reply"), ("13:10", "reply"), ("14:40", "reply")), NOW)["bored"]
          and not detect_boredom(ev(("13:00", "reply"), ("14:40", "reply"), ("14:50", "task_change")), NOW)["bored"])
    check("98 boredom: a session that only just started is not judged quiet",
          not detect_boredom(ev(("14:50", "reply")), NOW)["bored"])
    check("98 boredom: no events means unknown, and not bored",
          detect_boredom([], NOW) == {"bored": False, "known": False, "reasons": []} and detect_boredom(None, NOW)["known"] is False)
    check("98 boredom: the reasons say why, in numbers",
          any("no answer for 20 minutes" in r for r in detect_boredom(ev(("14:30", "reply"), ("14:35", "reply"), ("14:40", "offer")), NOW)["reasons"])
          and any("0 interaction" in r for r in detect_boredom(ev(("13:00", "offer")), NOW)["reasons"]))
    check("98 boredom: events given out of order give the same answer",
          detect_boredom(list(reversed(ev(("14:30", "reply"), ("14:35", "reply"), ("14:40", "offer")))), NOW)
          == detect_boredom(ev(("14:30", "reply"), ("14:35", "reply"), ("14:40", "offer")), NOW))
    two_offers = ev(("14:00", "offer"), ("14:30", "reply"), ("14:50", "offer"))
    check("98 boredom: it is the latest offer that must be answered, whatever order the events arrive in",
          detect_boredom(two_offers, NOW)["bored"] and detect_boredom(list(reversed(two_offers)), NOW)["bored"])
    check("98 boredom: a bad kind, a bad time, a future event, a bad now and mixed time zones all raise",
          raises(lambda: detect_boredom([{"time": "2026-12-24T14:00:00", "kind": "click"}], NOW))
          and raises(lambda: detect_boredom([{"time": "soon", "kind": "reply"}], NOW))
          and raises(lambda: detect_boredom(ev(("15:30", "reply")), NOW)) and raises(lambda: detect_boredom([], "yesterday"))
          and raises(lambda: detect_boredom([{"time": "2026-12-24T14:00:00+00:00", "kind": "reply"}], NOW)))
    quiet = ev(("14:30", "reply"), ("14:35", "reply"), ("14:40", "offer"))
    base = spare_time_options(fun, taste=["art", "music"], today="2026-12-26")
    bored_opts = spare_time_options(fun, taste=["art", "music"], today="2026-12-26", bored=True)
    check("98 spare time: bored is worked out from activity when the caller does not say",
          spare_time_options(fun, taste=["art", "music"], today="2026-12-26", activity=quiet, now=NOW) == bored_opts != base
          and spare_time_options(fun, taste=["art", "music"], today="2026-12-26", activity=ev(("14:50", "reply")), now=NOW) == base)
    check("98 spare time: an explicit True or False beats the activity, and activity without now is ignored",
          spare_time_options(fun, taste=["art", "music"], today="2026-12-26", bored=False, activity=quiet, now=NOW) == base
          and spare_time_options(fun, taste=["art", "music"], today="2026-12-26", bored=True, activity=ev(("14:50", "reply")), now=NOW) == bored_opts
          and spare_time_options(fun, taste=["art", "music"], today="2026-12-26", activity=quiet) == base)
    check("98 no taste given: nothing is called 'your taste', and nothing is invented",
          all(o["kind"] != "your taste" for o in spare_time_options(fun, today="x")) and spare_time_options([], taste=["a"]) == []
          and len(spare_time_options(fun[:2], taste=["art"], today="x")) == 2
          and {o["title"] for o in spare_time_options(fun, taste=["art"], today="x")} <= {c["title"] for c in fun})
    check("98 project work still never gets a menu: decide_next returns one item",
          decide_next([{"id": 1, "title": "A", "state": "NEXT", "due": T}, {"id": 2, "title": "B", "state": "NEXT", "due": T}], T)["next"] in ("A", "B"))
    check("no history behaves exactly as before", decide_next([], T, history=None)["question"] is not None)
    check("inference never produces a permission-ask phrasing",
          all(no_permission_ask(decide_next(tie, T, history=["passport"])["why"]) == [] for _ in (0,)))

    # 14 triage
    check("7 routes", len(TRIAGE_ROUTES) == 7)
    check("junk -> delete", triage({"text": "unsubscribe from promo"}, T)["route"] == "delete")
    check("waiting on someone", triage({"text": "waiting on Sam for the invoice"}, T)["route"] == "waiting")
    check("note -> brain-note", triage({"text": "idea: weekly digest"}, T)["route"] == "brain-note")
    check("someday work", triage({"text": "someday redo the client onboarding"}, T)["route"] == "someday-work")
    check("someday personal", triage({"text": "maybe learn piano"}, T)["route"] == "someday-personal")
    check("single action due this week -> active, not operational",
          triage({"text": "pay rent", "due": "2026-12-27"}, T)["route"] == "active")
    check("operational means tickets, sprint and on-call work",
          [triage({"text": x}, T)["route"] for x in ("fix the jira ticket for login", "cover on-call tonight")]
          == ["operational", "operational"])
    check("recurring stays in Active with the reason said",
          triage({"text": "every day walk"}, T)["route"] == "active"
          and "tickler" in triage({"text": "every day walk"}, T)["reason"])
    check("project item -> active", triage({"text": "draft chapter", "project": "P1"}, T)["route"] == "active")
    check("no rule fits -> a question, not a guess",
          triage({"text": "that thing"}, T)["route"] is None and "question" in triage({"text": "that thing"}, T))
    check("every route the rules return is one of the 7",
          all(triage(i, T)["route"] in TRIAGE_ROUTES + (None,) for i in (
              {"text": "x"}, {"text": "spam"}, {"text": "idea"}, {"text": "every day walk"})))

    # 11, 12 meetings
    prep = meeting_prep({"title": "Sync", "start": "2026-12-26T10:00", "tag": "sync"},
                        [task(1, "Agenda", "Admin", 5, tags=["sync"]), task(2, "Other", "Admin", 5)])
    check("prep pulls tasks by tag", prep["tasks"] == ["Agenda"])
    check("prep is dated and ask-first", prep["note"].startswith("Meetings/2026-12-26") and prep["ask_first"])
    fu = meeting_followups([
        {"title": "Recent", "end": "2026-12-23T12:00"},
        {"title": "Old", "end": "2026-12-20T12:00"},
        {"title": "Done", "end": "2026-12-24T09:00", "followup_drafted": True},
    ], "2026-12-24T12:00")
    check("follow-up only inside 48 hours and not already drafted",
          [x["meeting"] for x in fu] == ["Recent"])

    # 15, 16 project health, org lint
    ph = project_health(
        [{"id": "R", "state": "RETRO"}, {"id": "S", "state": "RETRO"}],
        [task(1, "x", "Admin", 5, state="TODO", project="R"),
         task(2, "y", "Admin", 5, state="DONE", project="S")])
    check("RETRO without NEXT is stuck", {"project": "R", "finding": "stuck: RETRO work needs a scheduled NEXT"} in ph)
    check("finished RETRO may be COMPLETED", any("COMPLETED" in f["finding"] for f in ph))
    org = "* Project\nSCHEDULED: <2026-12-24>\n** Child\nSCHEDULED: <2026-12-25>\n* Leaf\nSCHEDULED: <2026-12-26>\n"
    lint = lint_org_parent_scheduled(org)
    check("parent heading with SCHEDULED is flagged", lint == [{"line": 1, "heading": "Project"}])
    check("leaf heading with SCHEDULED is fine", all(b["heading"] != "Leaf" for b in lint))

    # 18 habits
    check("7 habit principles", len(HABIT_PRINCIPLES) == 7)
    check("clock anchor flagged",
          any("clock" in p for p in check_habit({"anchor": "9am", "anchor_kind": "clock", "fallback": "x"})))
    check("outcome without trigger flagged",
          any("upstream" in p for p in check_habit({"anchor": "coffee", "fallback": "x", "outcome": "weight"})))
    check("good habit has no problems",
          check_habit({"anchor": "after coffee", "anchor_kind": "behaviour", "fallback": "after lunch",
                       "outcome": "weight", "trigger": "evening walk"}) == [])

    # #100: burnout check and task velocity
    TD = "2026-12-24"

    def days(pairs, key):
        out = []
        for i, vals in enumerate(pairs):
            d = (datetime.date(2026, 12, 24) - datetime.timedelta(days=len(pairs) - 1 - i)).isoformat()
            out.append(dict(date=d, **dict(zip(key, vals))))
        return out

    def hist(pairs):
        return days(pairs, ("loaded", "done"))

    def feel(vals):
        return days([(v,) for v in vals], ("rating",))
    v_ok = velocity(hist([(6, 5), (6, 6), (5, 4), (6, 5)]), TD)
    check("100 velocity: finished over loaded, with the daily averages",
          v_ok["enough_data"] and v_ok["loaded"] == 23 and v_ok["done"] == 20 and v_ok["rate"] == 0.87 and v_ok["avg_done"] == 5.0)
    v_few = velocity(hist([(6, 5), (6, 6)]), TD)
    check("100 velocity: under 3 recorded days says not enough data and gives no numbers",
          not v_few["enough_data"] and v_few["rate"] is None and v_few["avg_done"] is None and v_few["days"] == 2)
    check("100 velocity: nothing ever loaded gives no rate, not a divide error",
          velocity(hist([(0, 0), (0, 1), (0, 0)]), TD)["rate"] is None)
    old = [{"date": "2026-11-01", "loaded": 9, "done": 0}] + hist([(4, 4), (4, 4), (4, 3)])
    check("100 velocity: records older than the window are ignored", velocity(old, TD)["loaded"] == 12)
    dup = hist([(4, 4), (4, 4), (4, 4)]) + [{"date": TD, "loaded": 4, "done": 0}]
    check("100 velocity: two records for one day, the last one wins", velocity(dup, TD)["done"] == 8)

    check("100 velocity: a negative, a bool, a text count and a missing date all raise, none is guessed",
          raises(lambda: velocity(hist([(4, -1), (4, 4), (4, 4)]), TD)) and raises(lambda: velocity(hist([(4, True), (4, 4), (4, 4)]), TD))
          and raises(lambda: velocity(hist([(4, "3"), (4, 4), (4, 4)]), TD)) and raises(lambda: velocity([{"loaded": 1, "done": 1}], TD)))
    ft = feeling_trend(feel([4, 3, 2, 2, 1]), TD)
    check("100 feeling: mean, latest and the run of low check-ins at the end",
          ft["n"] == 5 and ft["mean"] == 2.4 and ft["latest"] == 1 and ft["low_streak"] == 3)
    check("100 feeling: a good check-in ends the low run", feeling_trend(feel([1, 1, 4, 2]), TD)["low_streak"] == 1)
    check("100 feeling: no check-ins gives None, not zero", feeling_trend([], TD)["mean"] is None and feeling_trend([], TD)["n"] == 0)
    check("100 feeling: 0, 6, 3.5 and text raise",
          all(raises(lambda v=v: feeling_trend(feel([v]), TD)) for v in (0, 6, 3.5, "ok")))
    good = hist([(6, 5), (6, 6), (6, 2), (6, 5), (6, 3)])
    check("100 sustainable load: the average finished on days that felt OK (3+), rounded",
          sustainable_load(good, feel([4, 3, 1, 4, 2]), TD) == 5)
    check("100 sustainable load: fewer than 3 OK days gives None, and it is never below 1",
          sustainable_load(good, feel([1, 1, 1, 4, 3]), TD) is None
          and sustainable_load(hist([(3, 0), (3, 0), (3, 0)]), feel([3, 3, 3]), TD) == 1)
    steady = (hist([(5, 5)] * 5), feel([4, 4, 3, 4, 4]))
    check("100 check: steady load and good feeling is ok, no reasons", burnout_check(*steady, TD)["status"] == "ok"
          and burnout_check(*steady, TD)["reasons"] == [])
    check("100 check: no history and no check-ins is unknown, and says so",
          burnout_check([], [], TD)["status"] == "unknown")
    streak = burnout_check(hist([(5, 5)] * 5), feel([4, 4, 2, 2, 1]), TD)
    check("100 check: three low check-ins in a row is recover, with the reason",
          streak["status"] == "recover" and "last 3 check-ins" in streak["reasons"][0])
    slip = burnout_check(hist([(8, 3)] * 5), feel([2, 3, 2, 3, 2]), TD)
    check("100 check: finishing under half the load while the feeling averages 2.5 or under is recover",
          slip["status"] == "recover" and slip["velocity"]["rate"] == 0.38)
    check("100 check: finishing under half the load with a good feeling is only watch",
          burnout_check(hist([(8, 3)] * 5), feel([4, 4, 3, 4, 4]), TD)["status"] == "watch")
    check("100 check: one low check-in today is watch, not recover",
          burnout_check(hist([(5, 5)] * 5), feel([4, 4, 4, 4, 2]), TD)["status"] == "watch")
    check("100 check: the advice never asks for more effort",
          all(not re.search(r"\b(try harder|push|discipline|lazy|should)\b", burnout_check(*a, TD)["advice"], re.I)
              for a in (steady, ([], []), (hist([(5, 5)] * 5), feel([2, 2, 2, 2, 2])))))
    tk = [{"id": i, "title": "t%d" % i, "state": "NEXT", "energy": "Quick Win", "estimate_min": 10 + i} for i in range(1, 8)]
    deep = {"id": 9, "title": "big", "state": "NEXT", "energy": "Deep Focus", "estimate_min": 90}
    check("100 plan_day: a load cap lowers the list and moves the rest to deferred",
          plan_day(tk, TD, load_cap=4)["count"] == 4 and len(plan_day(tk, TD, load_cap=4)["deferred"]) == 3
          and plan_day(tk, TD, load_cap=40)["count"] == 7 and plan_day(tk, TD)["load_cap"] is None)
    check("100 plan_day: a bad load cap raises", all(raises(lambda v=v: plan_day(tk, TD, load_cap=v)) for v in (0, -1, 2.5, True, "3")))
    check("100 plan with check: recover plans 3 items and defers Deep Focus that is not due",
          plan_with_check(tk + [deep], TD, hist([(5, 5)] * 5), feel([4, 4, 2, 2, 1]))["count"] == 3
          and all(t["energy"] != "Deep Focus" for t in plan_with_check(tk + [deep], TD, hist([(5, 5)] * 5), feel([4, 4, 2, 2, 1]))["focus"]))
    check("100 plan with check: watch uses the sustainable load as a cap",
          plan_with_check(tk, TD, hist([(8, 5)] * 5), feel([4, 4, 4, 4, 2]))["count"] == 5)
    check("100 plan with check: ok or unknown gives exactly the plain plan",
          plan_with_check(tk, TD, *steady)["focus"] == plan_day(tk, TD)["focus"]
          and plan_with_check(tk, TD, [], [])["focus"] == plan_day(tk, TD)["focus"])
    check("100 the same data gives the same answer", burnout_check(*steady, TD) == burnout_check(*steady, TD))

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print("%s %s" % ("PASS" if ok else "FAIL", n))
    print("\n%d/%d passed" % (len(results) - len(failed), len(results)))
    return not failed


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="ADHD planning helpers (reporting only).")
    p.add_argument("--test", action="store_true", help="run the built-in self-test")
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("plan", help="print today's plan from a tasks JSON file")
    a.add_argument("--tasks", required=True)
    a.add_argument("--today", default=datetime.date.today().isoformat())
    a.add_argument("--energy", default="normal", metavar="1-5|low|normal|high",
                   help="energy rating 1-5 (or low/normal/high)")
    a.add_argument("--mood", default=None, metavar="1-5", help="mood rating 1-5")
    a.add_argument("--overloaded", action="store_true")
    b = sub.add_parser("triage", help="route one inbox item")
    b.add_argument("text")
    b.add_argument("--today", default=datetime.date.today().isoformat())
    b.add_argument("--due")
    c = sub.add_parser("lint-org", help="flag scheduled parent headings in an org file")
    c.add_argument("file")
    e = sub.add_parser("bored", help="is the user bored, from a session's events")
    e.add_argument("--events", required=True, help="JSON: [{time, kind: offer|reply|task_change}]")
    e.add_argument("--now", default=datetime.datetime.now().isoformat(timespec="seconds"))
    d = sub.add_parser("burnout", help="check 1-5 check-ins against task velocity")
    d.add_argument("--history", required=True, help="JSON: [{date, loaded, done}]")
    d.add_argument("--ratings", required=True, help="JSON: [{date, rating}]")
    d.add_argument("--today", default=datetime.date.today().isoformat())
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.test:
        return 0 if run_self_test() else 1
    if args.cmd == "plan":
        try:
            plan = plan_day(_load(args.tasks), args.today, energy=args.energy,
                            overloaded=args.overloaded, mood=args.mood)
        except ValueError as e:
            print("error: %s" % e, file=sys.stderr)
            return 2
        print(plan["total_line"])
        for line in plan["lines"]:
            print(" -", line)
        if plan["deferred"]:
            print("Deferred:", ", ".join(str(t.get("title")) for t in plan["deferred"]))
        return 0
    if args.cmd == "triage":
        print(json.dumps(triage({"text": args.text, "due": args.due}, args.today)))
        return 0
    if args.cmd == "lint-org":
        with open(args.file, encoding="utf-8") as fh:
            print(json.dumps(lint_org_parent_scheduled(fh.read())))
        return 0
    if args.cmd == "bored":
        try:
            print(json.dumps(detect_boredom(_load(args.events), args.now), indent=2))
        except ValueError as e:
            print("error: %s" % e, file=sys.stderr)
            return 2
        return 0
    if args.cmd == "burnout":
        try:
            bc = burnout_check(_load(args.history), _load(args.ratings), args.today)
        except ValueError as e:
            print("error: %s" % e, file=sys.stderr)
            return 2
        print(json.dumps(bc, indent=2))
        return 0
    print("Use --test, plan, triage, lint-org, burnout or bored.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
