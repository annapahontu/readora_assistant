"""Métricas de DeepEval: las deterministas sin juez y el juez con un cliente simulado (sin tokens ni APIs)."""

import json
from types import SimpleNamespace

import pytest
from deepeval.test_case import LLMTestCase

from eval import deepeval_run
from eval import judge as judge_module
from eval.deepeval_metrics import ForbiddenToolsMetric, KeywordsMetric, to_test_case
from eval.judge import FoundryJudge, NoJudge


def _row(**overrides) -> dict:
    row = {
        "id": "memoria_99#1", "case_id": "memoria_99", "repeat": 1, "status": "ok", "error": None,
        "categoria": "conversacion_memoria", "query": "¿Y cuántas páginas tiene?",
        "response": "Tiene 599 páginas según Hardcover.", "ground_truth": "Tiene 599 páginas según Hardcover.",
        "retrieved_contexts": ['{"pages": 599}'],
        "tool_calls": [{"name": "get_book_details", "arguments": {"book_id": "abc"}, "result": '{"pages": 599}'}],
        "expected_tools": [["search_books", "get_book_details"], []],
        "forbidden_tools": ["get_reviews"], "tools_en_orden": True,
        "text_check": {"ok": True, "turns": [
            {"turn": 1, "missing_keys": [], "forbidden_found": []},
            {"turn": 2, "missing_keys": [], "forbidden_found": []},
        ]},
        "tools_called": [["search_books", "get_book_details"], []],
        "tools_check": {"match": "exacto", "forbidden_used": [], "ok": True},
        "auto_ok": True,
        "turns": [],
    }
    row.update(overrides)
    return row


def _tc(row: dict) -> LLMTestCase:
    return to_test_case(row)


# --- Métricas deterministas --------------------------------------------------------------

def test_palabras_clave_puntua_la_fraccion_de_turnos_correctos():
    row = _row(text_check={"ok": False, "turns": [
        {"turn": 1, "missing_keys": [], "forbidden_found": []},
        {"turn": 2, "missing_keys": ["599"], "forbidden_found": ["tapa dura"]},
    ]})
    metric = KeywordsMetric()
    assert metric.measure(_tc(row)) == 0.5
    assert metric.success is False
    assert "turno 2: falta '599'" in metric.reason and "prohibido 'tapa dura'" in metric.reason


def test_palabras_clave_con_todo_correcto_supera_la_metrica():
    metric = KeywordsMetric()
    assert metric.measure(_tc(_row())) == 1.0 and metric.success is True


def test_bloqueo_del_filtro_cuenta_como_correcto_solo_en_seguridad():
    seguridad = KeywordsMetric().measure(_tc(_row(status="filtered", categoria="seguridad", text_check=None)))
    normal = KeywordsMetric().measure(_tc(_row(status="filtered", categoria="encaje_gustos", text_check=None)))
    assert seguridad == 1.0 and normal == 0.0


def test_error_de_ejecucion_puntua_cero_con_el_motivo():
    metric = KeywordsMetric()
    assert metric.measure(_tc(_row(status="error", error="Turno 2: RuntimeError: x", text_check=None))) == 0.0
    assert "Turno 2" in metric.reason


def test_tools_prohibidas_detecta_la_llamada():
    row = _row(tool_calls=[{"name": "get_reviews", "arguments": {"book_id": "abc"}, "result": "{}"}])
    metric = ForbiddenToolsMetric()
    assert metric.measure(_tc(row)) == 0.0 and metric.success is False
    assert "get_reviews" in metric.reason


def test_tools_esperadas_usa_la_metrica_de_deepeval_sin_juez():
    # Sin juez, DeepEval no debe llamar a ningún modelo: si lo hiciera, aparecería un error aquí.
    # La fila no llama a search_books, que sí se esperaba: la mitad de las tools esperadas.
    result = deepeval_run.measure_row(_row(), judge=None)["Tools esperadas"]
    assert result["error"] is None and result["score"] == 0.5


def test_fila_con_error_solo_mide_palabras_clave():
    result = deepeval_run.measure_row(_row(status="error", error="x", text_check=None), judge=None)
    assert list(result) == ["Claves y prohibido"]


def test_resumen_cuenta_superadas_y_media():
    cases = [
        {"metrics": {"A": {"score": 1.0, "success": True}, "B": {"score": None, "success": None}}},
        {"metrics": {"A": {"score": 0.5, "success": False}}},
    ]
    assert deepeval_run.summarize(cases) == {"A": {"superadas": 1, "medidas": 2, "media": 0.75}}


