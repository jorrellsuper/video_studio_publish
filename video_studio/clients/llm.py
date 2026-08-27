"""Agnes 2.5 Flash — 文本/文案生成客户端 (OpenAI 兼容 chat completions)."""
from __future__ import annotations
import requests
from .. import config


def chat(system: str, user: str, temperature: float = 0.7,
         max_tokens: int = 2000) -> str:
    """调用 agnes-2.5-flash，返回纯文本回答。"""
    url = f"{config.AGNES_BASE}/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.AGNES_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config.LLM_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=180)
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]