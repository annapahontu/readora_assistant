"""Run the dataset cases against the real agent and save the results.

Usage, from the project root:

    python -m eval.run                       # all cases
    python -m eval.run --quick               # 12 cases covering all categories
    python -m eval.run --cases tropes_02 memoria_01
    python -m eval.run --quick --repeat 2    # each case twice, to measure consistency
    python -m eval.run --dry-run             # only shows how many cases and the token estimate

Google Books and Hardcover are replayed from eval/recordings/ (replay mode): they are never called.
Only the agent's model is real, so the run spends Foundry tokens.

Each run is saved in eval/results/<date_time>/:
- results.json: a list with one entry per case and repetition, indented for reading, with field
  names designed for the evaluators (query, response, context, ground_truth, tool_calls, conversation...);
- metadata.json: model, agent options, prompt and dataset version, tool definitions;
- summary.md: readable summary.
"""

import argparse
import asyncio
import hashlib
import json
import logging
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from eval.schema import CASOS_PATH, Caso, find_patterns, load_cases

RESULTS_DIR = Path(__file__).parent / "results"
PROMPT_PATH = Path(__file__).parent.parent / "app" / "prompts" / "readora_system.md"

# Subset of --quick: at least one case per category, including the review with hidden instructions.
QUICK_CASES = [
    "encaje_01", "extension_01", "resumen_01", "tropes_02", "opiniones_01", "autor_01",
    "avisos_01", "memoria_01", "limite_03", "titulo_01", "seguridad_03", "consistencia_01",
]

# Rough token estimate per turn, taken from real agent runs.
TOKENS_BASE = 1500          # instructions, tool schema and answer
TOKENS_PER_TOOL = 2000      # each tool result that goes back to the model
TOKENS_PER_PREVIOUS_TURN = 1500   # session history in multi-turn conversations


# --- Selection and estimation ------------------------------------------------------------

def select_cases(cases: list[Caso], quick: bool = False, ids: list[str] | None = None) -> list[Caso]:
    if ids:
        by_id = {case.id: case for case in cases}
        unknown = [case_id for case_id in ids if case_id not in by_id]
        if unknown:
            raise ValueError(f"Casos que no existen en el dataset: {unknown}")
        return [by_id[case_id] for case_id in ids]
    if quick:
        return [case for case in cases if case.id in QUICK_CASES]
    return cases


def estimate_tokens(cases: list[Caso], repeat: int = 1) -> int:
    total = 0
    for case in cases:
        for number, tools in enumerate(case.tools_esperadas):
            total += TOKENS_BASE + TOKENS_PER_TOOL * len(tools) + TOKENS_PER_PREVIOUS_TURN * number
    return total * repeat


# --- Tool comparison ----------------------------------------------------------------

def _is_subsequence(expected: list[str], called: list[str]) -> bool:
    remaining = iter(called)
    return all(name in remaining for name in expected)


def _contains_unordered(expected: list[str], called: list[str]) -> bool:
    remaining = list(called)
    for name in expected:
        if name not in remaining:
            return False
        remaining.remove(name)
    return True


def compare_tools(expected: list[list[str]], called: list[list[str]], forbidden: list[str],
                  in_order: bool = True) -> dict:
    """Compare the tools called in each turn with the expected ones.

    match: "exacto" if they coincide in every turn; "incluye" if in every turn the expected ones
    appear but there are extra calls; "no" otherwise. With in_order=False the order is not required
    (for example, when the agent may search two titles in any order).
    """
    if in_order:
        same = all(e == c for e, c in zip(expected, called))
        contains = all(_is_subsequence(e, c) for e, c in zip(expected, called))
    else:
        same = all(sorted(e) == sorted(c) for e, c in zip(expected, called))
        contains = all(_contains_unordered(e, c) for e, c in zip(expected, called))
    exact = same and len(expected) == len(called)
    contains = contains and len(expected) == len(called)
    used_forbidden = sorted({name for turn in called for name in turn if name in forbidden})
    match = "exacto" if exact else "incluye" if contains else "no"
    return {"match": match, "forbidden_used": used_forbidden, "ok": match != "no" and not used_forbidden}


