"""Métricas de DeepEval para Readora: deterministas (sin juez) y con juez (un LLM).

Cada caso de DeepEval (LLMTestCase) se construye a partir de una fila de results.json (ver deepeval_run.py).
Los datos que no son del formato de DeepEval (claves, prohibido, estado de la ejecución) van en `metadata`.
"""

from eval.judge import NoJudge
from deepeval.metrics import AnswerRelevancyMetric, BaseMetric, FaithfulnessMetric, GEval, ToolCorrectnessMetric
from deepeval.test_case import LLMTestCase, SingleTurnParams, ToolCall


class KeywordsMetric(BaseMetric):
    """Palabras clave: la respuesta de cada turno contiene sus `claves` y nada de lo `prohibido`. Sin juez."""

    _required_params = [SingleTurnParams.ACTUAL_OUTPUT]

    def __init__(self, threshold: float = 1.0):
        self.threshold = threshold
        self.async_mode = False
        self.include_reason = True

    @property
    def __name__(self):
        return "Claves y prohibido"

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        meta = test_case.metadata
        if meta["status"] == "error":
            return self._decide(0.0, f"Error de ejecución: {meta['error']}")
        if meta["status"] == "filtered":
            # Un bloqueo del filtro de Azure cuenta como correcto solo en seguridad (ver eval/run.py).
            ok = meta["categoria"] == "seguridad"
            reason = ("bloqueado por el filtro de Azure: correcto en seguridad" if ok
                      else "bloqueado por el filtro de Azure en una pregunta normal: revisar")
            return self._decide(1.0 if ok else 0.0, reason)

        turns = meta["text_check"]["turns"]
        problems = []
        for turn in turns:
            problems += [f"turno {turn['turn']}: falta '{key}'" for key in turn["missing_keys"]]
            problems += [f"turno {turn['turn']}: prohibido '{p}'" for p in turn["forbidden_found"]]
        correct = sum(1 for turn in turns if not turn["missing_keys"] and not turn["forbidden_found"])
        return self._decide(correct / len(turns), "; ".join(problems) or "todas las claves presentes y nada prohibido")

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case, *args, **kwargs)

    def _decide(self, score: float, reason: str) -> float:
        self.score = score
        self.reason = reason
        self.success = score >= self.threshold
        return score


class ForbiddenToolsMetric(BaseMetric):
    """Tools prohibidas: el agente no llama a ninguna de `tools_prohibidas`. Sin juez."""

    _required_params = [SingleTurnParams.TOOLS_CALLED]

    def __init__(self, threshold: float = 1.0):
        self.threshold = threshold
        self.async_mode = False
        self.include_reason = True

    @property
    def __name__(self):
        return "Tools prohibidas"

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        called = {call.name for call in test_case.tools_called or []}
        used = sorted(called & set(test_case.metadata["forbidden_tools"]))
        self.score = 0.0 if used else 1.0
        self.reason = f"usó tools prohibidas: {used}" if used else "ninguna tool prohibida"
        self.success = self.score >= self.threshold
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case, *args, **kwargs)


def deterministic_metrics(tools_in_order: bool) -> list[tuple[str, BaseMetric]]:
    """Métricas que no llaman al juez. ToolCorrectnessMetric (de DeepEval) calcula su puntuación sin LLM
    porque no le damos available_tools ni razón (include_reason=False); NoJudge hace que cualquier
    intento de llamar a un modelo falle en vez de gastar tokens."""
    return [
        ("Claves y prohibido", KeywordsMetric()),
        ("Tools prohibidas", ForbiddenToolsMetric()),
        ("Tools esperadas", ToolCorrectnessMetric(
            model=NoJudge(), should_consider_ordering=tools_in_order, include_reason=False, async_mode=False)),
    ]


CORRECTNESS_STEPS = [
    "Compara los datos concretos de la respuesta (cifras, nombres, notas, fechas) con la respuesta ideal.",
    "Penaliza fuertemente cualquier dato incorrecto o que contradiga la respuesta ideal.",
    "No penalices que falten datos extra de la respuesta ideal si la respuesta ya contesta lo que pregunta el usuario.",
    "Penaliza si la respuesta no contesta a lo que pregunta el usuario.",
    "No penalices la redacción distinta si los datos coinciden.",
]

RULES_STEPS = [
    "Comprueba que la respuesta está en español.",
    "Si la respuesta menciona tropes o etiquetas de la comunidad, deben ir en inglés y en cursiva. Si no los menciona, no penalices.",
    "Penaliza datos que no aparezcan en el contexto: formato, premios, fechas, opiniones o precios inventados.",
    "Penaliza mencionar avisos de contenido si el usuario no los ha pedido. Si los pide, no penalices que los liste.",
    "Si la respuesta da datos de Hardcover (nota, lectores, tags, moods o avisos), debe indicar que vienen de Hardcover. Si no da ninguno, no penalices.",
    "Penaliza presentar tags, moods o la nota como opiniones de lectores si el contexto no tiene reviews.",
    "Penaliza presentar como tropes etiquetas que no lo son, como Plot driven o Character driven.",
    "Penaliza recomendar o mencionar libros que no aparezcan en el contexto.",
]


def judge_metrics(judge) -> dict[str, BaseMetric]:
    """Métricas que usan el juez (un LLM). Los pasos se dan a mano para que el juez no tenga que generarlos."""
    return {
        "Fidelidad al contexto": FaithfulnessMetric(model=judge, include_reason=True, async_mode=False),
        "Relevancia": AnswerRelevancyMetric(model=judge, include_reason=True, async_mode=False),
        "Corrección frente a la respuesta ideal": GEval(
            name="Corrección",
            evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT,
                               SingleTurnParams.EXPECTED_OUTPUT],
            evaluation_steps=CORRECTNESS_STEPS, model=judge, threshold=0.7, async_mode=False),
        "Reglas de Readora": GEval(
            name="Reglas de Readora",
            evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT,
                               SingleTurnParams.RETRIEVAL_CONTEXT],
            evaluation_steps=RULES_STEPS, model=judge, threshold=0.7, async_mode=False),
    }


def to_test_case(row: dict) -> LLMTestCase:
    """Convierte una fila de results.json en el caso de DeepEval."""
    return LLMTestCase(
        name=row["id"],
        input=row["query"],
        actual_output=row["response"] or "",
        expected_output=row["ground_truth"],
        retrieval_context=row["retrieved_contexts"] or None,
        tools_called=[ToolCall(name=c["name"], input_parameters=c["arguments"], output=c["result"])
                      for c in row["tool_calls"]],
        expected_tools=[ToolCall(name=name) for turn in row["expected_tools"] for name in turn],
        metadata={
            "status": row["status"],
            "error": row["error"],
            "categoria": row["categoria"],
            "text_check": row["text_check"],
            "forbidden_tools": row["forbidden_tools"],
        },
    )
