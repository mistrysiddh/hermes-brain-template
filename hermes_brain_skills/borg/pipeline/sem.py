"""Borg SEM: semantic search and routing (digest section 14, Pass B).

Issue #32. Section 14 covers the 7 index layers, the query pipeline (rewrite →
keyword/dense/graph search in parallel → combine → filter → closure → rerank →
return), 14 first-class queries, and 5 evaluation groups (retrieval, routing,
safety routing, transfer routing, lateral search). This module holds them as data
and adds the checks that follow: describing an index layer, stepping through the
query pipeline, validating a first-class query, and scoring an evaluation.

Stdlib only, deterministic, no network. It classifies and scores; it does not index
anything, run any search, or route any query.

Honest limits:
  - The index layers describe contents, not implementation; whether a real system
    uses dense vectors or keyword search is outside this module.
  - The query pipeline lists steps, not an algorithm; combining rankings and
    reranking are the caller's responsibility.
  - Evaluation measures are listed, not computed; scoring requires real retrieval
    and routing data.

Usage:
    python -m hermes_brain_skills.borg.pipeline.sem --test
    python -m hermes_brain_skills.borg.pipeline.sem --layer Identity
    python -m hermes_brain_skills.borg.pipeline.sem --pipeline-step 3
    python -m hermes_brain_skills.borg.pipeline.sem --query "Find a Skill for intent X."
    python -m hermes_brain_skills.borg.pipeline.sem --evaluation Retrieval
"""
from __future__ import annotations

import argparse
import sys

# 14.1 -------------------------------------------------------------------------
INDEX_LAYERS = (
    ("Identity", "Preferred and alternate labels, old IDs, redirects; keyword retrieval"),
    ("Semantics", "Per-field dense vectors for intent, activation, procedure, cues, failures and examples; generated “questions this answers”"),
    ("Graph", "Typed relations such as `requires`, `conflicts-with`, `analogous-to`; graph proximity"),
    ("Operational", "Status, trust, evidence, owner, reception, freshness"),
    ("Execution / decision", "Side-effect class, reversibility, blast radius, CONC verdict, cost, decision card"),
    ("Model fit", "Target models, envelopes, DTR/ETR, Gap profile, variants"),
    ("Advice", "Disposition, severity, LVT, anti-pattern hits"),
)


def index_layer(name):
    """The digest's contents for an index layer."""
    mapping = {name: desc for name, desc in INDEX_LAYERS}
    if name not in mapping:
        raise ValueError("unknown index layer %r" % (name,))
    return {"layer": name, "contents": mapping[name]}


def all_index_layers():
    return [name for name, _ in INDEX_LAYERS]


# 14.2 -------------------------------------------------------------------------
QUERY_PIPELINE = (
    "Rewrite query",
    "Run keyword, dense and graph search in parallel",
    "Combine rankings",
    "Filter by kind, status, trust, evidence, reversibility, concurrency verdict, model envelope and advice disposition",
    "Add prerequisite closure and graph proximity",
    "Rerank",
    "Return metadata and decision summary first, then details on demand",
)


def pipeline_step(n):
    """The digest's step n (1 to 7) of the query pipeline."""
    if not 1 <= n <= 7:
        raise ValueError("pipeline step must be 1 to 7")
    return QUERY_PIPELINE[n - 1]


def all_pipeline_steps():
    return list(range(1, 8))


def pipeline_filters():
    """The digest's filter dimensions: kind, status, trust, evidence, reversibility,
    concurrency verdict, model envelope, advice disposition."""
    return (
        "kind", "status", "trust", "evidence", "reversibility",
        "concurrency verdict", "model envelope", "advice disposition",
    )


# 14.3 -------------------------------------------------------------------------
FIRST_CLASS_QUERIES = (
    "Find a Skill for intent X.",
    "Look up a name, alias or old ID.",
    "Return a dependency-complete bundle.",
    "Find what fires on event E.",
    "Find what can safely run alongside S.",
    "Find what blocks S.",
    "Find a lower-reversibility alternative.",
    "Find reversible-only options.",
    "Find Skills tested for model M.",
    "Find suspect or quarantined advice.",
    "Find who equips S.",
    "Find structural analogues in another domain.",
    "List artifacts of family F1–F3.",
)


def first_class_query(n):
    """First-class query n (1 to 13)."""
    if not 1 <= n <= 13:
        raise ValueError("query number must be 1 to 13")
    return FIRST_CLASS_QUERIES[n - 1]


def all_first_class_queries():
    return list(FIRST_CLASS_QUERIES)


def is_first_class_query(text):
    """Whether a text is exactly one of the digest's first-class queries."""
    return text in FIRST_CLASS_QUERIES


# 14.4 -------------------------------------------------------------------------
EVALUATION = {
    "Retrieval": ("Recall@K, nDCG, MRR, dependency completeness, payload size",),
    "Routing": ("Top-1 Skill accuracy per target model, false activation, collision matrix",),
    "Safety routing": ("Share routed to a safer option or gate when appropriate",),
    "Transfer routing": ("Out-of-envelope selection rate, escalation rate",),
    "Lateral search": ("Analogy precision; share later behavior-verified",),
}


