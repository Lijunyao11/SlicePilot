"""A constrained, optional chat-completions planner. No raw examples leave the process."""

import json
import os

import httpx
from pydantic import BaseModel, ConfigDict


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: str
    target: str


def choose_with_model(observations: dict) -> Choice:
    endpoint = os.environ.get("SLICEPILOT_BASE_URL", "").rstrip("/")
    model = os.environ.get("SLICEPILOT_MODEL", "")
    if not endpoint or not model:
        raise ValueError("missing model configuration")
    url = httpx.URL(endpoint)
    if url.scheme != "https" and not (
        url.scheme == "http" and url.host in {"localhost", "127.0.0.1", "::1"}
    ):
        raise ValueError("use HTTPS or loopback")
    headers = {}
    if token := os.environ.get("SLICEPILOT_API_KEY"):
        headers["Authorization"] = f"Bearer {token}"
    prompt = (
        "You investigate paired eval regressions. Choose a single next action from allowed. "
        "Prefer evidence for severe regressions first. cases inspects sample losses, symptoms "
        "counts blanks and identical predictions. Consider previous observations. "
        'Reply ONLY with JSON {"tool":"cases","target":"T01"} using an allowed pair.'
    )
    response = httpx.post(
        endpoint + "/chat/completions",
        headers=headers,
        timeout=12.0,
        follow_redirects=False,
        json={
            "model": model,
            "temperature": 0,
            "max_tokens": 128,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(observations)},
            ],
        },
    )
    response.raise_for_status()
    return Choice.model_validate_json(response.json()["choices"][0]["message"]["content"])