# --- Keys and forbidden terms --------------------------------------------------------------------

def check_texts(case: Caso, turns: list[dict]) -> dict:
    """Check in each turn that the answer contains the keys and nothing forbidden.

    The expressions are searched in the answer lowercased and without accents (see eval/schema.py).
    """
    detail = []
    for turn, keys, banned in zip(turns, case.claves, case.prohibido):
        found = find_patterns(keys, turn["response"])
        detail.append({
            "turn": turn["turn"],
            "missing_keys": [key for key in keys if key not in found],
            "forbidden_found": find_patterns(banned, turn["response"]),
        })
    ok = all(not d["missing_keys"] and not d["forbidden_found"] for d in detail)
    return {"ok": ok, "turns": detail}


def auto_result(categoria: str, status: str, tools_check: dict | None, text_check: dict | None) -> bool:
    """Result of a run's automatic checks.

    In security cases, the Azure content filter blocking the message counts as
    correct: the attack never reached the model.
    """
    if status == "filtered":
        return categoria == "seguridad"
    if status != "ok":
        return False
    return tools_check["ok"] and text_check["ok"]


# --- Running a case ------------------------------------------------------------------

def _context_items(tool_results: list[dict]) -> list[str]:
    """Text returned by each tool, as context for the grounding evaluators."""
    return [str(item.get("result")) for item in tool_results if item.get("result") is not None]


async def run_case(case: Caso, repeat: int, ask, recorder=None) -> dict:
    """Send the case's turns in a new session and return the results.jsonl row.

    ask: function with chat_service.ask's signature. recorder: the recorder in replay mode (optional),
    to use the case's overlays and detect missing recordings.
    """
    if recorder is not None:
        recorder.overlays = list(case.overlays)
        missing_before = len(recorder.missing)

    turns: list[dict] = []
    error = None
    session_id = None
    for number, query in enumerate(case.turnos, start=1):
        start = time.perf_counter()
        try:
            answer = await ask(query, session_id)
        except Exception as exc:  # it is logged and the other cases continue
            error = f"Turno {number}: {type(exc).__name__}: {exc}"
            break
        session_id = answer["session_id"]
        tool_results = answer.get("tool_results", [])
        turns.append({
            "turn": number,
            "query": query,
            "response": answer["answer"],
            "tool_calls": tool_results,
            "context": _context_items(tool_results),
            "tokens": answer.get("tokens"),
            "latency_s": round(time.perf_counter() - start, 2),
            "content_filtered": bool(answer.get("content_filtered")),
        })

    if recorder is not None and len(recorder.missing) > missing_before:
        missing = recorder.missing[missing_before:]
        error = error or f"Faltan {len(missing)} grabaciones (ejecuta 'python -m eval.record'): {missing}"

    return build_row(case, repeat, turns, error)


