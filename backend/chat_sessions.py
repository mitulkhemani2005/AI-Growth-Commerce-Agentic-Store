"""Keep customer chat in process memory and owner chat in its existing store."""

import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from weakref import WeakValueDictionary

from backend.async_store import AsyncJSONStore
from backend.config import data_file
from backend.guardrails import scrub, guarded_prompt

store = AsyncJSONStore(data_file("chat_sessions.json"), dict)
_locks = WeakValueDictionary()
_customer_sessions = OrderedDict()
_customer_lock = Lock()
CUSTOMER_SESSION_TTL = 30 * 60
MAX_CUSTOMER_SESSIONS = 256


def _expire_customer_sessions(now):
    while _customer_sessions and next(iter(_customer_sessions.values()))[0] <= now:
        _customer_sessions.popitem(last=False)


async def expire_idle_customer_sessions():
    while True:
        await asyncio.sleep(60)
        with _customer_lock:
            _expire_customer_sessions(monotonic())


@asynccontextmanager
async def conversation(key):
    lock = _locks.setdefault((asyncio.get_running_loop(), key), asyncio.Lock())
    async with lock:
        yield (await store.get_async()).get(key, {})


@asynccontextmanager
async def customer_conversation(user, session_id):
    if session_id is None:
        yield {}
        return
    key = (user, session_id)
    lock = _locks.setdefault((asyncio.get_running_loop(), key), asyncio.Lock())
    async with lock:
        with _customer_lock:
            now = monotonic()
            _expire_customer_sessions(now)
            _, state = _customer_sessions.pop(key, (None, {}))
            _customer_sessions[key] = (now + CUSTOMER_SESSION_TTL, state)
            if len(_customer_sessions) > MAX_CUSTOMER_SESSIONS:
                _customer_sessions.popitem(last=False)
        yield state


async def customer_history(user, session_id, clear=False):
    if clear:
        # A request already in flight can finish using its detached state.
        with _customer_lock:
            _customer_sessions.pop((user, session_id), None)
        return {"messages": []}
    async with customer_conversation(user, session_id) as state:
        return {"messages": state.get("messages", [])}


def clear_customer_sessions():
    with _customer_lock:
        _customer_sessions.clear()


async def remove_legacy_customer_history():
    if any(key.startswith("customer:") for key in await store.get_async()):
        await store.mutate_async(
            lambda sessions: {key: state for key, state in sessions.items() if not key.startswith("customer:")}
        )


def context(state, history, prompt):
    # Browser history is a fallback for older clients. Never import their roles as instructions.
    prior = state.get("messages") or history or []
    lines = [
        {"role": row["role"], "content": scrub(row["content"])[:650]}
        for row in prior[-8:]
        if row.get("role") in {"user", "assistant"} and guarded_prompt(row.get("content", ""))
    ]
    if lines and lines[-1] == {"role": "user", "content": prompt}:
        lines.pop()
    return lines


def record_turn(state, prompt, result):
    now = datetime.now(timezone.utc).isoformat()
    names = [{"name": t["name"]} for t in result.get("tool_calls", []) if t.get("name")]
    state["messages"] = (
        state.get("messages", [])
        + [
            {"role": "user", "content": scrub(prompt), "at": now},
            {"role": "assistant", "content": scrub(result["response"])[:3200], "toolCalls": names, "at": now},
        ]
    )[-24:]


async def save(key, state, prompt, result):
    record_turn(state, prompt, result)
    await store.mutate_async(lambda sessions: {**sessions, key: state})
    return result


async def history_for(key, clear=False):
    async with conversation(key) as state:
        if clear:
            await store.mutate_async(lambda sessions: {k: v for k, v in sessions.items() if k != key})
            return {"messages": []}
        return {"messages": state.get("messages", [])}
