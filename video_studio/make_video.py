"""一键成片：给定历史主题，一步到位生成带旁白+字幕的完整短视频。

流程：LLM分镜 → 参考图 → 配音 → ComfyUI生成视频 → ffmpeg合成成片。

用法（在仓库根目录执行）：
    python video_studio/make_video.py "历史故事：卧薪尝胆"

可选参数：
    --model fl2va   使用 FL2VA 模型（默认 ref2va）
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from video_studio import config, pipeline, generate_all


def main(argv: list[str]):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    topic = argv[0]

    model = "minimax_h3_ref2va_dit_16g.safetensors"
    if "--model" in argv:
        i = argv.index("--model")
        if argv[i + 1] == "fl2va":
            model = "minimax_h3_fl2va_dit_16g.safetensors"

    print("=" * 60)
    print(f"① 主题文案 + 参考图 + 配音：{topic}")
    print("=" * 60)
    data = pipeline.run_pipeline(topic)
    project_json = config.OUT / data["project"] / "project.json"

    print("\n" + "=" * 60)
    print(f"② 生成 {data['scene_count']} 镜视频（ComfyUI）+ 合成成片")
    print("   每镜约 5-10 分钟 GPU，请耐心等待")
    print("=" * 60)
    out_path = generate_all.generate(project_json, model_name=model)
    if out_path:
        print("\n🎬 成片已生成:", out_path)
    else:
        print("\n⚠️  合成未完成，请查看上面日志")


if __name__ == "__main__":
    main(sys.argv[1:])