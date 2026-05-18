"""Optional LLM backends for synthesizing draft replies to unreplied threads.
Disabled by default. Two backends supported: OpenAI and Anthropic. Both speak
HTTPS directly so no extra dependency is required."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Literal


Backend = Literal["openai", "anthropic"]


SYSTEM_PROMPT = """You write short, plain reply drafts that sound like the user.

Rules:
- Tight, plain prose. No em dashes. No marketing fluff. No "Happy to help!"-style filler.
- One subject line. Keep it under 60 chars and don't lead with Re: (Gmail handles that).
- Body: 2-5 short sentences. Address the most recent message in the thread.
- Never invent facts, links, dates, prices, or names.
- Match the recipient's register: if they were casual, be casual; if formal, be formal.

Return ONLY JSON like:
{"subject": "...", "body": "..."}

Do not include any text outside the JSON object.
"""


@dataclass(frozen=True)
class Draft:
    subject: str
    body: str


def _extract_json(text: str) -> dict:
    start = text.find("{")
    if start == -1:
        raise ValueError(f"no JSON object in LLM output: {text[:200]!r}")
    return json.loads(text[start:])


def _post_json(url: str, headers: dict[str, str], payload: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8', errors='ignore')[:500]}")


def synthesize(
    backend: Backend,
    api_key: str,
    model: str,
    thread_context: str,
) -> Draft:
    prompt = (
        "Recent thread context (oldest to newest, ending with the message you should reply to):\n\n"
        f"{thread_context}\n\n"
        "Draft a reply now."
    )
    if backend == "openai":
        data = _post_json(
            "https://api.openai.com/v1/chat/completions",
            {"Authorization": f"Bearer {api_key}"},
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.3,
                "response_format": {"type": "json_object"},
            },
        )
        text = data["choices"][0]["message"]["content"]
    elif backend == "anthropic":
        data = _post_json(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            {
                "model": model,
                "max_tokens": 1024,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        # Anthropic returns content as a list of blocks; concatenate text blocks.
        blocks = data.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    else:
        raise ValueError(f"unknown LLM backend: {backend}")

    parsed = _extract_json(text)
    return Draft(
        subject=str(parsed.get("subject") or "").strip(),
        body=str(parsed.get("body") or "").strip(),
    )


def resolve_api_key(env_var: str) -> str:
    key = os.environ.get(env_var, "").strip()
    if not key:
        raise ValueError(
            f"LLM synthesis enabled but ${env_var} is empty. Export it in your shell or your launchd plist."
        )
    return key
