"""核心流水线：把 LLM 分镜 → 图像 → TTS 串起来。

输出：一个结构化 project 目录
  output/<project>/
    script.json         # LLM 分镜（镜头、解说词、参考图 prompt）
    shots/               # 每镜一张参考图  ref_00.png ...
    voices/              # 每镜一段旁白 mp3  voice_00.mp3
    (video/ , subtitle.srt  后续由 ComfyUI 视频生成 + 合成阶段填充)

用法示例:
    python pipeline.py make "史记 李斯" --seconds 5
"""
from __future__ import annotations
import json, os, re, shutil, subprocess, sys
from pathlib import Path
from datetime import datetime
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from video_studio import config
from video_studio.clients import llm, image, tts

NOW = datetime.now().strftime("%Y%m%d_%H%M%S")

# ffprobe：环境变量 FFPROBE_PATH / PATH 中的 ffprobe；找不到则回退 "ffprobe"
_ffprobe_candidates = [os.environ.get("FFPROBE_PATH"), shutil.which("ffprobe")]
FFPROBE = next((c for c in _ffprobe_candidates if c and Path(c).exists()), "ffprobe")


def _audio_seconds(mp3_path) -> float:
    """返回音频实际时长（秒）；失败时按字数估。"""
    try:
        r = subprocess.run(
            [FFPROBE, "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(mp3_path)], capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout.strip():
            return max(float(r.stdout.strip()), 0.1)
    except Exception:
        pass
    return len(Path(mp3_path).stem) / 4.0  # 兜底按字疏散


# ---------------------------------------------------------------------------
# 1) LLM 分镜生成
# ---------------------------------------------------------------------------
SYSTEM = (
    "你是一名资深历史短视频编剧。请把给定的历史题材写成一支 4~8 镜的短视频分镜，"
    "并且**整篇旁白连起来必须是一篇连贯、完整、有起承转合的历史故事解说**，不能漏掉关键剧情。\n"
    "要求：\n"
    "1. 叙事结构：先设计完整故事线（起因→受辱/转折→隐忍蓄力→小高潮→最终结局），再按这个顺序切镜头；"
    "镜头之间要有清晰的时间推进和因果衔接，后一镜承接前一镜，读者能自然接上，不允许剧情跳跃或漏环。\n"
    "2. 每镜旁白 18~40 字，口语化、有代入感、得像一位说书人连续往下讲。\n"
    "3. 输出必须是纯 JSON，不要任何注释或 Markdown。\n"
    "4. JSON 结构：{\"title\":标题, \"character\":\"主角视觉描述\", "
    "\"shots\":[{\"narration\":旁白,\"image_prompt\":英文提示}]}\n"
    "5. character：<英文> 一句话精确定义主角长相/年龄/发型/服装/气质，用于整片保持同一角色，例如 "
    "\"a weathered 40-year-old Chinese king, topknot hairstyle, short beard, tattered grey cloth robe\"。\n"
    "6. 每个 image_prompt 都必须<b>以该 character 描述的同一主角为画面主体</b>，每镜主角出现且形象与 character 完全一致，"
    "只是所处的场景/剧情/机位不同。用英文、电影级：主体在场景 + 机位 + 光线 + 情绪，运动风格统一\"缓慢推镜头\"。\n"
    "7. narration 的总时长应能自然覆盖全部镜头；若题材情节多，宁可用更多镜头（最多 8 镜）也要把故事讲完整。\n"
    "8. 只返回 JSON 本身。"
)


def parse_script_json(text: str) -> dict:
    # 去掉可能的 ```json ... ``` 包裹或首尾说明
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if m:
        text = m.group(1)
    else:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            text = m.group(0)
    return json.loads(text)


def gen_script(topic: str) -> dict:
    raw = llm.chat(SYSTEM, f"历史题材：{topic}")
    return parse_script_json(raw)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def run_pipeline(topic: str, project: str | None = None):
    project = project or f"{re.sub(r'[^\w\u4e00-\u9fff]+', '_', topic)}_{NOW}"
    out = config.OUT / project
    (out / "shots").mkdir(parents=True, exist_ok=True)
    (out / "voices").mkdir(parents=True, exist_ok=True)

    print("1/3 生成分镜...")
    script = gen_script(topic)
    shots = script["shots"]
    print(f"   分镜 {len(shots)} 镜 -> {script.get('title', '无标题')}")

    character = script.get("character", "").strip()
    if len(character) > 200:
        character = character[:200]
    print(f"   主角描述: {character[:60] or '（未提供，用默认）'}")

    # 每镜画面必须出现同一主角 + 统一影视运动/风格配方（Fix B+D）
    MOTION = ("Camera: slow dolly push-in, cinematic film still, "
              "consistent character as reference, Chinese ancient-epic color grade")
    for s in shots:
        s["image_prompt"] = f"{s.get('image_prompt','').strip()}, {MOTION}"

    # 生成一张固定"主角身份卡"，作为每镜视频参考图之一（锁定人物一致性）
    print("1.5/3 生成主角身份参考图...")
    anchor_save = out / "shots" / "ref_anchor.png"
    anchor_prompt = (
        f"{character}. Front-facing shoulder-up shot, neutral background, "
        "even studio light, no text, same identity used as reference, film still. "
        "No other people in frame.")
    image.generate(anchor_prompt, size="2K", ratio="16:9", save=anchor_save)
    anchor = str(anchor_save)
    print(f"   锚点图: {Path(anchor_save).name}")

    print("2/3 生成各镜头参考图...")
    for i, s in enumerate(shots):
        save = out / "shots" / f"ref_{i:02d}.png"
        image.generate(s["image_prompt"], size="2K", ratio="16:9", save=save)
        s["ref_image"] = str(save)
        print(f"   镜头{i+1}: {Path(save).name}")

    print("3/3 生成各镜头配音...")
    for i, s in enumerate(shots):
        save = out / "voices" / f"voice_{i:02d}.mp3"
        tts.synthesize(s["narration"], save=save)
        s["voice"] = str(save)
        audio_sec = _audio_seconds(save)
        s["audio_sec"] = round(audio_sec, 2)
        print(f"   镜{i+1}: {Path(save).name}  TTS OK  {audio_sec:.1f}s")

    final = {
        "project": project,
        "topic": topic,
        "created": NOW,
        "scene_count": len(shots),
        "character": character,
        "anchor_image": anchor,
        "width": 1344,
        "height": 768,
        "length": 124,
        "steps": 20,
        "shots": shots,
        "ref_image_size": "match",
    }
    with (out / "project.json").open("w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)

    print(f"\n完成！项目清单: {out/'project.json'}")
    return final


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] == "make":
        run_pipeline(args[1])
    else:
        print(__doc__)