"""SiliconFlow TTS — 文本转语音客户端 (返回二进制音频)."""
from __future__ import annotations
from pathlib import Path
import requests
from .. import config


def synthesize(text: str, voice: str | None = None,
               response_format: str = "mp3", speed: float = 1.0,
               save: str | Path | None = None) -> bytes:
    """合成语音，返回音频二进制。

    voice: 默认用模型默认音色；也可传 "fnlp/MOSS-TTSD-v0.5:alex" 等形式。
    save: 可选，若给路径则写入文件。
    """
    url = f"{config.SILICON_BASE}/audio/speech"
    headers = {
        "Authorization": f"Bearer {config.SILICONFLOW_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config.TTS_MODEL,
        "input": text,
        "response_format": response_format,
        "speed": speed,
        "voice": voice or f"{config.TTS_MODEL}:alex",
    }

    resp = requests.post(url, headers=headers, json=payload, timeout=180)
    resp.raise_for_status()

    if resp.headers.get("content-type", "").startswith("application/json"):
        # 出错时返回 JSON
        raise RuntimeError(f"TTS 返回 JSON 错误: {resp.text[:300]}")
    content = resp.content

    if save:
        p = Path(save)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
    return content