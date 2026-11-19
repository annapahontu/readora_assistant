"""Evalúa una ejecución de eval/run.py con las métricas de DeepEval (deterministas y con juez).

Uso, desde la raíz del proyecto:

    python -m eval.deepeval_run --run eval/results/<fecha_hora>                  # todas las métricas
    python -m eval.deepeval_run --run eval/results/<fecha_hora> --deterministic-only   # sin juez, sin tokens
    python -m eval.deepeval_run --run eval/results/<fecha_hora> --cases encaje_01     # solo algunos casos

Lee results.json de la carpeta y escribe deepeval.json en la misma carpeta, con la puntuación, el
motivo y si cada métrica se supera, por caso y resumida. Las métricas con juez llaman al despliegue
gpt-4.1-mini de Foundry (eval/judge.py) y gastan tokens.
"""

import argparse
import json
import sys
from pathlib import Path

from eval.deepeval_metrics import deterministic_metrics, judge_metrics, to_test_case
from eval.judge import FoundryJudge


def measure_row(row: dict, judge) -> dict:
    """Mide una fila con las métricas que le corresponden y devuelve score, success y reason por métrica."""
    test_case = to_test_case(row)
    if row["status"] != "ok":
        # Sin respuesta que medir: solo la métrica de palabras clave, que decide el caso bloqueado o con error.
        metrics = deterministic_metrics(row["tools_en_orden"])[:1]
    else:
        metrics = deterministic_metrics(row["tools_en_orden"])
        if judge is not None:
            for name, metric in judge_metrics(judge).items():
                # La fidelidad necesita contexto: sin tools no hay nada contra lo que comprobar la respuesta.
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
        except Exception as exc:  # una métrica que falla no para el resto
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
    """Resumen legible de deepeval.json: qué se midió, con qué juez, el resumen por métrica y el detalle por caso."""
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
