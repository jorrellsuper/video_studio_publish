"""ComfyUI 本地视频生成客户端 —— 通过 ComfyUI /api 驱动 MiniMax-H3 Ref2VA 视频生成。

ComfyUI 地址/目录可用环境变量覆盖，默认连本地 http://127.0.0.1:8188。
  COMFY_BASE_URL  - ComfyUI 的 API 地址（默认 http://127.0.0.1:8188）
  COMFY_ROOT      - ComfyUI 安装根目录（默认自动向上探测）
"""
from __future__ import annotations
import os, shutil, time
from pathlib import Path
import requests


def _comfy_root() -> Path:
    """/ComfyUI 根目录：环境变量优先，否则向上找含 main.py 的目录。"""
    env = os.environ.get("COMFY_ROOT")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent
    for p in [here, *here.parents]:
        if (p / "main.py").exists() or (p / "ComfyUI" / "main.py").exists():
            return p if (p / "main.py").exists() else p / "ComfyUI"
    return here.parent / "ComfyUI"  # 默认兜底


COMFY_ROOT  = _comfy_root()
INPUT_DIR   = COMFY_ROOT / "input"
OUTPUT_DIR  = COMFY_ROOT / "output"
BASE        = os.environ.get("COMFY_BASE_URL", "http://127.0.0.1:8188").rstrip("/")


class ComfyError(RuntimeError):
    pass


