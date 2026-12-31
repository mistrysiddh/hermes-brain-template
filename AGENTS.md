---
title: Agents
created: 2026-11-03
type: stub
status: auto-remediated
tags: [stub]
---

# Hermes Brain Agent Skills

This repository contains **32+ multi-harness agent skills** for the Hermes Brain Obsidian vault template. Each skill is available as a standalone Python script in `_System/Scripts/`. Each accepts `--vault <path>` and runs in `--dry-run` mode by default. Use `--apply` to apply changes.

## Editing Rules (read before touching any script)

**Patch, don't rewrite.** On 2026-11-26 an automated full-file rewrite pass silently broke 55+ scripts in `_System/Scripts/` — string literals got wrongly wrapped in `os.path.join()`, argparse lines were duplicated, a test docstring was overwritten, and some `--vault` flags stopped taking effect because `VAULT` references went undefined. None of this showed up until a manual repair pass caught it (commit `7dc1fe4`). Lesson: **use targeted patches (find-and-replace on exact strings) instead of regenerating a whole file**, especially for scripts following the shared `pm_best_practices_*.py` dataclass + `_ensure_dirs()` + `--vault`/`--dry-run`/`--apply`/`--test` pattern — a full rewrite loses the parts you didn't mean to touch.

**Verify before you call it done.** Every skill script ships a `--test` self-test suite. Before committing any change to a script (not just new ones), run:

```
python _System/Scripts/<script>.py --vault . --test
```

If it doesn't exit 0, the change isn't done — fix it before committing, not after.

**Build order for new skills:** write the script → run `--test` → run `--dry-run` on a real subcommand to sanity-check output → clean up any generated JSON artifacts under `02-Areas/Skills/<skill_name>/` left behind by the test run → then commit.

## Agent Skills

