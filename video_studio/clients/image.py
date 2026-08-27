"""Agnes Image 2.1 Flash — 文生图/图生图客户端."""
from __future__ import annotations
from pathlib import Path
import requests
from .. import config


def generate(prompt: str, size: str = "2K", ratio: str = "16:9",
             save: str | Path | None = None) -> bytes:
    """文生图并下载，返回图片二进制。

    save: 可选，若给路径则同时写入文件。
    """
    url = f"{config.AGNES_BASE}/images/generations"
    headers = {
        "Authorization": f"Bearer {config.AGNES_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config.IMAGE_MODEL,
        "prompt": prompt,
        "size": size,
        "ratio": ratio,
        "extra_body": {"response_format": "url"},
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=300)
    resp.raise_for_status()
    data = resp.json()
    img_url = data["data"][0]["url"]

    img = requests.get(img_url, timeout=120)
    img.raise_for_status()
    content = img.content

    if save:
        p = Path(save)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
    return content