"""Juez para las métricas de DeepEval que usan un LLM: el despliegue FOUNDRY_JUDGE_DEPLOYMENT de Foundry.

Conviene que el juez sea un modelo distinto del que responde (FOUNDRY_CHAT_DEPLOYMENT), para no
evaluarlo con el mismo modelo.

DeepEval llama a generate(prompt, schema). Si recibe un schema, devolvemos una instancia de ese
schema (validada con Pydantic); si no, el texto. Así no dependemos de OpenAI ni de su clave.
"""

from openai import OpenAI

from app.core.config import FOUNDRY_JUDGE_DEPLOYMENT, FOUNDRY_JUDGE_ENDPOINT, FOUNDRY_JUDGE_KEY
from deepeval.models import DeepEvalBaseLLM

JSON_HINT = "\n\nResponde solo con un objeto JSON válido."


class JudgeConfigError(Exception):
    """Falta configuración del juez (FOUNDRY_JUDGE_DEPLOYMENT)."""


class NoJudge(DeepEvalBaseLLM):
    """Modelo que no puede llamarse. Las métricas deterministas lo reciben para que DeepEval no busque OpenAI por defecto."""

    def __init__(self):
        super().__init__("sin juez")

    def load_model(self):
        return None

    def generate(self, *args, **kwargs):
        raise RuntimeError("Una métrica determinista ha intentado llamar al juez")

    async def a_generate(self, *args, **kwargs):
        raise RuntimeError("Una métrica determinista ha intentado llamar al juez")

    def get_model_name(self) -> str:
        return "sin juez"


class FoundryJudge(DeepEvalBaseLLM):
    def __init__(self, client=None, deployment: str | None = None):
        self.deployment = deployment or FOUNDRY_JUDGE_DEPLOYMENT
        if not self.deployment:
            raise JudgeConfigError("Falta FOUNDRY_JUDGE_DEPLOYMENT en el .env: pon el nombre del despliegue del juez")
        self.client = client or OpenAI(base_url=FOUNDRY_JUDGE_ENDPOINT, api_key=FOUNDRY_JUDGE_KEY)
        self.input_tokens = 0
        self.output_tokens = 0
        super().__init__(self.deployment)

    def load_model(self):
        return self.client

    def generate(self, prompt: str, schema=None):
        kwargs = {}
        if schema is not None:
            kwargs["response_format"] = {"type": "json_object"}
            prompt += JSON_HINT
        response = self.client.chat.completions.create(
            model=self.deployment,
            messages=[{"role": "user", "content": prompt}],
            **kwargs,
        )
        self._count(response)
        text = response.choices[0].message.content or ""
        return schema.model_validate_json(text) if schema is not None else text

    async def a_generate(self, prompt: str, schema=None):
        # Las métricas se miden en modo síncrono (async_mode=False): no hace falta un cliente asíncrono.
        return self.generate(prompt, schema)

    def get_model_name(self) -> str:
        return f"Foundry {self.deployment}"

    def _count(self, response) -> None:
        usage = getattr(response, "usage", None)
        if usage:
            self.input_tokens += usage.prompt_tokens or 0
            self.output_tokens += usage.completion_tokens or 0
