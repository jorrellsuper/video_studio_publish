"""成片合成：把 N 段视频片段 + N 段旁白 mp3 + 字幕拼接成完整短视频。

前置：project.json 的每个 shots[i] 已有 "video"（comfy_client.run_video 输出）和 "voice"。

用法: python assemble.py <project.json> [输出.mp4]
ffmpeg：可用环境变量 FFMPEG_PATH 指定，否则在 PATH 里查找 ffmpeg/ffmpeg.exe。
"""
from __future__ import annotations
import json, os, shutil, subprocess, sys
from pathlib import Path

PKG = Path(__file__).resolve().parent          # video_studio 包目录
OUT_DIR = PKG / "output"
WORKDIR = OUT_DIR / "_work"

_ffmpeg_candidates = [
    os.environ.get("FFMPEG_PATH"),
]
_which = shutil.which("ffmpeg")
if _which:
    _ffmpeg_candidates.append(_which)
FFMPEG = next((c for c in _ffmpeg_candidates if c and Path(c).exists()), "ffmpeg")


def _ff(args, cwd=None) -> None:
    r = subprocess.run([FFMPEG, "-y", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg 失败:\n" + r.stderr[-900:])


def _ts(sec) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _write_srt(shots, out) -> None:
    lines, idx, t = [], 1, 0.0
    for s in shots:
        dur = float(s.get("audio_sec") or s.get("duration", 5.0))
        lines += [str(idx), f"{_ts(t)} --> {_ts(t + dur)}", s["narration"].strip(), ""]
        idx += 1
        t += dur
    Path(out).write_text("\n".join(lines), encoding="utf-8")


def assemble(project_json: str | Path, out: str | Path | None = None):
    data = json.loads(Path(project_json).read_text(encoding="utf-8"))
    shots = data["shots"]

    missing = [i for i, s in enumerate(shots)
               if not (s.get("video") and Path(s["video"]).exists()
                       and s.get("voice") and Path(s["voice"]).exists())]
    if missing:
        print(f"镜头 {missing} 缺 video 或 voice 文件；请先对每镜调用 comfy_client.run_video")
        print("并把输出的 mp4 路径写入 project.json 的 shots[i].video")
        return None

    WORKDIR.mkdir(parents=True, exist_ok=True)
    out_path = Path(out) if out else Path(project_json).parent / (data["topic"] + ".mp4")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # 1) 每镜：视频 + 旁白 => 统一 h264/aac（旁白作音轨）
    parts = []
    for i, s in enumerate(shots):
        part = WORKDIR / f"part_{i:02d}.mp4"
        _ff(["-i", s["video"], "-i", s["voice"],
             "-map", "0:v:0", "-map", "1:a:0",
             "-c:v", "libx264", "-crf", "20", "-preset", "fast", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-ar", "44100", "-ac", "2",
             "-shortest", str(part)])
        parts.append(part)

    # 2) concat 合并
    concat_file = WORKDIR / "list.txt"
    concat_file.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    merged = WORKDIR / "merged.mp4"
    _ff(["-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(merged)])

    # 3) 烧录字幕（在 WORKDIR 内用相对路径，规避 windows 路径转义）
    srt = WORKDIR / "subs.srt"
    _write_srt(shots, srt)
    final_tmp = WORKDIR / "final_tmp.mp4"
    r = subprocess.run(
        [FFMPEG, "-y", "-i", str(merged), "-vf", "subtitles=subs.srt",
         "-c:v", "libx264", "-crf", "20", "-preset", "fast", "-c:a", "copy", str(final_tmp)],
        cwd=str(WORKDIR), capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("字幕烧录失败:\n" + r.stderr[-1500:])

    shutil.move(str(final_tmp), str(out_path))
    total = sum(float(s.get("audio_sec") or s.get("duration", 5.0)) for s in shots)
    print(f"\n成片: {out_path}")
    print(f"共 {len(shots)} 个镜头, 总时长约 {total:.0f}s")
    return out_path


if __name__ == "__main__":
    if len(sys.argv) < 2 or not Path(sys.argv[1]).exists():
        print(__doc__)
        sys.exit(1)
    assemble(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)