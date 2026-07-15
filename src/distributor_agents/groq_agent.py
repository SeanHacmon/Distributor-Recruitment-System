"""
A minimal agent loop replacing claude-agent-sdk's Agent/subagent system.
Groq's API is OpenAI-compatible, including function/tool calling — this
lets each "agent" still decide for itself when to search the web, write
to monday.com, etc., rather than us hardcoding the sequence.

Install: pip install groq
"""

import json
from groq import Groq

import config

_client = Groq(api_key=config.GROQ_API_KEY)


def run_agent(system_prompt: str, user_message: str, tool_names: list[str],
              max_turns: int = 8) -> str:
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
        response = _client.chat.completions.create(
            model=config.GROQ_MODEL,
            messages=messages,
            tools=specs if specs else None,
            tool_choice="auto" if specs else None,
            temperature=0.3,
        )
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
                "content": str(result)[:8000],  # keep context manageable
            })

    return "[Agent stopped: reached max tool-call turns without a final answer.]"