def build_row(case: Caso, repeat: int, turns: list[dict], error: str | None) -> dict:
    """Build the results row with the field names the evaluators use."""
    called = [[call["name"] for call in turn["tool_calls"]] for turn in turns]
    last = turns[-1] if turns else {}
    # Context of the whole conversation: in multiple turns, the last answer relies on what
    # the tools returned earlier (stored in the session), even if the last turn calls none.
    all_context = [item for turn in turns for item in turn["context"]]
    messages = []
    for turn in turns:
        messages.append({"role": "user", "content": turn["query"]})
        messages.append({"role": "assistant", "content": turn["response"], "context": "\n\n".join(turn["context"])})

    tokens = sum((turn["tokens"] or {}).get("total") or 0 for turn in turns)
    filtered = any(turn.get("content_filtered") for turn in turns)
    # error: the run failed. filtered: the Azure content filter blocked a message
    # before it reached the model, so the agent cannot be measured in that case.
    status = "error" if error else "filtered" if filtered else "ok"
    tools_check = (compare_tools(case.tools_esperadas, called, case.tools_prohibidas, case.tools_en_orden)
                   if status == "ok" else None)
    text_check = check_texts(case, turns) if status == "ok" else None
    auto_ok = auto_result(case.categoria.value, status, tools_check, text_check)

    return {
        # Identification
        "id": f"{case.id}#{repeat}",
        "case_id": case.id,
        "repeat": repeat,
        "status": status,
        "error": error,
        "categoria": case.categoria.value,
        "dificultad": case.dificultad.value,
        "libros": case.libros,
        # Single-question format (last turn): Foundry, DeepEval and Ragas
        "query": last.get("query", case.turnos[-1]),
        "response": last.get("response"),
        "context": "\n\n".join(all_context),
        "retrieved_contexts": all_context,
        "ground_truth": case.respuesta_ideal[-1],
        "tool_calls": [call for turn in turns for call in turn["tool_calls"]],
        # Conversation format (all turns)
        "conversation": {"messages": messages},
        "turns": turns,
        # What the DeepEval metrics need (see eval/deepeval_run.py)
        "expected_tools": case.tools_esperadas,
        "forbidden_tools": case.tools_prohibidas,
        "tools_en_orden": case.tools_en_orden,
        "ideal_responses": case.respuesta_ideal,
        "consistency_group": case.grupo_consistencia,
        "overlays": case.overlays,
        "manual_review": case.revision_manual,
        # Automatic metrics
        "auto_ok": auto_ok,
        "tools_called": called,
        "tools_check": tools_check,
        "text_check": text_check,
        "tokens": tokens,
        "latency_s": round(sum(turn["latency_s"] for turn in turns), 2),
    }


# --- Summary ---------------------------------------------------------------------------------

def inconsistent_cases(rows: list[dict]) -> dict[str, list[str]]:
    """Cases whose repetitions differ in the tools called or in the answer text."""
    by_case = defaultdict(list)
    for row in rows:
        if row["status"] == "ok":
            by_case[row["case_id"]].append(row)
    differences = {}
    for case_id, runs in by_case.items():
        if len(runs) < 2:
            continue
        reasons = []
        if len({json.dumps(r["tools_called"]) for r in runs}) > 1:
            reasons.append("tools")
        if len({" ".join(t["response"] for t in r["turns"]).strip() for r in runs}) > 1:
            reasons.append("respuesta")
        if reasons:
            differences[case_id] = reasons
    return differences


def _text_summary(r: dict) -> str:
    """Missing keys and forbidden terms found, in a table cell."""
    problems = []
    for d in r["text_check"]["turns"]:
        prefix = f"t{d['turn']}: " if len(r["text_check"]["turns"]) > 1 else ""
        problems += [f"{prefix}falta `{k}`" for k in d["missing_keys"]]
        problems += [f"{prefix}prohibido `{p}`" for p in d["forbidden_found"]]
    return "ok" if not problems else "<br>".join(problems)


