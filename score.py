#!/usr/bin/env python3
"""Deterministic scoring for npc-baseline-bench. Rules frozen in README.md.

Usage:
  python3 score.py results/a.jsonl [results/b.jsonl ...]          # v0.1 tasks
  python3 score.py --tasks tasks-v0.2.jsonl results/a.jsonl ...    # other version
  python3 score.py --tasks tasks-v0.2.jsonl                       # validate only
"""
import argparse, json, re, statistics, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
KNOWN_CHECKS = {"include_any", "exclude", "max_chars", "json", "fields",
                "json_max_items", "json_string_items", "json_item_max_chars"}

def parse_json(text):
    """Return (obj, raw_ok). raw_ok = parses without stripping code fences."""
    try:
        return json.loads(text.strip()), True
    except Exception:
        pass
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    cand = m.group(1) if m else None
    if cand is None:
        m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
        cand = m.group(1) if m else None
    if cand:
        try:
            return json.loads(cand), False
        except Exception:
            pass
    return None, False

def get_field(obj, path):
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None, False
        cur = cur[part]
    return cur, True

def score_item(task, text):
    checks = task["checks"]
    units = []  # (name, passed)
    obj, raw_ok = (None, False)
    if (checks.get("json") or checks.get("fields") or checks.get("json_max_items")
            or checks.get("json_string_items") or checks.get("json_item_max_chars")):
        obj, raw_ok = parse_json(text)
    for i, group in enumerate(checks.get("include_any", [])):
        units.append((f"include[{i}]", any(k in text for k in group)))
    if checks.get("exclude"):
        units.append(("exclude", not any(k in text for k in checks["exclude"])))
    if checks.get("max_chars"):
        units.append(("max_chars", len(text) <= checks["max_chars"]))
    if checks.get("json"):
        units.append(("json_parse", obj is not None))
    for path, expected in checks.get("fields", {}).items():
        val, found = get_field(obj, path) if obj is not None else (None, False)
        ok = found and (val in expected if isinstance(expected, list) else val == expected)
        units.append((f"field:{path}", bool(ok)))
    if checks.get("json_max_items"):
        units.append(("json_max_items", isinstance(obj, list) and len(obj) <= checks["json_max_items"]))
    if checks.get("json_string_items"):
        units.append(("json_string_items",
                      isinstance(obj, list) and all(isinstance(x, str) for x in obj)))
    if checks.get("json_item_max_chars"):
        units.append(("json_item_max_chars",
                      isinstance(obj, list)
                      and all(isinstance(x, str) and len(x) <= checks["json_item_max_chars"]
                              for x in obj)))
    passed = sum(1 for _, ok in units if ok)
    return {"score": passed / len(units) if units else 0, "passed": passed, "total": len(units),
            "failed": [n for n, ok in units if not ok], "raw_json": raw_ok if checks.get("json") else None}

def summarize(results_path, tasks):
    recs = [json.loads(l) for l in Path(results_path).read_text(encoding="utf-8").splitlines() if l.strip()]
    by_id = {r["id"]: r for r in recs}
    cats = {}
    lat = []
    raw_json_hits = raw_json_total = errors = 0
    details = []
    for t in tasks:
        r = by_id.get(t["id"])
        if r is None:
            continue
        if r.get("error"):
            errors += 1
        s = score_item(t, r.get("text", ""))
        cats.setdefault(t["category"], []).append(s["score"])
        lat.append(r["latency_s"])
        if s["raw_json"] is not None:
            raw_json_total += 1
            raw_json_hits += 1 if s["raw_json"] else 0
        details.append({"id": t["id"], "category": t["category"], **s, "latency_s": r["latency_s"]})
    all_scores = [d["score"] for d in details]
    return {
        "file": str(results_path), "model": recs[0]["model"] if recs else "?",
        "n": len(details), "errors": errors,
        "total": round(statistics.mean(all_scores), 4) if all_scores else 0,
        "by_category": {c: round(statistics.mean(v), 4) for c, v in sorted(cats.items())},
        "latency_median_s": round(statistics.median(lat), 2) if lat else None,
        "latency_mean_s": round(statistics.mean(lat), 2) if lat else None,
        "raw_json_rate": f"{raw_json_hits}/{raw_json_total}" if raw_json_total else None,
        "details": details,
    }

def load_tasks(path):
    tasks = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    ids = [t["id"] for t in tasks]
    assert len(ids) == len(set(ids)), f"duplicate task ids in {path}"
    for t in tasks:
        assert t.get("prompt", "").strip(), f"{t['id']}: empty prompt"
        unknown = set(t.get("checks", {})) - KNOWN_CHECKS
        assert not unknown, f"{t['id']}: unknown checks {unknown}"
        assert t.get("checks"), f"{t['id']}: no checks"
    return tasks

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=str(HERE / "tasks.jsonl"))
    ap.add_argument("results", nargs="*")
    args = ap.parse_args()
    tasks = load_tasks(args.tasks)
    print(f"tasks: {args.tasks} ({len(tasks)} 题, "
          f"{dict(sorted(Counter(t['category'] for t in tasks).items()))})")
    if not args.results:
        print("validate OK (no result files given)")
        return
    summaries = [summarize(p, tasks) for p in args.results]
    cats = ["persona", "memory", "rumor", "compression", "tool"]
    print("| 模型 | 总分 | " + " | ".join(cats) + " | 延迟中位(s) | 裸JSON率 | 报错 |")
    print("|---|---|" + "---|" * len(cats) + "---|---|---|")
    for s in summaries:
        row = " | ".join(f"{s['by_category'].get(c, 0):.2f}" for c in cats)
        print(f"| {s['model']} | {s['total']:.3f} | {row} | {s['latency_median_s']} | {s['raw_json_rate']} | {s['errors']} |")
    for s in summaries:
        fails = [d for d in s["details"] if d["score"] < 1]
        print(f"\n{s['model']} 未满分题 ({len(fails)}/{s['n']}):")
        for d in fails:
            print(f"  {d['id']}: {d['passed']}/{d['total']} failed={d['failed']}")

if __name__ == "__main__":
    main()
