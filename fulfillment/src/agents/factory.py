import csv
from pathlib import Path

from guardrails.policy import Role

ROOT = Path(__file__).resolve().parents[2]
PROMPT = (ROOT / "src/prompts/system.md").read_text()
with (ROOT / "config/tools.csv").open() as stream:
    REGISTRY = {
        r["tool"]: frozenset(role for role in Role if r[role] == "ALLOW")
        for r in csv.DictReader(stream)
        if r["tool"] != "calculate_customer_profitability"
    }


def chat_model(settings, *, http_client=None):
    from langchain_openai import ChatOpenAI

    if (
        settings.llm_provider not in ("openai", "openai-compatible")
        or not settings.llm_model
        or not settings.llm_api_key
    ):
        raise ValueError("missing_model_configuration")
    if settings.llm_provider == "openai-compatible" and not settings.llm_base_url:
        raise ValueError("missing_endpoint")
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url or None,
        http_client=http_client,
        max_retries=1,
        timeout=25,
        temperature=0,
    )


def invoke_model(settings, messages, tools, *, http_client=None):
    model = chat_model(settings, http_client=http_client)
    if not tools:
        return model.invoke(messages)
    # Some compatible providers invent a field when forced to emit an empty object.
    required = all(tool["function"]["parameters"]["properties"] for tool in tools)
    return model.bind_tools(
        tools, parallel_tool_calls=False, tool_choice="required" if required else None
    ).invoke(messages)


def stream_answer(settings, messages):
    yield from chat_model(settings).stream(messages)
