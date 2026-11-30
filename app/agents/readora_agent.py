"""Build the Readora agent with Microsoft Agent Framework.

Only chat_service should use this module; the rest of the app never touches the framework.
"""

from agent_framework import Agent
from agent_framework.openai import OpenAIChatCompletionClient

from app.core.config import FOUNDRY_CHAT_DEPLOYMENT, FOUNDRY_ENDPOINT, FOUNDRY_KEY
from app.prompts import load_readora_instructions
from app.tools.book_tools import READORA_TOOLS

TEMPERATURE = 0.2
MAX_RESPONSE_TOKENS = 500   # per model call, not for the whole conversation
MAX_TOOL_ROUNDS = 5         # model → tools → model loops before forcing an answer


class AgentConfigError(Exception):
    """Foundry configuration is missing."""


def create_client() -> OpenAIChatCompletionClient:
    if not (FOUNDRY_ENDPOINT and FOUNDRY_KEY and FOUNDRY_CHAT_DEPLOYMENT):
        raise AgentConfigError("Faltan FOUNDRY_ENDPOINT, FOUNDRY_KEY o FOUNDRY_CHAT_DEPLOYMENT")
    # FOUNDRY_ENDPOINT is the Azure OpenAI v1 endpoint (…openai.azure.com/openai/v1),
    # compatible with the OpenAI client when using the key.
    client = OpenAIChatCompletionClient(
        model=FOUNDRY_CHAT_DEPLOYMENT,
        api_key=FOUNDRY_KEY,
        base_url=FOUNDRY_ENDPOINT,
    )
    client.function_invocation_configuration["max_iterations"] = MAX_TOOL_ROUNDS
    return client


def create_agent(client=None) -> Agent:
    """Create the agent with the Readora tools and the instructions from app/prompts.

    A mock client can be passed in tests.
    """
    return Agent(
        client=client or create_client(),
        name="Readora",
        instructions=load_readora_instructions(),
        tools=READORA_TOOLS,
        default_options={"temperature": TEMPERATURE, "max_tokens": MAX_RESPONSE_TOKENS},
    )