| Agent | File | Purpose |
|-------|------|---------|
| **self-critique** | `_System/Scripts/self_critique.py` | Vault health audit — broken wikilinks, missing frontmatter, module-level paths, hardcoded paths, secret exposure |
| **auto-remediate** | `_System/Scripts/auto_remediate.py` | Apply safe fixes from Self-Critique findings (missing `--vault`, missing frontmatter, broken links) |
| **knowledge-synthesis** | `_System/Scripts/knowledge_synthesis.py` | BASB/ZK knowledge consolidation — atomic ideas, progressive summarization, MOCs, backlinks |
| **dream-cycle** | `_System/Scripts/dream_cycle.py` | Cognitive reflection — cross-session associations, drift detection, ADR drafting, memory staging |
| **quiz** | `_System/Scripts/quiz.py` | Self-testing from vault notes — what is X?, complete the statement, true/false |
| **radar** | `_System/Scripts/radar.py` | Standing surveillance on sources (blogs, news, papers) → daily/weekly digest |
| **metrics** | `_System/Scripts/metrics.py` | Dated vault metrics snapshot — notes, links, sessions, tags, MOCs, stale |
| **converse-learn** | `_System/Scripts/converse_learn.py` | Conversation learning — extract learnings from sessions across 4 categories |
| **zknote** | `_System/Scripts/zknote.py` | Zettelkasten — fleeting notes, literature notes, MOC building, note splitting, network maintenance ||
| **position-mapping** | `_System/Scripts/position_mapping.py` | Position map — folder depth, parent MOC, link counts, orphan detection, position scoring ||
|| **skill-pack** | `_System/Scripts/skill_pack/cli.py` | Skill packs for education — question users, self-evaluate answers, route tasks by model complexity, knowledge graph, dependency trees, adaptive practice, thinking fields (10 sub-modules, v1.53.0) ||
|| **paper-mapping** | `_System/Scripts/paper_mapping/cli.py` | Paper mapping — related papers, citations, cited-by, same-author works via OpenAlex API + Inciteful.XYZ features (similarity, importance, literature connector, citation network, graph pruning, filters; 8 sub-modules, v1.54.0) ||
| **smart-memory** | `_System/Scripts/smart_memory.py` | Smart memory & RAG — System-One control, multi-relational storage, RAG retrieval, model routing ||
| **knowledge-management** | `_System/Scripts/knowledge_management.py` | Knowledge management — decision systems, rules, ontology, datasets, knowledge map ||
| **borg** | `_System/Scripts/borg/cli.py` | Skill-pack digestion — artifact intake/TRUST/ART adapters, record schema ⟨M,R,C,P,T,N,X,E,D⟩, 7 kinds, TRUST scanner, repo layout (§19.1). Phase 1 of v25.0 operating reference. ||
| **verify-pm-skills** | `_System/Scripts/verify_pm_skills.py` | Pre-commit verification sweep — runs `--test` across every `pm_best_practices_*.py` skill, reports pass/fail, exits non-zero on any failure |
| **kerievsky** | `_System/Scripts/pm_best_practices_kerievsky.py` | Joshua Kerievsky — Strategic Refactoring / Refactoring to Patterns (strategic-refactor, pattern-directed-refactor, continuous-design, adr, stats) |
| **create-prd** | `_System/Scripts/pm_best_practices_create_prd.py` | PRD generator — eight-section product requirement document (create-prd, adr, stats) |
| **sprint-planning** | `_System/Scripts/pm_best_practices_sprint_planning.py` | Sprint planning — sprint goal, backlog selection, capacity planning (sprint-plan, adr, stats) |
| **user-stories** | `_System/Scripts/pm_best_practices_user_stories.py` | User stories — Three Cs + INVEST format (user-stories, adr, stats) |
| **product-strategy** | `_System/Scripts/pm_best_practices_product_strategy.py` | Product strategy — vision, value prop, business model, monetization, pricing, SWOT, PESTLE (product-strategy, adr, stats) |
| **opportunity-solution-tree** | `_System/Scripts/pm_best_practices_opportunity_solution_tree.py` | Opportunity solution tree — outcome → opportunities → solutions → experiments tree (opportunity-solution-tree, adr, stats) |
| **competitive-analysis** | `_System/Scripts/pm_best_practices_competitive_analysis.py` | Competitive analysis — SWOT, differentiation gap, market positioning (competitive-analysis, adr, stats) |
| **retro** | `_System/Scripts/pm_best_practices_retro.py` | Sprint retrospective — went well, could improve, action items, team health (retro, adr, stats) |
| **pre-mortem** | `_System/Scripts/pm_best_practices_pre_mortem.py` | Pre-mortem analysis — Tiger/Paper Tiger/Elephant classification, mitigation planning (pre-mortem, adr, stats) |
| **market-sizing** | `_System/Scripts/pm_best_practices_market_sizing.py` | Market sizing — TAM, SAM, SOM, growth rate, key players (market-sizing, adr, stats) |
| **market-segments** | `_System/Scripts/pm_best_practices_market_segments.py` | Market segmentation — segment name, description, size, characteristics, needs, pain points, behavior patterns, channel preferences (market-segments, adr, stats) |
| **epic-progress-report** | `_System/Scripts/pm_best_practices_epic_progress_report.py` | Epic progress report — epic name, goal, features, completion %, blockers, milestones, status (epic-progress-report, adr, stats) |
| **subagent-delegation** | `_System/Scripts/pm_best_practices_subagent_delegation.py` | Subagent delegation — delegation name, task, delegate role, context summary/limit, handoff mechanism, verification method, status, and optional caps on sub-calls, spend (USD) and recursion depth, with a `usage` tracker and a `check` gate that exits non-zero when one more sub-call isn't allowed (subagent-delegation, usage, check, adr, stats) |
| **ab-test-planner** | `_System/Scripts/pm_best_practices_ab_test_planner.py` | A/B test planner — test name, hypothesis, variants, metrics, audience, sample size, duration, status (ab-test-planner, adr, stats) |
| **sentiment-analysis** | `_System/Scripts/pm_best_practices_sentiment_analysis.py` | Sentiment analysis — source name, source type, sentiment, sentiment score, key themes, mentions, sample size (sentiment-analysis, adr, stats) |
| **user-segmentation** | `_System/Scripts/pm_best_practices_user_segmentation.py` | User segmentation — segment name, description, size, demographics, behaviors, needs, pain points, goals, channel preferences (user-segmentation, adr, stats) |
| **brainstorm-ideas** | `_System/Scripts/pm_best_practices_brainstorm_ideas.py` | Idea generation — title, problem, audience, value prop, feasibility, impact, confidence (brainstorm-ideas, adr, stats) |
| **user-personas** | `_System/Scripts/pm_best_practices_user_personas.py` | User personas — name, role, demographics, goals, pain points, behaviors, motivations, quotes (user-personas, adr, stats) |
| **memory-for-coding-sessions** | `_System/Scripts/pm_best_practices_memory_for_coding_sessions.py` | Memory for coding sessions — session memory persistence across coding sessions (memory-for-coding-sessions, adr, stats) |
| **multimodal-intake** | `_System/Scripts/pm_best_practices_multimodal_intake.py` | Optional multimodal intake — OCR (tesseract) / ASR (whisper) via external CLIs, or any OpenAI-compatible server (vLLM, SGLang, Ollama, llama.cpp) via `--endpoint`/`--endpoint-model`; `--apply` to execute, engine verified (`--help` probe / `GET /models`), raw response kept for auditing; vision = handoff record for the agent's vision toolset (multimodal-intake, adr, stats) |
| **martin-review** | `_System/Scripts/pm_best_practices_martin_review.py` | Robert C. Martin code review — SOLID review candidates (SRP/OCP/LSP/ISP) and import-graph layering (cycles, instability, Stable Dependencies); read-only heuristics, complements the `martin` catalogue (solid-review, layering, adr, stats) |
| **metz** | `_System/Scripts/pm_best_practices_metz.py` | Sandi Metz — size rules (class ≤100 lines, method ≤5, ≤4 params) and duplication grouping with the rule of three; read-only, candidates not failures (rules, duplication, adr, stats) |
| **vernon-young** | `_System/Scripts/pm_best_practices_vernon_young.py` | Vernon & Young DDD / event sourcing — event and command naming, event immutability, state changed outside handlers, cross-aggregate references, bounded-context imports; read-only heuristics (events, aggregates, contexts, adr, stats) |
| **tune** | `_System/Scripts/pm_best_practices_tune.py` | Nick Tune core-domain prioritization — human-rated subdomains (differentiation × complexity) classified and ranked, plus git churn × complexity hotspot evidence that challenges the ratings (chart, hotspots, prioritize, adr, stats) |
| **approval** | `_System/Scripts/pm_best_practices_approval.py` | Bache & Falco approval / golden-master testing — capture file or command output, scrub volatile data, refuse flaky or secret-bearing snapshots, human-approved diffs (capture, combos, verify, approve, list, scrubbers) |
| **seemann** | `_System/Scripts/pm_best_practices_seemann.py` | Mark Seemann cognitive load and DI composition — complexity/length/width limits, constructor over-injection, service locator, control freak; review candidates only (cognitive, di, adr, stats) |
| **wlaschin** | `_System/Scripts/pm_best_practices_wlaschin.py` | Scott Wlaschin error and type conventions — swallowed/bare exceptions, error-as-None, mixed returns, annotation coverage, Any, boolean-flag and Optional clusters; lint of conventions, not compile-time type checking (errors, types, states, adr, stats) |
| **belshee** | `_System/Scripts/pm_best_practices_belshee.py` | Arlo Belshee naming — placeholder, generic, short, numbered and misleading names, extract-method and inline-variable proposals, rename-plan checklist, and a read-only linter for Arlo's Commit Notation (adoption, risk mix, format and size-rule candidates; cannot verify risk claims); detect and propose only, never edits source or history (names, proposals, rename-plan, commits, adr, stats) |
| **hill** | `_System/Scripts/pm_best_practices_hill.py` | GeePaw Hill micro-commits — commit size against limits, proposed slicing of uncommitted work (test grouped with source), same-day commit gaps; read-only git analysis, never stages or commits (commits, slice, cadence, adr, stats) |
| **farley** | `_System/Scripts/pm_best_practices_farley.py` | Dave Farley continuous delivery — a reference catalogue and record-keeper (delivery pipeline, acceptance gates, trunk-based practices) that does not read code; the `dora` subcommand is a read-only git analyser of deployment frequency and lead time from tags, where a tag is only a proxy for a deployment (delivery-pipeline, acceptance-gate, trunk-based, dora, adr, stats) |
| **customer-journey-map** | `_System/Scripts/pm_best_practices_customer_journey_map.py` | Customer journey map — stages, touchpoints, pain points, opportunities (journey-map, adr, stats) |

