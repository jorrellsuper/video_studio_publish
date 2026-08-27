"""video_studio 配置：API key 从 .env 读取。
约定：key 放在仓库内的 .env（AGNES_API_KEY / SILICONFLOW_API_KEY）。
也支持直接用环境变量覆盖。doc/*.txt 仅作接口参考，不再作为 key 来源。
"""
from __future__ import annotations
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent   # E:\ComfyUI
ENV_FILE = Path(__file__).resolve().parent / ".env"
OUT = Path(__file__).resolve().parent / "output"


def _load_dotenv(path: Path) -> None:
    """极简 .env 加载：每行 KEY=VALUE，跳过空行与 # 注释。覆盖 os.environ（不覆盖已存在的）。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


_load_dotenv(ENV_FILE)

# key 来源优先级：已存在的环境变量 > .env
AGNES_KEY = os.environ.get("AGNES_API_KEY", "")
SILICONFLOW_KEY = os.environ.get("SILICONFLOW_API_KEY", "")

# Endpoints
AGNES_BASE = "https://api.agnes-ai.cn/v1"
SILICON_BASE = "https://api.siliconflow.cn/v1"

# 模型
LLM_MODEL = "agnes-2.5-flash"
IMAGE_MODEL = "agnes-image-2.1-flash"
TTS_MODEL = "fnlp/MOSS-TTSD-v0.5"   # 可选：FunAudioLLM/CosyVoice2-0.5B


def verify_keys():
    print("Agnes key   :", "OK" if AGNES_KEY else "MISSING（未在 .env / 环境变量找到）")
    print("SiliconFlow :", "OK" if SILICONFLOW_KEY else "MISSING（未在 .env / 环境变量找到）")


if __name__ == "__main__":
    verify_keys()