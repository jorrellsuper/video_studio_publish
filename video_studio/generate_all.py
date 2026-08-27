"""一键全自动：把 project.json 的每镜（参考图+旁白）交给 ComfyUI 生成视频，
并把输出 mp4 路径写回 project.json，最后调用 assemble 合成成片。

用法: python generate_all.py <project.json> [--model ref2va|fl2va]
"""
from __future__ import annotations
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from video_studio import comfy_client as cc
from video_studio import assemble


def generate(project_json: str | Path, model_name: str = "minimax_h3_ref2va_dit_16g.safetensors"):
    pj = Path(project_json)
    data = json.loads(pj.read_text(encoding="utf-8"))
    shots = data["shots"]

    # 主角锚点图：全片统一身份参考（Fix C 关键）
    anchor_img = data.get("anchor_image")
    if not (anchor_img and Path(anchor_img).exists()):
        anchor_img = None
    ref_size = data.get("ref_image_size", "match")

    for i, s in enumerate(shots):
        scene_img = s.get("ref_image")
        # Fix A: 视频 prompt 用画面描述（而非旁白），并在末尾体现同一角色
        vprompt = s.get("image_prompt", "") or s.get("narration", "")
        vprompt = vprompt.strip()
        vprompt += " Animate the scene with natural motion; keep the identity of the same character as in the reference image."
        if not scene_img or not Path(scene_img).exists():
            print(f"镜头{i+1}: 缺少参考图，跳过")
            continue
        # 每镜时长按该镜旁白实际音频决定帧数（24fps，才能把话讲完，避免截断）
        audio_sec = s.get("audio_sec") or (len(s.get("narration", "")) / 4.0)
        frame_len = max(int(round(audio_sec * 24)), 124)
        # Fix C: 参考图 = [主角锚点图] + [本镜场景图]
        refs = ([anchor_img] if anchor_img else []) + [scene_img]
        print(f"--- 镜头{i+1}/{len(shots)}: {s.get('narration','')[:14]}…  len={frame_len}fs/{audio_sec:.1f}s refx{len(refs)}")
        try:
            result = cc.run_video(
                prompt=vprompt, ref_paths=refs,
                model_name=model_name,
                width=data.get("width", 1344) or 1344,
                height=data.get("height", 768) or 768,
                length=frame_len,
                steps=data.get("steps", 20) or 20,
                ref_image_size=ref_size,
                seed=1 + i, wait=True, timeout=7200,
            )
            videos = result.get("videos", [])
            if videos:
                s["video"] = videos[0]
                print(f"   完成 -> {videos[0]}")
            else:
                print(f"   警告: 未返回视频产物")
        except Exception as e:
            print(f"   失败: {type(e).__name__}: {e}")
            raise

    pj.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n全部镜头已生成，开始合成成片...")
    return assemble.assemble(pj)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    m = "minimax_h3_ref2va_dit_16g.safetensors"
    if "--model" in sys.argv:
        mi = sys.argv.index("--model")
        if sys.argv[mi + 1] == "fl2va":
            m = "minimax_h3_fl2va_dit_16g.safetensors"
    generate(sys.argv[1], model_name=m)