## Sub-Skill Hierarchies (v1.37–v1.44)

| Sub-Skill | File | Purpose |
|-----------|------|---------|
| **system-one** | `_System/Scripts/system_one.py` | Fast automatic agent decision support — inner monologue, four-voice council, confidence calibration, agency layer, knowledge graph, tool capture, dream cycle |
| **readability** | `_System/Scripts/readability.py` | Human readability grading — Coleman-Liau, Dale-Chall, FORCAST, PMOSE/IKIRSCH, Chinese reference |
| **social-science/humanizer** | `_System/Scripts/social_science/humanizer.py` | Prose routing, writing pattern diagnosis, sectional chunking, Turnitin mitigation, research integrity |
| **social-science/paperwork** | `_System/Scripts/social_science/paperwork.py` | Academic paper processing, citation management, bibliography formatting, paper metadata |
| **social-science/research-corpus** | `_System/Scripts/social_science/research_corpus.py` | Research source aggregation, corpus index building, reading progress tracking |
| **social-science/skill-table** | `_System/Scripts/social_science/skill_table.py` | Coherent table-of-skills merging humanizer, paperwork, research_corpus + external sources |
| **sota/profile** | `_System/Scripts/sota/profile.py` | Build repo capability profile from evidence |
| **sota/comparators** | `_System/Scripts/sota/comparators.py` | Fetch + classify comparator repos from GitHub API |
| **sota/matrix** | `_System/Scripts/sota/matrix.py` | Capability matrix + gap ranking (table-stakes vs edge) |
| **sota/report** | `_System/Scripts/sota/report.py` | Markdown report + artifact persistence for SOTA scan |
| **metrics/notes** | `_System/Scripts/metrics/notes.py` | Note-level metrics (counts, by-dir, recent, sizes) |
| **metrics/links** | `_System/Scripts/metrics/links.py` | Wikilink metrics (total, unique, broken, density) |
| **metrics/sessions** | `_System/Scripts/metrics/sessions.py` | Session metrics from Daily/ archives |
| **metrics/tags** | `_System/Scripts/metrics/tags.py` | Tag frequency distribution |
| **metrics/mocs** | `_System/Scripts/metrics/mocs.py` | MOC health (healthy vs orphaned) |
| **metrics/snapshot** | `_System/Scripts/metrics/snapshot.py` | Orchestrated dated snapshot with markdown render |
| **converse-learn/memory** | `_System/Scripts/converse_learn/memory.py` | Extract durable facts/preferences from conversations |
| **converse-learn/lesson** | `_System/Scripts/converse_learn/lesson.py` | Extract mistakes/anti-patterns from conversations |
| **converse-learn/skill** | `_System/Scripts/converse_learn/skill.py` | Extract reusable workflows from conversations |
| **converse-learn/project-doc** | `_System/Scripts/converse_learn/project_doc.py` | Extract build commands/conventions from conversations |
| **converse-learn/orchestrator** | `_System/Scripts/converse_learn/orchestrator.py` | 5-pass scan/generate/dedup/confirm/execute workflow |
| **subagents/ingestor** | `_System/Scripts/subagents/ingestor.py` | Ingest raw/ notes into vault |
| **subagents/linker** | `_System/Scripts/subagents/linker.py` | Find missing connections between notes |
| **subagents/reviewer** | `_System/Scripts/subagents/reviewer.py` | Read-only vault audit |
| **subagents/researcher** | `_System/Scripts/subagents/researcher.py` | On-demand deep research |
| **subagents/graph-analyst** | `_System/Scripts/subagents/graph_analyst.py` | Monthly navigation analysis |
| **subagents/curator** | `_System/Scripts/subagents/curator.py` | Quarterly prune/archive review |

