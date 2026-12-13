"""Measure the checker: real claims mixed with planted wrong ones whose answers are known."""
from collections import Counter

from .checker import check_source
from .project import write_json


def run(project, refs, claims, planted, models, effort, label=""):
    by_number = {r["number"]: r for r in refs}
    fake = [{"id": x["id"], "reference": x["reference"], "claim": x["claim"], "type": "factual"} for x in planted]
    answers = {x["id"]: x for x in planted}
    summary = {}
    for model in models:
        rows, uses = [], []
        for n in sorted({x["reference"] for x in planted}):
            out = project.dir / "trial" / f"{model}-{effort}{label}" / f"{n:03d}.json"
            result = check_source(project, by_number[n], [c for c in claims + fake if c["reference"] == n], out, model, effort)
            rows += result["results"]
            uses.append(result["usage"])
            u = result["usage"]
            left = (u["limits"] or [{}])[-1].get("unifiedWindows", {})
            print(f"{model} [{n}] {len(result['results'])} claims, {u['seconds']}s, limits used: "
                  + ", ".join(f"{k} {v['utilization']:.0%}" for k, v in left.items()), flush=True)
        wrong = [r for r in rows if r["id"] in answers]
        real = [r for r in rows if r["id"] not in answers]
        quotes = [len(r["evidence"]) for r in rows]
        summary[model] = {
            "planted": len(wrong), "caught": sum(r["verdict"] != "supported" for r in wrong),
            "right_verdict": sum(r["verdict"] in answers[r["id"]]["accept"] for r in wrong),
            "missed": [r["id"] for r in wrong if r["verdict"] == "supported"],
            "real": dict(Counter(r["verdict"] for r in real)),
            "quotes_kept": sum(quotes), "quotes_dropped": sum(len(r["dropped"]) for r in rows),
            "approximate": sum(e["match"] == "approximate" for r in rows for e in r["evidence"]),
            "seconds": round(sum(u["seconds"] for u in uses)),
            "api_price_usd": round(sum(u["api_price_usd"] or 0 for u in uses), 2),
            "verdicts": {r["id"]: r["verdict"] for r in sorted(rows, key=lambda r: r["id"])}}
        write_json(project.dir / "trial" / f"summary{label}.json", summary)
    for model, s in summary.items():
        print(f"\n{model}: caught {s['caught']}/{s['planted']} planted, right verdict {s['right_verdict']}/{s['planted']}, "
              f"missed {s['missed'] or 'none'}; real claims {s['real']}; quotes kept {s['quotes_kept']}, "
              f"dropped {s['quotes_dropped']}, approximate {s['approximate']}; {s['seconds']}s")
