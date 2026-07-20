"""
A minimal agent loop replacing claude-agent-sdk's Agent/subagent system.
Groq's API is OpenAI-compatible, including function/tool calling — this
lets each "agent" still decide for itself when to search the web, write
to monday.com, etc., rather than us hardcoding the sequence.

Install: pip install groq
"""

import json
import time
from groq import Groq
import groq as groq_errors

import config

_client = Groq(api_key=config.GROQ_API_KEY)


_daily_total = 0


def _call_with_retry(**kwargs):
    """Groq's free tier has a low tokens-per-minute ceiling — many small
    sequential calls can still trip a 429 even when each call is small.
    Retry with backoff rather than crashing the whole pipeline."""
    global _daily_total
    for attempt in range(4):
        try:
            response = _client.chat.completions.create(**kwargs)
            used = response.usage.total_tokens if response.usage else 0
            _daily_total += used
            print(f"  [tokens: {used} this call, ~{_daily_total} so far this run]")
            return response
        except groq_errors.APIStatusError as e:
            if e.status_code == 429 and attempt < 3:
                wait = 20 * (attempt + 1)
                print(f"[Rate limited by Groq — waiting {wait}s before retry...]")
                time.sleep(wait)
                continue
            raise


def run_agent(system_prompt: str, user_message: str, tool_names: list[str],
              max_turns: int = 5) -> str:
    """
    Runs one agent turn to completion (possibly multiple tool calls) and
    returns its final text response.

    tool_names: subset of keys from tools.TOOL_REGISTRY this agent may use.
    Pass an empty list for pure-reasoning agents (e.g. scoring).
    """
    import tools  # local import avoids a circular import at module load time

    specs = [tools.TOOL_REGISTRY[name]["spec"] for name in tool_names]
    funcs = {name: tools.TOOL_REGISTRY[name]["fn"] for name in tool_names}

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    for _ in range(max_turns):
        kwargs = {
            "model": config.GROQ_MODEL,
            "messages": messages,
            "temperature": 0.3,
        }
        if specs:
            kwargs["tools"] = specs
            kwargs["tool_choice"] = "auto"
        response = _call_with_retry(**kwargs)
        msg = response.choices[0].message

        if not msg.tool_calls:
            return msg.content or ""

        # Record the assistant's tool-call request, then execute each tool
        # and feed results back before asking the model to continue.
        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in msg.tool_calls
            ],
        })

        for tc in msg.tool_calls:
            fn_name = tc.function.name
            try:
                args = json.loads(tc.function.arguments)
                result = funcs[fn_name](**args)
            except Exception as e:
                result = f"TOOL ERROR: {e}"
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "name": fn_name,
                "content": str(result)[:3000],  # keep context small — Groq free tier is 12k TPM
            })

    return "[Agent stopped: reached max tool-call turns without a final answer.]"