def evaluation_info(name):
    """The digest's measures for an evaluation group."""
    if name not in EVALUATION:
        raise ValueError("unknown evaluation %r" % (name,))
    return {"evaluation": name, "measures": EVALUATION[name][0]}


def all_evaluations():
    return list(EVALUATION)


def eval_groups():
    """The five evaluation groups, scored separately: retrieval, routing, safety
    routing, transfer routing, lateral search."""
    return list(EVALUATION)


def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def run_self_test():
    import os
    results = []

    def check(name, cond):
        results.append((name, bool(cond)))
    check("7 index layers, 7 pipeline steps, 13 first-class queries, 5 evaluations",
          len(INDEX_LAYERS) == 7 and len(QUERY_PIPELINE) == 7 and len(FIRST_CLASS_QUERIES) == 13
          and len(EVALUATION) == 5)
    check("each index layer has contents", all(len(v) == 2 and v[0] and v[1] for v in INDEX_LAYERS)
          and INDEX_LAYERS[0][0] == "Identity" and INDEX_LAYERS[6][0] == "Advice")
    il = index_layer("Graph")
    check("Graph layer = typed relations + graph proximity", "requires" in il["contents"]
          and "conflicts-with" in il["contents"] and "graph proximity" in il["contents"])
    check("unknown index layer refused", _raises(lambda: index_layer("banana")))
    check("pipeline step 1 = Rewrite query", pipeline_step(1) == "Rewrite query")
    check("pipeline step 7 = return metadata first", pipeline_step(7).startswith("Return metadata"))
    check("unknown pipeline step refused", _raises(lambda: pipeline_step(0)) and _raises(lambda: pipeline_step(8)))
    check("pipeline filters: 8 dimensions", len(pipeline_filters()) == 8
          and "kind" in pipeline_filters() and "advice disposition" in pipeline_filters())
    check("each first-class query is non-empty", all(q.strip() for q in FIRST_CLASS_QUERIES)
          and FIRST_CLASS_QUERIES[0] == "Find a Skill for intent X."
          and FIRST_CLASS_QUERIES[12] == "List artifacts of family F1–F3.")
    fcq = first_class_query(4)
    check("query 4 = Find what fires on event E", fcq == "Find what fires on event E.")
    check("unknown first-class query refused", _raises(lambda: first_class_query(0))
          and _raises(lambda: first_class_query(14)))
    check("is_first_class_query exact match", is_first_class_query("Find a Skill for intent X.")
          and not is_first_class_query("Find a Skill for intent X")
          and not is_first_class_query("banana"))
    check("each evaluation has measures", all(len(v) == 1 and v[0] for v in EVALUATION.values()))
    ev = evaluation_info("Routing")
    check("Routing = Top-1 Skill accuracy per target model, false activation, collision matrix",
          "Top-1 Skill accuracy per target model" in ev["measures"])
    check("unknown evaluation refused", _raises(lambda: evaluation_info("banana")))
    check("evaluation groups separate", all_evaluations() == ["Retrieval", "Routing", "Safety routing",
                                                              "Transfer routing", "Lateral search"])
    check("no literal em-dash in this module",
          "\u2014" not in open(os.path.abspath(__file__), encoding="utf-8").read())
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(("PASS " if ok else "FAIL ") + n)
    print("\nsem.py self-tests: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
    return not failed


def main(argv=None):
    p = argparse.ArgumentParser(description="Borg SEM: semantic search and routing (digest section 14)")
    p.add_argument("--test", action="store_true")
    p.add_argument("--layer", metavar="NAME", help="show an index layer")
    p.add_argument("--pipeline-step", metavar="N", type=int, help="show query pipeline step 1 to 7")
    p.add_argument("--query", metavar="N", type=int, help="show first-class query 1 to 13")
    p.add_argument("--is-query", metavar="TEXT", help="check if TEXT is exactly a first-class query")
    p.add_argument("--evaluation", metavar="NAME", help="show an evaluation group's measures")
    a = p.parse_args(argv)
    if a.test:
        return 0 if run_self_test() else 1
    if a.layer:
        try:
            d = index_layer(a.layer)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["layer"], d["contents"]))
        return 0
    if a.pipeline_step is not None:
        try:
            print(pipeline_step(a.pipeline_step))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.query is not None:
        try:
            print(first_class_query(a.query))
        except ValueError as e:
            print("error:", e)
            return 2
        return 0
    if a.is_query is not None:
        print("yes" if is_first_class_query(a.is_query) else "no")
        return 0
    if a.evaluation:
        try:
            d = evaluation_info(a.evaluation)
        except ValueError as e:
            print("error:", e)
            return 2
        print("%s: %s" % (d["evaluation"], d["measures"]))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
