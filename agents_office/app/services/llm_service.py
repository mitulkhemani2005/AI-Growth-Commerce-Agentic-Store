"""Office shares the guarded, local-only Nova model lane."""
import asyncio
import json
from pydantic import BaseModel, ConfigDict, Field
from backend.guardrails import audit
from typing import Any, Dict
from backend.config import AI_ENABLED
from backend.guardrails import guarded_prompt, safe_reply
from backend.llm_runtime import complete_chat, configured_model


class Assignment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    agent_slug: str
    task_summary: str = Field(min_length=1, max_length=500)
    needs_collaboration: bool = False


def allowed_assignment(call, choices):
    try:
        function = call["function"]
        if function["name"] != "assign_task":
            raise ValueError("Unsupported tool")
        args = Assignment.model_validate(json.loads(function["arguments"]))
        if args.agent_slug not in choices or not guarded_prompt(args.task_summary):
            raise ValueError("Invalid routing")
    except (TypeError, ValueError, KeyError):
        audit("rejected_tools")
        return False
    audit("allowed_tools")
    return True


def chat_completion(messages, model=None, temperature=0.2, max_tokens=512, tools=None,
                    api_base=None, api_key=None, **kwargs):
    if not AI_ENABLED:
        raise RuntimeError("Local AI is disabled.")
    clean = [messages[0]] if messages and messages[0].get("role") == "system" else []
    clean.extend(m for m in messages[-8:] if m.get("role") in {"user", "assistant", "tool"})
    if any(not guarded_prompt(m.get("content", "")) for m in clean if m.get("role") == "user"):
        raise ValueError("Use a short request without credentials or private instructions.")
    permitted = [t for t in (tools or []) if t["function"]["name"] == "assign_task"]
    response = complete_chat(model=configured_model(), messages=clean, tools=permitted,
                             temperature=min(0.6, max(0.0, temperature)), interactive=True,
                             max_tokens=max(64, min(600, max_tokens)))
    result = _parse_response(response, configured_model())
    allowed = {slug for t in permitted for slug in
               t["function"]["parameters"]["properties"]["agent_slug"]["enum"]}
    result["tool_calls"] = [call for call in (result["tool_calls"] or [])
                            if allowed_assignment(call, allowed)][:2]
    result["content"] = safe_reply(result["content"])
    return result


async def async_chat_completion(*args, **kwargs):
    return await asyncio.to_thread(chat_completion, *args, **kwargs)


def _parse_response(response: Any, model: str) -> Dict[str, Any]:
    """将 LiteLLM 响应解析为标准化 dict。"""
    choice = response.choices[0]
    usage = response.usage

    return {
        "content": choice.message.content or "",
        "tool_calls": (
            [tc.model_dump() for tc in choice.message.tool_calls]
            if choice.message.tool_calls
            else None
        ),
        "model": response.model or model,
        "usage": {
            "input_tokens": usage.prompt_tokens if usage else 0,
            "output_tokens": usage.completion_tokens if usage else 0,
            "total_tokens": usage.total_tokens if usage else 0,
        },
    }