def _get(path: str, timeout: float = 30):
    r = requests.get(BASE + path, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _post(path: str, payload: dict, timeout: float = 60):
    r = requests.post(BASE + path, json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()


def is_running() -> bool:
    try:
        _get("/system_stats", timeout=5)
        return True
    except Exception:
        return False


def upload_ref(image_path) -> str:
    """把参考图复制进 ComfyUI input 目录，返回文件名。"""
    img = Path(image_path)
    dst = INPUT_DIR / img.name
    if not dst.exists() or dst.stat().st_size != img.stat().st_size:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(img, dst)
    return img.name


def _vaeloader_param() -> str:
    """返回 VAELoader 的必填输入参数名（vae_name / model_name 因版本而异）。"""
    info = _get("/object_info/VAELoader")
    req = info["VAELoader"]["input"]["required"]
    return list(req.keys())[0]


def build_prompt(prompt: str, ref_files: list[str],
                 width: int, height: int, length: int,
                 model_name: str, steps: int, seed: int,
                 ref_image_size: str = "match") -> dict:
    vp = _vaeloader_param()
    nodes: dict = {}
    refs: list[str] = []

    nodes["clip"] = {"class_type": "CLIPLoader",
                     "inputs": {"clip_name": "qwen3vl_text_encoder.safetensors", "type": "minimax"}}
    nodes["vae"] = {"class_type": "VAELoader",
                    "inputs": {vp: "minimax_h3_video_vae_fp16.safetensors"}}
    nodes["avae"] = {"class_type": "VAELoader",
                     "inputs": {vp: "minimax_h3_audio_vae_fp32.safetensors"}}
    nodes["unet"] = {"class_type": "UNETLoader",
                     "inputs": {"unet_name": model_name, "weight_dtype": "default"}}

    # 参考图（可多张）：固定主角锚 + 每镜场景图
    if not ref_files:
        raise ComfyError("Ref2VA 需要至少一张参考图")
    for i, f in enumerate(ref_files):
        key = f"ref_{i}"
        nodes[key] = {"class_type": "LoadImage", "inputs": {"image": f}}
        refs.append([key, 0])

    nodes["p_sol"] = {"class_type": "MiniMaxH3MemoryEfficientSolAttentionPatch",
                      "inputs": {"enabled": True, "tau": "1.00", "min_tokens": 4096,
                                 "strict": True, "thresh_type": "diag",
                                 "int8_qk": False, "int8_pv": False,
                                 "sink_conditioning": "exact_kv", "dense_blocks": "",
                                 "model": ["unet", 0]}}
    nodes["p_fus"] = {"class_type": "MiniMaxH3FusedModulation",
                      "inputs": {"enabled": True, "model": ["p_sol", 0]}}
    nodes["p_ffn"] = {"class_type": "MiniMaxH3ChunkFeedForward",
                      "inputs": {"enabled": True, "chunks": 4, "min_tokens": 8192,
                                 "model": ["p_fus", 0]}}
    nodes["cache"] = {"class_type": "EasyCache",
                      "inputs": {"reuse_threshold": 0.1, "start_percent": 0.15,
                                 "end_percent": 0.85, "verbose": False, "model": ["p_ffn", 0]}}
    model_in = "cache"

    nodes["minivideo"] = {"class_type": "MiniMaxH3ReferenceToVideo",
                          "inputs": {"clip": ["clip", 0], "vae": ["vae", 0],
                                     "audio_vae": ["avae", 0],
                                     "prompt": prompt, "width": width,
                                     "height": height, "length": length,
                                     "ref_image_size": ref_image_size,
                                     "ref_images": refs,
                                     "ref_videos": [], "ref_video_audios": [],
                                     "ref_audios": []}}
    nodes["noise"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
    nodes["sched"] = {"class_type": "BasicScheduler",
                      "inputs": {"model": [model_in, 0], "scheduler": "simple",
                                 "steps": steps, "denoise": 1.0}}
    nodes["guider"] = {"class_type": "BasicGuider",
                       "inputs": {"model": [model_in, 0], "conditioning": ["minivideo", 0]}}
    nodes["sampler"] = {"class_type": "KSamplerSelect",
                        "inputs": {"sampler_name": "res_multistep"}}
    nodes["sample"] = {"class_type": "SamplerCustomAdvanced",
                       "inputs": {"noise": ["noise", 0], "guider": ["guider", 0],
                                  "sampler": ["sampler", 0], "sigmas": ["sched", 0],
                                  "latent_image": ["minivideo", 1]}}
    nodes["vdec"] = {"class_type": "VAEDecode",
                     "inputs": {"samples": ["sample", 0], "vae": ["vae", 0]}}
    nodes["adec"] = {"class_type": "VAEDecodeAudio",
                     "inputs": {"samples": ["sample", 0], "vae": ["avae", 0]}}
    nodes["video"] = {"class_type": "CreateVideo",
                      "inputs": {"images": ["vdec", 0], "audio": ["adec", 0], "fps": 24.0}}
    nodes["save"] = {"class_type": "SaveVideo",
                     "inputs": {"video": ["video", 0], "filename_prefix": "auto_ref",
                                "format": "auto",
                                "format.codec": "auto"}}
    return nodes


def run_video(prompt: str, ref_path: str | None = None, ref_paths: list[str] | None = None,
              model_name: str = "minimax_h3_ref2va_dit_16g.safetensors",
              width: int = 1344, height: int = 768, length: int = 124,
              steps: int = 20, seed: int = 1, wait: bool = True,
              ref_image_size: str = "match",
              poll_interval: float = 5.0, timeout: float = 60 * 60) -> dict:
    if not is_running():
        raise ComfyError("ComfyUI 未运行，请先用 run_minimax_h3.bat 启动")

    # 收集参考图路径（优先 ref_paths，其次单个 ref_path）
    paths = []
    for p in (ref_paths or [ref_path]):
        if p and Path(p).exists():
            paths.append(p)
    if not paths:
        raise ComfyError("需要至少一张存在的参考图")

    ref_names = [upload_ref(p) for p in paths]
    nodes = build_prompt(prompt=prompt, ref_files=ref_names,
                         width=width, height=height, length=length,
                         model_name=model_name, steps=steps, seed=seed,
                         ref_image_size=ref_image_size)
    resp = _post("/prompt", {"prompt": nodes, "client_id": "auto_video_studio"})
    pid = resp["prompt_id"]
    if not wait:
        return {"prompt_id": pid, "pending": True}

    start = time.time()
    while True:
        time.sleep(poll_interval)
        hist = _get(f"/history/{pid}")
        if pid in hist:
            outputs = hist[pid].get("outputs", {})
            videos = []
            for o in outputs.values():
                # SaveVideo 输出存于 "images" 列表
                for v in o.get("images", []):
                    if isinstance(v, dict) and "filename" in v:
                        videos.append(str(OUTPUT_DIR / v["filename"]))
                for v in o.get("videos", []):
                    videos.append(str(OUTPUT_DIR / v["filename"] if isinstance(v, dict) else v))
            status = hist[pid].get("status", {})
            if status.get("status_str") == "error":
                msgs = status.get("messages", [])
                err = [m for m in msgs if m[0] == "execution_error"]
                raise ComfyError(f"生成失败: {err}")
            return {"prompt_id": pid, "videos": videos}
        if time.time() - start > timeout:
            raise ComfyError(f"生成超时 ({timeout:.0f}s)")