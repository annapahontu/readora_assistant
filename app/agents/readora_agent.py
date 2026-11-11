"""Construcción del agente de Readora con Microsoft Agent Framework.

Solo chat_service debe usar este módulo; el resto de la app nunca toca el framework.
"""

from agent_framework import Agent
from agent_framework.openai import OpenAIChatCompletionClient

from app.core.config import FOUNDRY_CHAT_DEPLOYMENT, FOUNDRY_ENDPOINT, FOUNDRY_KEY
from app.prompts import load_readora_instructions
from app.tools.book_tools import READORA_TOOLS

TEMPERATURE = 0.2
MAX_RESPONSE_TOKENS = 500   # por cada llamada al modelo, no por la conversación entera
MAX_TOOL_ROUNDS = 5         # vueltas modelo → tools → modelo antes de forzar una respuesta


class AgentConfigError(Exception):
    """Falta configuración de Foundry."""


def create_client() -> OpenAIChatCompletionClient:
    if not (FOUNDRY_ENDPOINT and FOUNDRY_KEY and FOUNDRY_CHAT_DEPLOYMENT):
        raise AgentConfigError("Faltan FOUNDRY_ENDPOINT, FOUNDRY_KEY o FOUNDRY_CHAT_DEPLOYMENT")
    # FOUNDRY_ENDPOINT es el endpoint v1 de Azure OpenAI (…openai.azure.com/openai/v1),
    # compatible con el cliente de OpenAI usando la clave.
    client = OpenAIChatCompletionClient(
        model=FOUNDRY_CHAT_DEPLOYMENT,
        api_key=FOUNDRY_KEY,
        base_url=FOUNDRY_ENDPOINT,
    )
    client.function_invocation_configuration["max_iterations"] = MAX_TOOL_ROUNDS
    return client


def create_agent(client=None) -> Agent:
    """Crea el agente con las tools de Readora y las instrucciones de app/prompts.

    Se puede pasar un cliente simulado en las pruebas.
    """
    return Agent(
        client=client or create_client(),
        name="Readora",
        instructions=load_readora_instructions(),
        tools=READORA_TOOLS,
        default_options={"temperature": TEMPERATURE, "max_tokens": MAX_RESPONSE_TOKENS},
    )
