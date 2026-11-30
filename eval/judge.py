"""Judge for the DeepEval metrics that use an LLM: Foundry's FOUNDRY_JUDGE_DEPLOYMENT deployment.

The judge should be a different model from the one that answers (FOUNDRY_CHAT_DEPLOYMENT), so the
model is not evaluated by itself.

DeepEval calls generate(prompt, schema). If it receives a schema, we return an instance of that
schema (validated with Pydantic); otherwise, the text. This way we do not depend on OpenAI or its key.
"""

from openai import OpenAI

from app.core.config import FOUNDRY_JUDGE_DEPLOYMENT, FOUNDRY_JUDGE_ENDPOINT, FOUNDRY_JUDGE_KEY
from deepeval.models import DeepEvalBaseLLM

JSON_HINT = "\n\nResponde solo con un objeto JSON válido."


class JudgeConfigError(Exception):
    """Judge configuration is missing (FOUNDRY_JUDGE_DEPLOYMENT)."""


class NoJudge(DeepEvalBaseLLM):
    """A model that cannot be called. Deterministic metrics receive it so DeepEval does not look for OpenAI by default."""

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
        # Metrics are measured in synchronous mode (async_mode=False): an async client is not needed.
        return self.generate(prompt, schema)

    def get_model_name(self) -> str:
        return f"Foundry {self.deployment}"

    def _count(self, response) -> None:
        usage = getattr(response, "usage", None)
        if usage:
            self.input_tokens += usage.prompt_tokens or 0
            self.output_tokens += usage.completion_tokens or 0
