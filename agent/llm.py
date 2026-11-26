"""Local model only: Ollama on 127.0.0.1. No other host can be configured."""

import json
import urllib.request

URL = "http://127.0.0.1:11434/api/chat"
MODEL = "qwen3:4b-instruct-2507-q4_K_M"


class LlmError(Exception):
    pass


def chat(messages: list[dict], schema: dict, seed: int = 1, temperature: float = 0.0,
         timeout: float = 90) -> dict:
    """One JSON object that follows `schema`; anything else is an error, never a guess."""
    body = json.dumps({"model": MODEL, "messages": messages, "format": schema, "stream": False,
                       "options": {"seed": seed, "temperature": temperature, "num_ctx": 4096,
                                   "num_predict": 400}}).encode()
    req = urllib.request.Request(URL, body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            doc = json.loads(json.load(r)["message"]["content"])
    except (OSError, ValueError, KeyError) as e:
        raise LlmError(type(e).__name__) from None
    if not isinstance(doc, dict):
        raise LlmError("shape")
    return doc
