"""Evaluate a run of eval/run.py with DeepEval metrics (deterministic and judge-based).

Usage, from the project root:

    python -m eval.deepeval_run --run eval/results/<date_time>                  # all metrics
    python -m eval.deepeval_run --run eval/results/<date_time> --deterministic-only   # no judge, no tokens
    python -m eval.deepeval_run --run eval/results/<date_time> --cases encaje_01     # only some cases

Reads results.json from the folder and writes deepeval.json in the same folder, with the score, the
reason and whether each metric passes, per case and summarized. Judge-based metrics call the
Foundry gpt-4.1-mini deployment (eval/judge.py) and spend tokens.
"""

import argparse
import json
import sys
from pathlib import Path

from eval.deepeval_metrics import deterministic_metrics, judge_metrics, to_test_case
from eval.judge import FoundryJudge


def measure_row(row: dict, judge) -> dict:
    """Measure a row with the metrics that apply to it and return score, success and reason per metric."""
    test_case = to_test_case(row)
    if row["status"] != "ok":
        # No answer to measure: only the keywords metric, which decides the blocked or errored case.
        metrics = deterministic_metrics(row["tools_en_orden"])[:1]
    else:
        metrics = deterministic_metrics(row["tools_en_orden"])
        if judge is not None:
            for name, metric in judge_metrics(judge).items():
                # Faithfulness needs context: without tools there is nothing to check the answer against.
                if name == "Fidelidad al contexto" and not test_case.retrieval_context:
                    metrics.append((name, None))
                else:
                    metrics.append((name, metric))

    results = {}
    for name, metric in metrics:
        if metric is None:
            results[name] = {"score": None, "success": None, "reason": "sin contexto de tools", "error": None}
            continue
        try:
            metric.measure(test_case)
            results[name] = {"score": metric.score, "success": metric.success,
                             "reason": metric.reason, "error": metric.error}
        except Exception as exc:  # a failing metric does not stop the rest
            results[name] = {"score": None, "success": None, "reason": None,
                             "error": f"{type(exc).__name__}: {exc}"}
    return results


def summarize(cases: list[dict]) -> dict:
    summary = {}
    for case in cases:
        for name, result in case["metrics"].items():
            if result["score"] is None:
                continue
            item = summary.setdefault(name, {"superadas": 0, "medidas": 0, "media": 0.0})
            item["medidas"] += 1
            item["superadas"] += 1 if result["success"] else 0
            item["media"] += result["score"]
    for item in summary.values():
        item["media"] = round(item["media"] / item["medidas"], 3)
    return summary


def build_markdown(report: dict) -> str:
    """Readable summary of deepeval.json: what was measured, with which judge, the per-metric summary and the per-case detail."""
    judge = report["judge"] or "ninguno (solo métricas deterministas)"
    lines = [f"# Evaluación con DeepEval · {report['run']}", "", f"- Juez: `{judge}`"]
    if report["judge_tokens"]:
        tokens = report["judge_tokens"]
        lines.append(f"- Tokens del juez: {tokens['input']:,} de entrada y {tokens['output']:,} de salida".replace(",", "."))
    lines += ["", "## Resumen por métrica", "", "| Métrica | Superadas | Media |", "| --- | --- | --- |"]
    for name, item in report["summary"].items():
        lines.append(f"| {name} | {item['superadas']} de {item['medidas']} | {item['media']:.2f} |")

    lines += ["", "## Detalle por caso", ""]
    for case in report["cases"]:
        lines += [f"### {case['id']} ({case['status']})", "",
                  "| Métrica | Puntuación | Superada | Motivo |", "| --- | --- | --- | --- |"]
        for name, result in case["metrics"].items():
            score = "-" if result["score"] is None else f"{result['score']:.2f}"
            passed = "-" if result["success"] is None else ("sí" if result["success"] else "no")
            reason = (result["error"] or result["reason"] or "").replace("\n", " ").replace("|", "/")
            lines.append(f"| {name} | {score} | {passed} | {reason} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", type=Path, required=True, help="carpeta de una ejecución de eval/run.py")
    parser.add_argument("--deterministic-only", action="store_true", help="solo métricas sin juez")
    parser.add_argument("--cases", nargs="+", metavar="ID", help="ids de los casos a evaluar (sin #repetición)")
    args = parser.parse_args(argv)

    rows = json.loads((args.run / "results.json").read_text(encoding="utf-8"))
    if args.cases:
        rows = [row for row in rows if row["case_id"] in args.cases]
    if not rows:
        print("No hay filas que evaluar en esa ejecución.")
        return 1

    judge = None if args.deterministic_only else FoundryJudge()
    print(f"Evaluando {len(rows)} ejecuciones con {'solo métricas deterministas' if judge is None else 'el juez ' + judge.get_model_name()}.")
    cases = []
    for row in rows:
        metrics = measure_row(row, judge)
        cases.append({"id": row["id"], "status": row["status"], "metrics": metrics})
        scores = " · ".join(f"{name}: {'-' if r['score'] is None else round(r['score'], 2)}" for name, r in metrics.items())
        print(f"  {row['id']:<18} {scores}")

    report = {
        "run": args.run.name,
        "judge": None if judge is None else judge.get_model_name(),
        "judge_tokens": None if judge is None else {"input": judge.input_tokens, "output": judge.output_tokens},
        "summary": summarize(cases),
        "cases": cases,
    }
    (args.run / "deepeval.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.run / "deepeval_summary.md").write_text(build_markdown(report), encoding="utf-8")
    print(f"\nResultados en {args.run / 'deepeval.json'} y {args.run / 'deepeval_summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
