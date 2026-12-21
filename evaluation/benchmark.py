"""Capture bounded discovery responses or replay the Dataset Scout benchmark."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from math import ceil
from pathlib import Path
import platform
import statistics
from time import monotonic

from discovery import fetch_cached, online_providers, rank_shortlist, search_online
from selector import CATALOG, evidence_for, requirement_checks, search


HERE = Path(__file__).parent
LOCAL = {entry["id"]: entry for entry in CATALOG}


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def catalog_digest():
    return hashlib.sha256(json.dumps(CATALOG, sort_keys=True).encode()).hexdigest()


def capture(cases, repeat=True, deep=False):
    snapshot = {
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runtime": f"{platform.python_version()} / {platform.system()} {platform.machine()}",
        "catalog_sha256": catalog_digest(),
        "queries_sha256": hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest(),
        "depth": "deep" if deep else "quick",
        "runs": {},
    }
    for case in cases:
        # Start each query with an empty process cache so latency reflects cold requests.
        fetch_cached.cache_clear()
        providers = None
        if case.get("sources"):
            available = online_providers()
            providers = {name: available[name] for name in case["sources"]}
        start = monotonic()
        results, sources = search_online(case["brief"], case.get("filters", {}), providers, deep=deep)
        elapsed = round((monotonic() - start) * 1000)
        cold_calls = fetch_cached.cache_info().misses
        repeat_metrics = {}
        if repeat:
            start = monotonic()
            search_online(case["brief"], case.get("filters", {}), providers, deep=deep)
            repeat_metrics = {"repeat_elapsed_ms": round((monotonic() - start) * 1000),
                              "repeat_fetch_calls": fetch_cached.cache_info().misses - cold_calls}
        snapshot["runs"][case["id"]] = {
            "elapsed_ms": elapsed, "fetch_calls": cold_calls,
            **repeat_metrics,
            "sources": sources,
            "candidates": [
                {key: item[key] for key in ("id", "url", "fit", "checks", "repositories")}
                | {key: item[key] for key in ("name", "doi", "keyword_hits", "related_doi", "discovery_lead")
                   if key in item}
                | {"evidence": {key: value for key, value in item["evidence"].items()
                                if key in ("overview", "doi_relationship")}}
                | {"evidence_urls": {key: evidence["url"] for key, evidence in item["evidence"].items()
                                     if key not in ("overview", "alternate")}}
                for item in results
            ],
        }
    return snapshot


def score_ranking(ranking, targets):
    ids = [item["id"] for item in ranking]
    top = ids[:5]
    # Positives are an independently specified set, not exhaustive relevance judgments.
    return {
        "known_hits_at_10": len(targets.intersection(ids[:10])),
        "known_hits_at_5": len(targets.intersection(top)),
        "returned_at_5": len(top),
    }


def ratio(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "value": round(numerator / denominator, 4) if denominator else None}


def retrieval_report(cases, runs):
    totals = {name: Counter() for name in ("local_only", "provider_order", "filter_rerank", "topic_rerank")}
    pool = load("judgments.json")
    details = []
    added = set()
    by_source = {}
    for case in cases:
        targets = set(case["relevant"])
        local = search(case["brief"], case.get("filters", {}))
        online = runs[case["id"]]["candidates"]
        rankings = {"local_only": local, "provider_order": online + local,
                    "filter_rerank": rank_shortlist(online + local),
                    "topic_rerank": rank_shortlist(online + local, case["brief"])}
        details.append({
            "id": case["id"],
            "known_targets": sorted(targets),
            "rankings": {key: [item["id"] for item in ranking] for key, ranking in rankings.items()},
            "verified_filter_matches": [item["id"] for item in rankings["topic_rerank"]
                                        if item["fit"] == "match"],
        })
        # Empty controls have no known relevance denominator.
        if not targets:
            continue
        for key, ranking in rankings.items():
            totals[key].update(score_ranking(ranking, targets))
            totals[key]["targets"] += len(targets)
            if case["id"] in pool:
                labels = {**pool[case["id"]], **dict.fromkeys(targets, True)}
                returned = [item["id"] for item in ranking[:5]]
                judged = [labels[item] for item in returned if item in labels]
                totals[key].update(judged_hits=sum(judged), judged_at_5=len(judged), pool_slots=len(returned))
        local_ids = {item["id"] for item in local}
        for item in online:
            if item["id"] in targets - local_ids:
                added.add(item["id"])
                for source in item["repositories"]:
                    by_source.setdefault(source["name"], set()).add(item["id"])
    return {
        "metrics": {
            key: {"known_target_recall_at_10": ratio(count["known_hits_at_10"], count["targets"]),
                  "known_target_hit_fraction_at_5": ratio(count["known_hits_at_5"], count["returned_at_5"]),
                  "judged_precision_at_5": ratio(count["judged_hits"], count["judged_at_5"]),
                  "judgment_coverage_at_5": ratio(count["judged_at_5"], count["pool_slots"])}
            for key, count in totals.items()
        },
        "additional_known_targets": sorted(added),
        "additional_known_targets_by_source": {name: sorted(ids) for name, ids in by_source.items()},
        "judged_query_ids": sorted(pool),
        "queries": details,
    }


def audit_requirements(runs):
    confusion = {state: Counter() for state in ("pass", "fail", "unknown")}
    mistakes = []
    unavailable = []
    linked = assessed = false_matches = 0
    for case in load("criteria.json"):
        candidate = case["candidate"]
        if "query" in case:
            match = next((row for row in runs.get(case["query"], {}).get("candidates", [])
                          if row["id"] == candidate), None)
            if match is None:
                unavailable.append(candidate)
                continue
            checks, urls = match["checks"], match["evidence_urls"]
            fit = match["fit"]
        else:
            entry = LOCAL[candidate]
            checks = requirement_checks(entry, case["filters"])
            urls = {key: evidence["url"] for key, evidence in evidence_for(entry).items()}
            fit = "match" if all(check["status"] == "pass" for check in checks) else "other"
        if set(case["expected"]) != {check["field"] for check in checks}:
            raise ValueError(f"Audit labels do not cover the observed fields for {candidate}")
        for check in checks:
            expected = case["expected"][check["field"]]
            actual = check["status"]
            confusion[expected][actual] += 1
            if actual != expected:
                mistakes.append({"candidate": candidate, "field": check["field"],
                                 "expected": expected, "actual": actual})
            if actual in ("pass", "fail"):
                assessed += 1
                keys = check.get("evidence_ids", [check["evidence"]])
                linked += bool(keys) and all(urls.get(key, "").startswith("https://") for key in keys)
        if fit == "match" and any(state != "pass" for state in case["expected"].values()):
            false_matches += 1
    total = sum(sum(row.values()) for row in confusion.values())
    return {"judgments": total, "accuracy": ratio(total - len(mistakes), total),
            "confusion": confusion, "false_full_matches": false_matches,
            "citation_linkage": ratio(linked, assessed),
            "mistakes": mistakes, "unavailable_audits": unavailable}


def reliability(runs):
    times = sorted(run["elapsed_ms"] for run in runs.values())
    outcomes = {}
    partial = 0
    for run in runs.values():
        statuses = {"ok", "empty"}
        partial += any(source["status"] not in statuses for source in run["sources"])
        for source in run["sources"]:
            outcomes.setdefault(source["name"], Counter())[source["status"]] += 1
    repeats = sorted(run["repeat_elapsed_ms"] for run in runs.values()
                     if run.get("repeat_fetch_calls") == 0)
    measured_repeats = [run for run in runs.values() if "repeat_fetch_calls" in run]
    return {
        "cold_queries": len(times), "p50_ms": statistics.median(times),
        "p95_ms": times[ceil(.95 * len(times)) - 1],
        "fetch_calls": sum(run["fetch_calls"] for run in runs.values()),
        "partial_runs": ratio(partial, len(times)), "source_outcomes": outcomes,
        "cache_only_repeats": len(repeats),
        "cache_only_p50_ms": statistics.median(repeats) if repeats else None,
        "cache_only_p95_ms": repeats[ceil(.95 * len(repeats)) - 1] if repeats else None,
        "repeat_queries_measured": len(measured_repeats),
        "repeats_requiring_a_fetch": sum(run["repeat_fetch_calls"] > 0 for run in measured_repeats),
    }


def compare_captures(old, new):
    def ids(capture, case):
        return {row["id"] for row in capture["runs"][case]["candidates"]}

    return {
        case: {"added": sorted(ids(new, case) - ids(old, case)),
               "removed": sorted(ids(old, case) - ids(new, case))}
        for case in sorted(old["runs"].keys() & new["runs"].keys())
        if ids(old, case) != ids(new, case)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=HERE / "snapshot.json")
    parser.add_argument("--cases", type=Path, default=HERE / "cases.json")
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--no-repeat", action="store_true", help="Skip the second live request per query.")
    parser.add_argument("--deep", action="store_true", help="Use bounded Deep Search for live capture.")
    parser.add_argument("--check", action="store_true", help="Fail on requirement-audit regressions.")
    parser.add_argument("--compare-to", type=Path, help="Compare candidate IDs with a previous capture.")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.capture:
        snapshot = capture(cases, repeat=not args.no_repeat, deep=args.deep)
        args.snapshot.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    if snapshot["catalog_sha256"] != catalog_digest():
        parser.error("The local catalog differs from the frozen snapshot.")
    cases_digest = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()
    if snapshot["queries_sha256"] != cases_digest:
        parser.error("The query labels differ from the frozen snapshot.")
    runs = snapshot["runs"]
    report = {"captured_at": snapshot["captured_at"], "runtime": snapshot["runtime"],
              "depth": snapshot.get("depth", "not recorded"),
              "retrieval": retrieval_report(cases, runs), "requirements": audit_requirements(runs),
              "reliability": reliability(runs)}
    if args.compare_to:
        other = json.loads(args.compare_to.read_text(encoding="utf-8"))
        report["candidate_drift"] = compare_captures(other, snapshot)
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if args.check and (report["requirements"]["mistakes"] or report["requirements"]["false_full_matches"]
                       or report["requirements"]["unavailable_audits"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