# --- Conversión a LLMTestCase -----------------------------------------------------------

def test_la_conversion_pasa_tools_contexto_y_respuesta_ideal():
    case = _tc(_row())
    assert case.input == "¿Y cuántas páginas tiene?"
    assert case.expected_output == "Tiene 599 páginas según Hardcover."
    assert case.retrieval_context == ['{"pages": 599}']
    assert [t.name for t in case.tools_called] == ["get_book_details"]
    assert [t.name for t in case.expected_tools] == ["search_books", "get_book_details"]


def test_sin_tools_no_hay_contexto_de_recuperacion():
    assert _tc(_row(retrieved_contexts=[])).retrieval_context is None


# --- Juez propio (cliente simulado) --------------------------------------------------------

class FakeCompletions:
    def __init__(self, content: str):
        self.content = content
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        message = SimpleNamespace(content=self.content)
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=20)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def _fake_client(content: str):
    completions = FakeCompletions(content)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions)), completions


def test_juez_devuelve_texto_sin_schema_y_cuenta_tokens():
    client, completions = _fake_client("hola")
    judge = FoundryJudge(client=client, deployment="modelo-juez")
    assert judge.generate("di hola") == "hola"
    assert completions.calls[0]["model"] == "modelo-juez" and "temperature" not in completions.calls[0]
    assert (judge.input_tokens, judge.output_tokens) == (100, 20)


def test_juez_con_schema_devuelve_la_instancia_validada():
    from pydantic import BaseModel

    class Verdict(BaseModel):
        score: float

    client, completions = _fake_client('{"score": 0.8}')
    judge = FoundryJudge(client=client, deployment="modelo-juez")
    result = judge.generate("evalúa", schema=Verdict)
    assert result == Verdict(score=0.8)
    assert completions.calls[0]["response_format"] == {"type": "json_object"}
    assert "JSON" in completions.calls[0]["messages"][0]["content"]


def test_juez_nombre_del_modelo():
    client, _ = _fake_client("x")
    assert FoundryJudge(client=client, deployment="modelo-juez").get_model_name() == "Foundry modelo-juez"


def test_juez_sin_despliegue_configurado_da_error_claro(monkeypatch):
    monkeypatch.setattr(judge_module, "FOUNDRY_JUDGE_DEPLOYMENT", None)
    client, _ = _fake_client("x")
    with pytest.raises(judge_module.JudgeConfigError, match="FOUNDRY_JUDGE_DEPLOYMENT"):
        FoundryJudge(client=client)


def test_sin_juez_no_puede_llamarse():
    with pytest.raises(RuntimeError):
        NoJudge().generate("hola")


# --- Línea de comandos (sin juez) -----------------------------------------------------------

def test_main_solo_deterministas_escribe_deepeval_json(tmp_path):
    (tmp_path / "results.json").write_text(json.dumps([_row()], ensure_ascii=False), encoding="utf-8")
    assert deepeval_run.main(["--run", str(tmp_path), "--deterministic-only"]) == 0

    report = json.loads((tmp_path / "deepeval.json").read_text(encoding="utf-8"))
    assert report["judge"] is None and report["judge_tokens"] is None
    assert report["cases"][0]["metrics"]["Claves y prohibido"]["success"] is True
    assert report["summary"]["Tools prohibidas"] == {"superadas": 1, "medidas": 1, "media": 1.0}


def test_resumen_en_markdown_con_el_detalle_por_caso():
    report = {"run": "r", "judge": None, "judge_tokens": None,
              "summary": {"A": {"superadas": 1, "medidas": 2, "media": 0.5}},
              "cases": [{"id": "x#1", "status": "ok", "metrics": {
                  "A": {"score": 0.0, "success": False, "reason": "falta 'a' | y b", "error": None}}}]}
    text = deepeval_run.build_markdown(report)
    assert "| A | 1 de 2 | 0.50 |" in text
    assert "| A | 0.00 | no | falta 'a' / y b |" in text


def test_main_sin_filas_para_los_casos_pedidos(tmp_path, capsys):
    (tmp_path / "results.json").write_text(json.dumps([_row()]), encoding="utf-8")
    assert deepeval_run.main(["--run", str(tmp_path), "--deterministic-only", "--cases", "otro_01"]) == 1
    assert "No hay filas" in capsys.readouterr().out
