---
title: Readme
created: 2026-11-03
type: stub
status: auto-remediated
---

# Hermes Second Brain 🧠 — Obsidian Vault Template for Hermes Agent (including OpenClaw)

**Give your Hermes/OpenClaw agent a memory it can't forget — and you can actually read.**

Every session your agent runs gets archived as plain markdown, deduped and
secret-scrubbed automatically, and staged for you to review before anything
becomes permanent. No black box, no vendor lock-in — it's just an Obsidian
vault, so you can search it, link it, graph it, and back it up like any
other notes.

[![Use this template](https://img.shields.io/badge/Use%20this-template-2EA043.svg?logo=github)](https://github.com/mistrysiddh/hermes-brain-template/generate)
[![Live Website](https://img.shields.io/badge/Showcase-Live%20Website-7C3AED.svg)](https://mistrysiddh.github.io/hermes-brain-template/)
[![Lint Scripts](https://github.com/mistrysiddh/hermes-brain-template/actions/workflows/lint.yml/badge.svg)](https://github.com/mistrysiddh/hermes-brain-template/actions/workflows/lint.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/mistrysiddh/hermes-brain-template?style=social)](https://github.com/mistrysiddh/hermes-brain-template/stargazers)

![Hermes Brain graph view](assets/graph-view-screenshot.png)

[![Hermes Brain Install Video](https://img.youtube.com/vi/2cXrS1IWsSw/0.jpg)](https://youtu.be/2cXrS1IWsSw?si=hktew9KHCpGdLgE7)

## 🚀 Try it in 60 Seconds (Verifiable)

```bash
# 1. Clone the template
git clone https://github.com/mistrysiddh/hermes-brain-template.git my-second-brain
cd my-second-brain

# 2. Run the installer (choose your OS)
#    Linux/macOS:        ./_System/Scripts/Installers/install.sh
#    Windows PowerShell: powershell -ExecutionPolicy Bypass -File .\_System\Scripts\Installers\install.ps1

# 3. Self-test the bundled MCP server (vault_search, read_note, stage_memory_candidate, ...)
python _System/Scripts/hermes_brain_mcp.py --test

# 4. List pending memory candidates (prints [] on a fresh vault)
python _System/Scripts/promote_memory.py --list
```
**✅ Verification**: step 3 ends with "All hermes-brain-mcp self-tests PASSED" and step 4 prints `[]`. No Hermes install is needed for either check.


## Why this instead of nothing?

- **You stop losing context.** Every Hermes session gets archived automatically — nothing lives only in a chat log you'll never scroll back to.
- **You stay in control of what becomes "memory."** Nothing gets promoted to Hermes's real memory without a human reading and approving it first.
- **It's just markdown.** Open it in Obsidian, `grep` it, put it in git, read it in Notepad — no proprietary format, no export step.
- **Set up once, in one paste.** A single prompt into your Hermes chat installs the vault *and* wires up hourly archiving — see below.

## Why this instead of [alternative]?

| | Hermes Brain | Raw chat logs | Vector-DB memory (e.g. Mem0) | Generic Obsidian PKM |
|---|---|---|---|---|
| **Human review before "memory"** | ✅ staged in `04-Archives/Memory-Review/`, nothing auto-promotes | ❌ nothing structured | ❌ auto-embedded, opaque | N/A — no agent pipeline |
| **Readable without special tooling** | ✅ plain markdown | ✅ but unstructured | ❌ needs the vendor's UI/API | ✅ |
| **Portable / no vendor lock-in** | ✅ your files, your git repo | ✅ | ❌ tied to the service | ✅ |
| **Built-in agent-usage analytics** | ✅ token usage, vault audit, agent performance — all in `Dashboard.md` | ❌ | Varies | ❌ |
| **Zero setup for a Hermes agent specifically** | ✅ one-paste install prompt | N/A | ❌ separate integration work | ❌ generic, no agent wiring |

Use a vector-DB memory service if you want the agent to auto-recall
semantically similar things with zero human-in-the-loop. Use this
template if you want to **see and approve** what your agent remembers,
in a format you already own.

## 💡 What You Solve With This Template

| Your Pain Point               | How This Template Fixes It                          | Verify in <2 min |
|-------------------------------|-----------------------------------------------------|------------------|
| 🔌 **AI agents can't access your knowledge** | MCP server connects Hermes Agent/Obsidian to LLMs | `python _System/Scripts/hermes_brain_mcp.py --test` -> all self-tests PASSED |
| 🧠 **Manual memory triage is slow** | `--review` mode lists candidates with full note preview | `python _System/Scripts/promote_memory.py --review` -> shows interactive prompt |
| 👁️ **Graph view is unusable noise** | Color-coded folders + size-by-note-relevance | Open vault -> Graph view shows Project/Area/Resource clusters |
| 💥 **Installers overwrite your profile** | Smart installers skip `02-Areas/User-Profile.md` if non-empty | Edit profile -> re-run installer -> profile unchanged |
| 📚 **Documentation is scattered** | Structured PARA vault + ADR/project/research templates | `tree -L 2` shows standardized folders |


## What's inside

```
04-Archives/Daily/YYYY/MM/DD/*.md   →   04-Archives/Memory-Review/*.md   →   Hermes native MEMORY.md / USER.md
     (raw session archive)                    (staged candidate                 (durable, injected every
                                            facts, human-reviewed)            turn — promoted by hand)
```

The vault is structured according to the **PARA Method** (Projects, Areas, Resources, Archives) with a dedicated `_System/` core:

- **`01-Projects/`** — Active projects with goals and deadlines, architectural decision records (`01-Projects/ADR/`), and an Obsidian Dataview database (`Projects.base`).
- **`02-Areas/`** — Long-term standards, human alignment parameters (`02-Areas/User-Profile.md`), installed skills catalog, team roster, and the 11-dimension [[02-Areas/Skills/Personality-Judgment-Framework|Personality Judgment Framework]].
- **`03-Resources/`** — Domain knowledge hubs ([[03-Resources/MOCs/Technology-Stack-MOC|Technology Stack]], [[03-Resources/MOCs/Cybersecurity-MOC|Cybersecurity]], [[03-Resources/MOCs/AI-ML-MOC|AI/ML]], [[03-Resources/MOCs/Agentic-Architecture-MOC|Agentic Architecture]]), technical research inquiries (`03-Resources/Research/`), and reference guides (`03-Resources/Guides/`).
- **`04-Archives/`** — Historical and completed items: [[04-Archives/Daily/Timeline|Daily Session Timeline]], [[04-Archives/Daily/Chat-Correlation|Chat Correlation]], 3-stage memory staging ([[04-Archives/Memory-Review/Memory-Board|Memory Kanban]]), and telemetry/audit reports (`04-Archives/Audit-Reports/`).
- **`_System/`** — Operational core: Reusable note templates (`_System/Templates/`), cross-platform automation scripts (`_System/Scripts/`), and visual architecture canvases (`_System/Canvases/Memory-Pipeline.canvas`).
- **`Dashboard.md` & `_System/Canvases/Dashboard-Beta.md`** — Live command centers providing immediate visibility into active projects, token telemetry, archiver health, recent sessions, and skill analytics.
- Preconfigured Obsidian plugins: **Dataview**, **Smart Connections**, **Local REST API**, **Kanban**, plus two bundled themes — **Tokyo Night** and **Nemoclaw**.

This repo ships as a **template only** — no personal data, chat history, or
API keys are included. See [SETUP.md](SETUP.md) for the full breakdown of
what was intentionally left out.

## Quick start

> 🌐 **Interactive Web Tour:** Explore the memory pipeline simulator, live architecture explorer, and MCP tool tester on the [Hermes Brain Showcase Website](https://mistrysiddh.github.io/hermes-brain-template/).

### 🚀 Option 1 — One-Line Terminal Install (Fastest, directly from GitHub)

Open your terminal and run the one-liner. It automatically clones or downloads the latest template directly from GitHub, sets up your vault, configures your Hermes CLI environment (`HERMES_VAULT_PATH`), and optionally registers the hourly session archiver:

**Linux / macOS / WSL:**
```bash
curl -fsSL https://raw.githubusercontent.com/mistrysiddh/hermes-brain-template/main/_System/Scripts/Installers/install.sh | bash
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/mistrysiddh/hermes-brain-template/main/_System/Scripts/Installers/install.ps1 | iex
```

*Non-interactive flags are supported: `--dest <path> --backend <ollama|python|skip> --test` (PowerShell: `-Dest <path> -Backend <ollama|python|skip> -Test`).*

---

### 📦 Option 2 — GitHub "Use this template" or Clone

If you want your own private/custom git repository:
1. Click the green **[Use this template](https://github.com/mistrysiddh/hermes-brain-template/generate)** button on GitHub to create your personal vault repository.
2. Clone your repository:
   ```bash
   git clone https://github.com/<your-username>/<your-vault-repo>.git
   cd <your-vault-repo>
   ```
3. Run the interactive installer from inside the cloned folder:
   - **Linux / macOS:**
     ```bash
     chmod +x _System/Scripts/Installers/install.sh
     ./_System/Scripts/Installers/install.sh
     ```
   - **Windows (PowerShell):**
     ```powershell
     powershell -ExecutionPolicy Bypass -File .\_System\Scripts\Installers\install.ps1
     ```

The installer guides you through destination selection, optional local embeddings (Ollama / sentence-transformers), and registering your vault with the Hermes CLI.

---

### 🤖 Option 3 — One Paste into Hermes Agent (Easiest for Hermes users)

If you already run a Hermes agent, skip cloning and manual scripting entirely: open
**[INSTALL_PROMPT.md](INSTALL_PROMPT.md)** and paste the master prompt straight into
your Hermes chat:

- **Prompt 1** — installs the vault only
- **Prompt 2** — sets up the hourly archiving cron job only (vault must already exist)
- **Prompt 3 (master)** — does both in one paste: install the vault, then set up the hourly cron job, no follow-up needed

---

### 🧪 Option 4 — Zero-Commitment Trial (Scratch Vault)

Not ready to install anything yet? Copy the template into a temporary scratch
directory and open it in Obsidian without touching your real config or
registering anything with Hermes:

**Linux / macOS:**
```bash
./_System/Scripts/Installers/try.sh
```

**Windows (PowerShell):**
```powershell
powershell -ExecutionPolicy Bypass -File .\_System\Scripts\Installers\try.ps1
```

Delete the scratch copy any time. Run Option 1 or 2 when you are ready to keep it for real.

---

### 🛠️ Option 5 — Full Manual Control

Prefer configuring everything by hand? Follow **[SETUP.md](SETUP.md)** step by step.

---

### 🌐 Option 6 — GitHub Codespaces (Zero-Local-Setup Trial)

No local install needed. Click the badge below to spin up a ready-to-run environment in your browser:

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://github.com/codespaces/new?hide_repo_select=true&ref=main&repo=1359420368)

Once the Codespace loads, run the scratch-vault trial:

```bash
./_System/Scripts/Installers/try.sh
```

This creates a temporary vault at `/tmp/hermes-brain-trial` that you can open in Obsidian (via the Obsidian URI scheme or by copying files out). When you're done, just delete the Codespace — no cleanup needed on your machine.

> **Tip:** Codespaces gives you 60 hours/month free on the GitHub Free plan — plenty for evaluating the template.

---

## Cross-platform scripts

| Purpose | Windows | Linux/macOS |
|---|---|---|
| Memory consolidation ("dream cycle") | `python _System\Scripts\consolidate_memory.py` | `python3 _System/Scripts/consolidate_memory.py` |
| Skill-to-Chat-Links regeneration | `python _System\Scripts\generate_skill_links.py` | `python3 _System/Scripts/generate_skill_links.py` |
| Trend digest — Ollama backend | `_System\Scripts\pipeline.ps1` | `_System/Scripts/pipeline.sh` |
| Trend digest — sentence-transformers backend | `_System\Scripts\New-TrendDigest.ps1` | `_System/Scripts/trend_digest.sh` |
| **Hourly session archiving + token tracking** | `python _System\Scripts\hourly_archive.py` | `python3 _System/Scripts/hourly_archive.py` |
| **Instant session archiving (manual trigger)** | `python _System\Scripts\archive_now.py` | `python3 _System/Scripts/archive_now.py` |
| **Session enrichment (add summaries)** | `python _System\Scripts\enrich_session.py` | `python3 _System/Scripts/enrich_session.py` |
| **Semantic search index (build/update/serve)** | `python _System\Scripts\semantic_search.py` | `python3 _System/Scripts/semantic_search.py` |
| **Session tagging & topic tracking** | `python _System\Scripts\session_tagger.py` | `python3 _System/Scripts/session_tagger.py` |
| **Future skill forecast** | `python _System\Scripts\skill_forecast.py` | `python3 _System/Scripts/skill_forecast.py` |
| **Vault integrity audit** | `python _System\Scripts\vault_audit.py` | `python3 _System/Scripts/vault_audit.py` |
| **Agent performance dashboard** | `python _System\Scripts\agent_performance.py` | `python3 _System/Scripts/agent_performance.py` |
| **Install / set up vault + cron** | `.\_System\Scripts\Installers\install.ps1` | `./_System/Scripts/Installers/install.sh` |
| **Uninstall / clean up vault** | `.\_System\Scripts\Installers\uninstall.ps1` | `./_System/Scripts/Installers/uninstall.sh` |
| **Update template in existing vault** | `.\_System\Scripts\Installers\update.ps1` | `./_System/Scripts/Installers/update.sh` |
| **Zero-commitment trial run (scratch vault)** | `.\_System\Scripts\Installers\try.ps1` | `./_System/Scripts/Installers/try.sh` |
| Seed sample/demo data (preview only, opt-in) | `python _System\Scripts\seed_sample_data.py .` | `python3 _System/Scripts/seed_sample_data.py .` |

## 🤖 Agent Skills

This repo ships with **32+ multi-harness agent skills** in `_System/Scripts/`. Each accepts `--vault <path>`, runs in `--dry-run` mode by default, and is stdlib-only with a built-in `--test` suite.

| Agent | File | Purpose |
|-------|------|---------|
| **self-critique** | `_System/Scripts/self_critique.py` | Vault health audit — broken wikilinks, missing frontmatter, module-level paths, hardcoded paths, secret exposure |
| **auto-remediate** | `_System/Scripts/auto_remediate.py` | Apply safe fixes from Self-Critique findings |
| **knowledge-synthesis** | `_System/Scripts/knowledge_synthesis.py` | BASB/ZK knowledge consolidation — atomic ideas, progressive summarization, MOCs, backlinks |
| **dream-cycle** | `_System/Scripts/dream_cycle.py` | Cognitive reflection — cross-session associations, drift detection, ADR drafting |
| **quiz** | `_System/Scripts/quiz.py` | Self-testing from vault notes — what is X?, complete the statement, true/false |
| **radar** | `_System/Scripts/radar.py` | Standing surveillance — RSS/Atom/JSON/arXiv sources → daily/weekly digest |
| **metrics** | `_System/Scripts/metrics.py` | Dated vault metrics — notes, links, sessions, tags, MOCs, stale |
| **converse-learn** | `_System/Scripts/converse_learn.py` | Conversation learning — extract learnings across 4 categories |
| **zknote** | `_System/Scripts/zknote.py` | Zettelkasten — fleeting notes, literature notes, MOC building |
| **position-mapping** | `_System/Scripts/position_mapping.py` | Position map — folder depth, parent MOC, link counts, orphan detection |
| **skill-pack** | `_System/Scripts/skill_pack/cli.py` | Skill packs for education — question users, self-evaluate, model routing, knowledge graph, dependency trees, adaptive practice, thinking fields (10 sub-modules, v1.53.0) |
| **paper-mapping** | `_System/Scripts/paper_mapping/cli.py` | Paper mapping — citations, cited-by, same-author works via OpenAlex + Inciteful.XYZ features (similarity, importance, literature connector, citation network, graph pruning, filters; 8 sub-modules, v1.54.0) |
| **smart-memory** | `_System/Scripts/smart_memory.py` | Smart memory & RAG — System-One control, multi-relational storage, RAG retrieval |
| **knowledge-management** | `_System/Scripts/knowledge_management.py` | Knowledge management — decision systems, rules, ontology, datasets, knowledge map |
| **borg** | `_System/Scripts/borg/cli.py` | Skill-pack digestion — artifact intake/TRUST/ART adapters, record schema ⟨M,R,C,P,T,N,X,E,D⟩, 7 kinds (Role, Skill, Orchestration, Trigger, Policy, Resource, Tool-binding), TRUST scanner, repo layout (§19.1). Phase 1 of skill-pack-digest v25.0. |
| **pm-best-practices** | `_System/Scripts/pm_best_practices.py` | Kent Beck — Tidy First, TDD loops, simple design, behavior slicing, ADR lifecycle |
| **pm-best-practices-fowler** | `_System/Scripts/pm_best_practices_fowler.py` | Martin Fowler — refactoring catalog, smell→refactor map, metrics, DI pack, ADR lifecycle |
| **pm-best-practices-martin** | `_System/Scripts/pm_best_practices_martin.py` | Robert C. Martin — Clean Code rules, SOLID, Clean Architecture layers, ADR lifecycle |
| **pm-best-practices-feathers** | `_System/Scripts/pm_best_practices_feathers.py` | Michael Feathers — characterization tests, seams & dependency breaking, legacy change algorithms |
| **pm-best-practices-freeman-pryce** | `_System/Scripts/pm_best_practices_freeman_pryce.py` | Freeman & Pryce — GOOS object design, outside-in TDD, iterative design |
| **pm-best-practices-farley** | `_System/Scripts/pm_best_practices_farley.py` | Dave Farley — delivery pipelines, automated acceptance gates, trunk-based development |
| **pm-best-practices-meyer** | `_System/Scripts/pm_best_practices_meyer.py` | Bertrand Meyer — Design by Contract, Command-Query Separation, Open/Closed Principle |
| **pm-best-practices-kerievsky** | `_System/Scripts/pm_best_practices_kerievsky.py` | Joshua Kerievsky — Strategic Refactoring / Refactoring to Patterns |
| **pm-best-practices-create-prd** | `_System/Scripts/pm_best_practices_create_prd.py` | PRD generator — eight-section product requirement document |
| **pm-best-practices-sprint-planning** | `_System/Scripts/pm_best_practices_sprint_planning.py` | Sprint planning — sprint goal, backlog selection, capacity planning |
| **pm-best-practices-user-stories** | `_System/Scripts/pm_best_practices_user_stories.py` | User stories — Three Cs + INVEST format |
| **pm-best-practices-product-strategy** | `_System/Scripts/pm_best_practices_product_strategy.py` | Product strategy — vision, value prop, business model, monetization |
| **pm-best-practices-opportunity-solution-tree** | `_System/Scripts/pm_best_practices_opportunity_solution_tree.py` | Opportunity solution tree — outcome → opportunities → solutions → experiments |
| **pm-best-practices-competitive-analysis** | `_System/Scripts/pm_best_practices_competitive_analysis.py` | Competitive analysis — SWOT, differentiation gap, market positioning |
| **pm-best-practices-retro** | `_System/Scripts/pm_best_practices_retro.py` | Sprint retrospective — went well, could improve, action items |
| **pm-best-practices-pre-mortem** | `_System/Scripts/pm_best_practices_pre_mortem.py` | Pre-mortem analysis — Tiger/Paper Tiger/Elephant classification |
| **pm-best-practices-market-sizing** | `_System/Scripts/pm_best_practices_market_sizing.py` | Market sizing — TAM, SAM, SOM, growth rate, key players |
| **pm-best-practices-market-segments** | `_System/Scripts/pm_best_practices_market_segments.py` | Market segmentation — segment name, description, size, needs, pain points |
| **pm-best-practices-ab-test-planner** | `_System/Scripts/pm_best_practices_ab_test_planner.py` | A/B test planner — hypothesis, variants, metrics, audience, sample size |
| **pm-best-practices-sentiment-analysis** | `_System/Scripts/pm_best_practices_sentiment_analysis.py` | Sentiment analysis — source, sentiment, score, themes, mentions |
| **pm-best-practices-user-segmentation** | `_System/Scripts/pm_best_practices_user_segmentation.py` | User segmentation — segment name, description, size, demographics |
| **pm-best-practices-brainstorm-ideas** | `_System/Scripts/pm_best_practices_brainstorm_ideas.py` | Idea generation — title, problem, audience, value prop, feasibility |
| **pm-best-practices-epic-progress-report** | `_System/Scripts/pm_best_practices_epic_progress_report.py` | Epic progress report — epic name, goal, features, completion %, blockers |
| **pm-best-practices-customer-journey-map** | `_System/Scripts/pm_best_practices_customer_journey_map.py` | Customer journey map — stages, touchpoints, pain points, opportunities |
| **pm-best-practices-memory-for-coding-sessions** | `_System/Scripts/pm_best_practices_memory_for_coding_sessions.py` | Session memory persistence across coding sessions |
| **pm-best-practices-user-personas** | `_System/Scripts/pm_best_practices_user_personas.py` | User personas — name, role, demographics, goals, pain points, quotes |
| **pm-best-practices-harshaneel** | `_System/Scripts/pm_best_practices_harshaneel.py` | Harshaneel — PM practices (pre-mortem, competitive analysis, retro) |
| **pm-best-practices-humanizer** | `_System/Scripts/pm_best_practices_humanizer.py` | Humanizer — prose "de-slop" / humanization |
| **pm-best-practices-slopmonster** | `_System/Scripts/pm_best_practices_slopmonster.py` | Slopmonster — CI gate for AI-generated slop detection |
| **pm-best-practices-ste80** | `_System/Scripts/pm_best_practices_ste80.py` | STE80 — PM practices |
| **pm-best-practices-subagent-delegation** | `_System/Scripts/pm_best_practices_subagent_delegation.py` | Subagent delegation — role, context handoff, verification, status; sub-call / cost / depth caps with a `check` gate (records and gates only, spawns nothing) |
| **pm-best-practices-multimodal-intake** | `_System/Scripts/pm_best_practices_multimodal_intake.py` | Multimodal intake — optional OCR / ASR / vision handoff, with an OpenAI-compatible endpoint adapter (vLLM, SGLang, Ollama, llama.cpp) |
| **pm-best-practices-flow-metrics-interpreter** | `_System/Scripts/pm_best_practices_flow_metrics_interpreter.py` | Flow metrics interpretation — cycle time, lead time, throughput, WIP, flow efficiency |
| **pm-best-practices-martin-review** | `_System/Scripts/pm_best_practices_martin_review.py` | Robert C. Martin code review — SOLID review candidates and import-graph layering (cycles, instability); read-only heuristics |
| **pm-best-practices-metz** | `_System/Scripts/pm_best_practices_metz.py` | Sandi Metz — size rules (class ≤100 lines, method ≤5, ≤4 params) and duplication grouping with the rule of three |
| **pm-best-practices-vernon-young** | `_System/Scripts/pm_best_practices_vernon_young.py` | Vernon & Young — DDD and event-sourcing review: event/command naming, immutability, state outside handlers, bounded-context imports |
| **pm-best-practices-tune** | `_System/Scripts/pm_best_practices_tune.py` | Nick Tune — core-domain prioritization: human-rated subdomains ranked, challenged by git churn × complexity hotspots |
| **pm-best-practices-approval** | `_System/Scripts/pm_best_practices_approval.py` | Bache & Falco — approval / golden-master testing: scrubbers, flaky-output refusal, secret guard, human-approved diffs |
| **pm-best-practices-seemann** | `_System/Scripts/pm_best_practices_seemann.py` | Mark Seemann — cognitive load (complexity, length, width) and DI composition (over-injection, service locator, control freak) |
| **pm-best-practices-wlaschin** | `_System/Scripts/pm_best_practices_wlaschin.py` | Scott Wlaschin — error-handling shape, annotation coverage, boolean/Optional state clusters; conventions lint, not compile-time checking |
| **pm-best-practices-belshee** | `_System/Scripts/pm_best_practices_belshee.py` | Arlo Belshee — naming quality, extract/inline proposals, rename-plan checklist; detect and propose only, never edits source |
| **pm-best-practices-hill** | `_System/Scripts/pm_best_practices_hill.py` | GeePaw Hill — micro-commit sizing and slicing proposals for uncommitted work; read-only git analysis |

Each skill is also available as a GitHub Agent in `.github/agents/` — reference them as `@hermes-brain <skill-name>`.

## Requirements

- [Obsidian](https://obsidian.md) (free)
- A [Hermes Agent](https://hermes-agent.nousresearch.com/docs) install (or [OpenClaw](https://github.com/openclaw/openclaw)), if you want the automated session-archive/memory pipeline
- Optional, for the trend-digest scripts: [Ollama](https://ollama.com) *or* Python 3 with `sentence-transformers`

## FAQ

**Do I need to run a local LLM (Ollama, etc.)?**
No. The core vault, session archiver, and memory-review pipeline work with any Hermes agent — no local models required. The optional *trend-digest* scripts (`pipeline.sh`, `trend_digest.py`, etc.) are the only parts that need Ollama or `sentence-transformers` for embeddings.

**Is my data private?**
Yes. Everything lives in your local vault (or your private fork of this template). No data is sent to this repo or any external service unless *you* configure it to (e.g., enabling the Local REST API plugin and exposing it).

**Can I use this without Hermes / OpenClaw?**
Absolutely. The vault structure, templates, Dataview queries, Kanban boards, and scripts are all usable as a standalone Obsidian "second brain" template. The Hermes-specific automation (hourly archiving, `INSTALL_PROMPT.md`) simply won't run without a Hermes agent.

**What's the difference between the "Use this template" button and the one-line install?**
- **Use this template** → creates *your own private repo* on GitHub with full history. Best if you want to version-control your personal vault.
- **One-line install** (`curl ... | bash`) → downloads the latest template directly to your machine, no GitHub account needed. Best for quick local setup.

**Why are `Daily/`, `Memory-Review/`, and `.smart-env/` git-ignored?**
They contain your *personal* session data, API keys, and plugin state. The template only ships the *structure* (folders, templates, scripts). See `SETUP.md` for the full list of intentionally excluded paths.

**How do I update the template after I've installed it?**
Run the update script from inside your vault:
```bash
./_System/Scripts/Installers/update.sh     # Linux/macOS
.\\_System\\Scripts\\Installers\\update.ps1   # Windows
```
This pulls the latest template files (scripts, templates, configs) without touching your personal data in `Daily/`, `Memory-Review/`, etc.

**Where do I ask questions or request features?**
Open a [Discussion](https://github.com/mistrysiddh/hermes-brain-template/discussions) — there's a welcome post to get started. Bugs and PRs go in Issues.

## Security notes

- **Never** commit real vault content back into this template repo — `Daily/`,
  `Memory-Review/*` (except `TEMPLATE.md`), `Research/*` (except `README.md`),
  `.smart-env/`, and all `.obsidian/plugins/*/data.json` files are already
  git-ignored for exactly this reason.
- The Local REST API plugin generates its own API key on first enable —
  store it via your Hermes agent's protected env (`hermes config set
  env.OBSIDIAN_REST_API_KEY "..."`), never as a plaintext note in the vault.
- Run only **one** session-archiving cron job per vault — concurrent writers
  to `Daily/manifest.jsonl` will race and corrupt the index.

## 🔍 ECC Vault Self-Critique — 0 Findings

The vault passes its own self-audit with **0 findings**. Run the check anytime:

```bash
python _System/Scripts/self_critique.py --vault . --dry-run all
```

The self-critique scanner checks for: broken wikilinks, missing frontmatter, hardcoded vault paths, secret exposure, and orphaned canvases. All scripts are stdlib-only with built-in `--test` suites.

## Vault Structure

Here is the organized folder structure of the Hermes Brain template:

```
├── 01-Projects/
│   ├── ADR/
│   │   └── README.md
│   ├── Hermes-Agent-Vault-Setup.md
│   ├── Projects.base
│   └── README.md
├── 02-Areas/
│   ├── README.md
│   ├── Skills/
│   │   ├── Installed-Skills-Index.md
│   │   ├── Lessons-Learned/
│   │   │   └── README.md
│   │   └── Personality-Judgment-Framework.md
│   ├── Team-Profiles-Index.md
│   └── User-Profile.md
├── 03-Resources/
│   ├── README.md
│   ├── Guides/
│   │   ├── Dataview-Query-Library.md
│   │   └── Kanban-Usage.md
│   ├── MOCs/
│   │   ├── AI-ML-MOC.md
│   │   ├── Agentic-Architecture-MOC.md
│   │   ├── Cybersecurity-MOC.md
│   │   └── Technology-Stack-MOC.md
│   └── Research/
│       └── README.md
├── 04-Archives/
│   ├── README.md
│   ├── Daily/
│   │   ├── .gitkeep
│   │   ├── Chat-Correlation.md
│   │   ├── README.md
│   │   └── Timeline.md
│   ├── Memory-Review/
│   │   ├── HERMES-PREAMBLE.md
│   │   ├── Memory-Board.md
│   │   └── TEMPLATE.md
│   └── README.md
├── _System/
│   ├── README.md
│   ├── Canvases/
│   │   ├── Dashboard-Beta.md
│   │   ├── Memory-Pipeline.canvas
│   │   └── Personality-Judgment-Canvas.canvas
│   ├── Scripts/
│   │   ├── Installers/
│   │   │   ├── install.ps1
│   │   │   ├── install.sh
│   │   │   ├── try.ps1
│   │   │   ├── try.sh
│   │   │   ├── uninstall.ps1
│   │   │   ├── uninstall.sh
│   │   │   ├── update.ps1
│   │   │   └── update.sh
│   │   ├── agent_performance.py
│   │   ├── archive_now.ps1
│   │   ├── archive_now.py
│   │   ├── build_fixture_vault.py
│   │   ├── consolidate_memory.py
│   │   ├── dream_cycle.py
│   │   ├── enrich_session.ps1
│   │   ├── enrich_session.py
│   │   ├── generate_skill_links.py
│   │   ├── hourly_archive.py
│   │   ├── New-TrendDigest.ps1
│   │   ├── pipeline.ps1
│   │   ├── pipeline.sh
│   │   ├── pull_supermemory.py
│   │   ├── seed_sample_data.py
│   │   ├── semantic_search.py
│   │   ├── session_tagger.py
│   │   ├── skill_forecast.py
│   │   ├── sync_to_hermes.py
│   │   ├── tag_skill_map.json
│   │   ├── trend_digest.py
│   │   └── trend_digest.sh
│   ├── Templates/
│   │   ├── Architecture-Decision-Record.md
│   │   ├── Daily-Review.md
│   │   ├── Lesson-Learned.md
│   │   ├── Personality-Judgment-Analysis.md
│   │   ├── Personality-Judgment-Dashboard.md
│   │   ├── Project.md
│   │   └── Research-Note.md
├── assets/
│   ├── graph-view-screenshot.png
│   └── install-demo.png
├── docs/
│   ├── LICENSE
│   └── CHANGELOG.md
├── .gitignore
├── Dashboard.md
├── INSTALL_PROMPT.md
├── MOC.md
├── README.md
├── SETUP.md
└── Welcome.md
```

**Structure Explanation:**
- **01-Projects/** — Active projects with goals and deadlines
- **02-Areas/** — Long-term standards, skills, and user profile
- **03-Resources/** — Domain knowledge (MOCs, research, guides)
- **04-Archives/** — Historical items (daily sessions, memory review)
- **_System/** — Operational core (templates, scripts, canvases)

This PARA-based structure keeps everything organized and discoverable.

## 💖 Support & Sponsor

If you find Hermes Brain useful for your agent workflows and personal knowledge management, consider supporting its maintenance and continued development:

[![GitHub Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-ea4aaa?logo=github-sponsors&logoColor=white)](https://github.com/sponsors/mistrysiddh)

- **GitHub Sponsors:** [sponsor @mistrysiddh](https://github.com/sponsors/mistrysiddh)
- ⭐ **Star this repository:** Helping more builders and AI researchers find the project!


## ✅ Trust Through Verification

Every claim in this README is **verifiable by you** in <5 minutes:

| Claim                          | How You Verify It                                                                 |
|--------------------------------|---------------------------------------------------------------------------------|
| "MCP server exposes the vault to agents" | `python _System/Scripts/hermes_brain_mcp.py --test` → all self-tests PASSED |
| "--review mode shows full notes" | `python _System/Scripts/promote_memory.py --review` → select candidate → see `note_content` output |
| "Installers preserve profiles" | 1. Edit `02-Areas/User-Profile.md` 2. Re-run installer 3. `git diff` shows no changes |
| "Install is healthy" | `./_System/Scripts/Installers/verify_install.sh` (Windows: `verify_install.ps1`) → all checks pass |
| "Graph view uses color-coding" | Open vault → Graph view → note colors match folder colors in file explorer      |
| "Zero personal data in template" | `grep -r "mistrysiddh\|100\.93\.0\.4\|@hermes-brain-general" .` → returns only docs/links |

**You run these checks → you trust the template.**

## License

MIT — see [LICENSE](LICENSE). Use, fork, and adapt freely.


## Contributing

Issues and PRs welcome — especially more platform-specific install fixes,
additional Obsidian plugin recipes, or extra automation scripts.
[Discussions](https://github.com/mistrysiddh/hermes-brain-template/discussions)
are enabled if you'd rather ask a question first — start with the
[welcome post](https://github.com/mistrysiddh/hermes-brain-template/discussions/1).
See [CODE_OF_CONDUCT.md](docs/CODE_OF_CONDUCT.md) for community guidelines.

## 🤝 Contributors

| Contributor | GitHub | Contribution |
|-------------|--------|--------------|
| Siddh Mistry | [@mistrysiddh](https://github.com/mistrysiddh) | Creator & maintainer — Hermes Brain template, scripts, docs, website |
| TomLucidor | [@TomLucidor](https://github.com/TomLucidor) | Feature proposals: multi-harness agent skills, smart auto-remediation, structured deep research, wisdom digestion (Satori), version control & synthesis tracking (via GitHub issue #11) |