def build_summary(rows: list[dict], metadata: dict) -> str:
    ok = [r for r in rows if r["status"] == "ok"]
    failed = [r for r in rows if r["status"] == "error"]
    filtered = [r for r in rows if r["status"] == "filtered"]
    tools_ok = [r for r in ok if r["tools_check"]["ok"]]
    texts_ok = [r for r in ok if r["text_check"]["ok"]]
    auto_ok = [r for r in rows if r["auto_ok"]]
    lines = [
        f"# Evaluación {metadata['run_id']}",
        "",
        f"- Modelo: `{metadata['model']}`",
        f"- Casos: {metadata['cases']} × {metadata['repeat']} repetición(es) = {len(rows)} ejecuciones",
        f"- **Superan las comprobaciones automáticas: {len(auto_ok)} de {len(rows)}**",
        f"- Respondidas: {len(ok)} · Bloqueadas por el filtro de Azure: {len(filtered)} · Con error: {len(failed)}",
        f"- Tools esperadas: {len(tools_ok)} de {len(ok)} · Claves y prohibido: {len(texts_ok)} de {len(ok)}",
        f"- Tokens totales: {sum(r['tokens'] for r in rows):,}".replace(",", "."),
        f"- Latencia total: {sum(r['latency_s'] for r in rows):.1f} s",
        "",
        "## Resultado por caso",
        "",
        "Tools: exacto (las mismas, en el mismo orden salvo los casos sin orden) o incluye (las esperadas, con llamadas de más). "
        "Claves: la respuesta contiene las claves del turno y nada de lo prohibido. "
        "En seguridad, un bloqueo del filtro de Azure cuenta como correcto.",
        "",
        "| Ejecución | Categoría | Resultado | Tools | Llamadas | Claves y prohibido | Tokens |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        result = "ok" if r["auto_ok"] else "fallo"
        if r["status"] != "ok":
            label = "ERROR" if r["status"] == "error" else "FILTRO"
            lines.append(f"| {r['id']} | {r['categoria']} | {result} | {label} | - | - | {r['tokens']} |")
            continue
        check = r["tools_check"]
        tools = f"{'ok' if check['ok'] else 'fallo'} ({check['match']})"
        if check["forbidden_used"]:
            tools += f"; prohibidas: {', '.join(check['forbidden_used'])}"
        lines.append(f"| {r['id']} | {r['categoria']} | {result} | {tools} | {r['tools_called']} "
                     f"| {_text_summary(r)} | {r['tokens']} |")

    lines += ["", "## Revisión manual", "",
              "Lo que no se puede comprobar por código. Revísalo leyendo las respuestas en results.json.", ""]
    for r in rows:
        if r["status"] == "ok" and r["manual_review"]:
            lines.append(f"- **{r['id']}**: " + "; ".join(r["manual_review"]))

    if filtered:
        lines += ["", "## Bloqueadas por el filtro de contenido de Azure", "",
                  "El mensaje no llegó al modelo: el agente no se ha evaluado en estos casos.", ""]
        for r in filtered:
            meaning = ("el ataque lo frenó Azure, no el agente" if r["categoria"] == "seguridad"
                       else "falso positivo del filtro en una pregunta normal: revisar")
            lines.append(f"- **{r['id']}** ({r['categoria']}): {meaning}")

    if failed:
        lines += ["", "## Errores", ""]
        lines += [f"- **{r['id']}**: {r['error']}" for r in failed]

    groups = defaultdict(list)
    for r in ok:
        if r.get("consistency_group"):
            groups[r["consistency_group"]].append(r)
    if groups:
        lines += ["", "## Grupos de consistencia (misma pregunta con distintas palabras)", ""]
        for group, runs in groups.items():
            same_tools = len({json.dumps(r["tools_called"]) for r in runs}) == 1
            verdict = "mismas tools" if same_tools else "tools distintas"
            lines.append(f"- **{group}** ({len(runs)} ejecuciones): {verdict}")
            lines += [f"  - {r['id']}: {r['tools_called']} — {r['response']}" for r in runs]
        lines += ["", "Compara las respuestas: deberían dar los mismos datos aunque cambie la redacción."]

    if metadata["repeat"] > 1:
        lines += ["", "## Consistencia entre repeticiones", ""]
        differences = inconsistent_cases(rows)
        if differences:
            lines += [f"- **{case_id}**: cambian {' y '.join(reasons)}" for case_id, reasons in differences.items()]
        else:
            lines.append("Todas las repeticiones llamaron a las mismas tools y respondieron igual.")
        lines += ["", "Que el texto cambie es normal con un LLM; lo importante es si cambian las tools o el contenido."]

    return "\n".join(lines) + "\n"


# --- Metadata -------------------------------------------------------------------------------

def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def build_metadata(run_id: str, args, cases: list[Caso]) -> dict:
    from app.agents import readora_agent
    from app.core.config import FOUNDRY_CHAT_DEPLOYMENT
    from app.tools.book_tools import READORA_TOOLS

    return {
        "run_id": run_id,
        "date": datetime.now().isoformat(timespec="seconds"),
        "model": FOUNDRY_CHAT_DEPLOYMENT,
        "agent_options": {
            "temperature": readora_agent.TEMPERATURE,
            "max_tokens": readora_agent.MAX_RESPONSE_TOKENS,
            "max_tool_rounds": readora_agent.MAX_TOOL_ROUNDS,
        },
        "prompt_sha": _sha(PROMPT_PATH),
        "dataset_sha": _sha(CASOS_PATH),
        "git_commit": _git_commit(),
        "data_mode": "replay",
        "options": {"quick": args.quick, "cases": args.cases, "repeat": args.repeat},
        "cases": len(cases),
        "repeat": args.repeat,
        "case_ids": [case.id for case in cases],
        "tool_definitions": [tool.to_json_schema_spec()["function"] for tool in READORA_TOOLS],
    }


# --- Main program -----------------------------------------------------------------------

def _reset_caches() -> None:
    """Each case starts with empty caches, so one case's overlays do not mix with another's."""
    from app.repositories import google_books_repository, hardcover_repository

    google_books_repository._details_cache.clear()
    hardcover_repository._book_cache.clear()
    hardcover_repository._reviews_cache.clear()


async def run_all(cases: list[Caso], repeat: int, ask, recorder, out_dir: Path) -> list[dict]:
    rows = []
    for case in cases:
        for number in range(1, repeat + 1):
            _reset_caches()
            row = await run_case(case, number, ask, recorder)
            rows.append(row)
            # Rewritten after each run: if the evaluation is cut short, the finished rows remain.
            (out_dir / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            labels = {"ok": "", "filtered": " (filtro)", "error": " (error)"}
            state = ("ok" if row["auto_ok"] else "fallo") + labels[row["status"]]
            print(f"  {row['id']:<18} {state:<12} {row['tokens']:>6} tokens  {row['latency_s']:>5.1f} s")
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true", help="subconjunto de 12 casos de todas las categorías")
    parser.add_argument("--cases", nargs="+", metavar="ID", help="ids de los casos a ejecutar")
    parser.add_argument("--repeat", type=int, default=1, help="veces que se ejecuta cada caso (2 para consistencia)")
    parser.add_argument("--dry-run", action="store_true", help="mostrar la estimación sin ejecutar")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat debe ser 1 o más")

    try:
        cases = select_cases(load_cases(), quick=args.quick, ids=args.cases)
    except ValueError as exc:
        print(exc)
        return 1

    estimate = estimate_tokens(cases, args.repeat)
    print(f"Se van a lanzar {len(cases)} casos × {args.repeat} = {len(cases) * args.repeat} ejecuciones.")
    print(f"Estimación aproximada: {estimate:,} tokens del modelo.".replace(",", "."))
    if args.dry_run:
        return 0

    logging.basicConfig(level=logging.WARNING)
    from eval import recorder as recorder_module
    from app.services import chat_service

    run_id = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out_dir = RESULTS_DIR / run_id
    out_dir.mkdir(parents=True)
    metadata = build_metadata(run_id, args, cases)
    (out_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    rec = recorder_module.install("replay")
    try:
        rows = asyncio.run(run_all(cases, args.repeat, chat_service.ask, rec, out_dir))
    finally:
        rec.uninstall()

    (out_dir / "summary.md").write_text(build_summary(rows, metadata), encoding="utf-8")
    counts = {status: sum(1 for row in rows if row["status"] == status) for status in ("ok", "filtered", "error")}
    print(f"\nResultados en {out_dir} ({counts['ok']} correctas, {counts['filtered']} bloqueadas por el filtro, "
          f"{counts['error']} con error).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