## Using Agents

Each agent accepts `--vault <path>` and runs in `--dry-run` mode by default. Use `--apply` to apply changes.

```
python _System/Scripts/self_critique.py --vault /path/to/vault all
python _System/Scripts/auto_remediate.py --vault /path/to/vault apply
python _System/Scripts/system_one.py --vault <path> --apply monologue --days 7
python _System/Scripts/system_one.py --vault . --apply council --question "should we X?"
python _System/Scripts/system_one.py --vault . --apply providers list
python _System/Scripts/system_one.py --vault . --apply system-one research
python _System/Scripts/readability.py --vault <path> scan --days 30
python _System/Scripts/social_science/skill_table.py --vault <path> scan --days 30
python _System/Scripts/metrics/snapshot.py --vault <path> snapshot --days 30 --apply
python _System/Scripts/sota/report.py --vault <path> scan --domain agent-brain-vault --apply --save
python _System/Scripts/subagents/ingestor.py --vault /path/to/vault
python _System/Scripts/converse_learn/orchestrator.py --vault <path> scan --days 14
python _System/Scripts/position_mapping.py --vault /path/to/vault
python _System/Scripts/position_mapping.py --vault /path/to/vault --apply
PYTHONPATH=_System/Scripts python -m skill_pack.cli --vault /path/to/vault --topic "<topic>"
PYTHONPATH=_System/Scripts python -m skill_pack.cli --vault <path> --self-eval --answer "<answer>"
PYTHONPATH=_System/Scripts python -m paper_mapping.cli --vault /path/to/vault --query "<paper title or DOI>"
PYTHONPATH=_System/Scripts python -m paper_mapping.cli --vault <path> --apply --query "<paper title or DOI>" --per-page 20
python _System/Scripts/smart_memory.py --vault <path> add --content "..." --rel-type semantic --confidence 0.9
python _System/Scripts/smart_memory.py --vault <path> retrieve --query "..." --rel-types semantic --top-k 5
python _System/Scripts/smart_memory.py --vault <path> rag --query "..." --top-k 5
python _System/Scripts/smart_memory.py --vault <path> route --complexity 0.8
python _System/Scripts/knowledge_management.py --vault <path> ds-add-decision --case "..." --conclusion "..." --basis "..." --computation "..." --boundary "..."
python _System/Scripts/knowledge_management.py --vault <path> kb-add-article --title "..." --content "..." --author "..." --tags "tag1,tag2"
python _System/Scripts/knowledge_management.py --vault <path> rule-add --name "..." --condition "..." --action "..." --priority 1
python _System/Scripts/knowledge_management.py --vault <path> ontology-add-object --id "obj_1" --type "Person" --properties '{"name": "Alice"}'
python _System/Scripts/knowledge_management.py --vault <path> dataset-register --name "customer_data" --columns '["id","name","email"]' --keys '["id"]'
python _System/Scripts/knowledge_management.py --vault <path> knowledge-map
python _System/Scripts/verify_pm_skills.py --vault <path>
```

## GitHub Agents

All skills are also available as GitHub Agents in `.github/agents/`. Reference them in chat as `@hermes-brain <skill-name>`.

---

Built for the Hermes Brain template — multi-agent persistent memory vault for AI agents.
