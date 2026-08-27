# AI 历史短视频全自动流水线（video_studio）

输入一个历史故事主题，自动帮你做成一条**带旁白解说 + 中文字幕 + 人物一致的中国古风短视频**。

```
输入主题 "历史故事：卧薪尝胆"
   │
   ▼
① LLM 写分镜（镜头数 + 每镜旁白 + 每镜画面提示词 + 统一主角描述）
   ▼
② 文生图（每镜参考图 + 1 张主角身份卡）
   ▼
③ TTS 配音（每镜一段旁白 mp3）
   ▼
④ ComfyUI 本地 GPU 生成每镜视频（MiniMax-H3 Ref2VA 图生视频）
   ▼
⑤ ffmpeg 合成：视频 + 旁白 + 烧字幕 = 成片 mp4
```

---

## 功能亮点

- **全自动**：一条命令 `make_video.py`，从文案到成片零手工。
- **人物一致性**：每镜喂「主角身份卡 + 场景图」双参考图，跨镜头主角稳定。
- **画面对齐字幕**：视频 prompt 用画面描述驱动，字幕由旁白决定，各司其职。
- **旁白连贯**：LLM 按完整故事线（起因→受辱→蓄力→高潮→结局）分镜，镜头之间因果承接。
- **每镜按时长**：视频长度按该镜旁白实际音频计算，不会把说话截断。

---

## 环境要求

| 项目 | 要求 |
|------|------|
| GPU | NVIDIA 显卡，**16GB 以上显存**（实测 RTX 5070 Ti） |
| 系统 | Windows / Linux |
| Python | 3.10+（建议 3.13） |
| ffmpeg | 需要安装并在 PATH（或设置 `FFMPEG_PATH`） |
| ComfyUI | 本地运行（默认 `http://127.0.0.1:8188`） |

### 还需要准备（外部组件，需自行安装/下载）
1. **ComfyUI**：启动到 `http://127.0.0.1:8188`。
2. **MiniMax-H3 视频模型**（放在 `ComfyUI/models/diffusion_models/`）：
   - `minimax_h3_ref2va_dit_16g.safetensors`（图生视频，主用）
   - （可选）`minimax_h3_fl2va_dit_16g.safetensors`
3. **CLIP / VAE**：`models/text_encoders/qwen3vl_text_encoder.safetensors`、
   `models/vae/minimax_h3_video_vae_fp16.safetensors`、`minimax_h3_audio_vae_fp32.safetensors`。
4. **Sol-Attention 节点**（可选加速）：`custom_nodes/ComfyUI-sol-attn`。
5. **两个云 API key**：
   - **Agnes**（分镜/文生图）
   - **SiliconFlow**（TTS 配音）

---

## 快速开始

### 1. 安装依赖
```bash
pip install -r requirements.txt
# 需要 ffmpeg（加入 PATH 或设 FFMPEG_PATH 环境变量）
```

### 2. 配置 API key
```bash
cp video_studio/.env.example video_studio/.env
# 编辑 video_studio/.env，填入真实 key
```

### 3. 启动 ComfyUI（可用你习惯的方式）
确认 `http://127.0.0.1:8188` 能访问。可用环境变量覆盖地址：
```bash
export COMFY_BASE_URL=http://127.0.0.1:8188    # 可选
```

### 4. 生成一条完整视频（一条命令）
```bash
python video_studio/make_video.py "历史故事：卧薪尝胆"
```
或分步：
```bash
# ① 生成分镜/参考图/配音
python video_studio/pipeline.py make "历史故事：卧薪尝胆"
# ② 用已有 project 生成视频并合成成片
python video_studio/generate_all.py "output/xxx/project.json"
```

产出：`video_studio/output/<项目名>/`，成片为 `<项目名>.mp4`。

---

## 可配置项（环境变量）

| 环境变量 | 默认 | 说明 |
|----------|------|------|
| `AGNES_API_KEY` | - | Agnes key（也可写 .env） |
| `SILICONFLOW_API_KEY` | - | SiliconFlow key（也可写 .env） |
| `COMFY_BASE_URL` | `http://127.0.0.1:8188` | ComfyUI API 地址 |
| `COMFY_ROOT` | 自动探测 | ComfyUI 根目录（input/output 所在） |
| `FFMPEG_PATH` | `ffmpeg`（PATH） | ffmpeg 可执行文件绝对路径 |
| `FFPROBE_PATH` | `ffprobe`（PATH） | ffprobe 可执行文件路径 |

---

## 项目结构

```
video_studio/
  config.py          # 读 .env / 环境变量，模型&端点
  clients/
    llm.py           # Agnes LLM 分镜
    image.py         # Agnes 文生图
    tts.py           # SiliconFlow 配音
  pipeline.py        # ① 分镜 → 参考图 → 配音，产出 project.json
  comfy_client.py    # ② 调 ComfyUI 生成视频（Ref2VA，多参考图）
  assemble.py        # ③ ffmpeg 拼接 + 烧字幕 = 成片
  generate_all.py    # ② + ③：对某 project 生成全部镜头视频并合成
  make_video.py      # ① + ② + ③：一条命令出成片（推荐入口）
  .env.example       # key 模板（复制为 .env）
```

---

## 已知注意点 / 常见坑

- **SaveVideo 的 format**：ComfyUI 0.33 的 `SaveVideo` 是嵌套 DynamicCombo，需传
  `format: "auto"` + `format.codec: "auto"` 两个 key，否则报 `missing 'format'`。
- **TTS voice 要带模型前缀**：`fnlp/MOSS-TTSD-v0.5:alex`，漏了会 400。
- **MiniMax 模型放 `diffusion_models/`**，不是 `checkpoints/`。
- **首次生成单镜头**要 EP 几分钟到十几分钟，属正常。
- 更多坑详见项目内 `verify_` 脚本注释 与 ComfyUI 社区实践。

## 局限 / 后续方向

- 分辨率 / 时长目前写死在 `pipeline.py`，可自行调整。
- `ref_image_size: "max"` 更高保真但更慢更吃显存。
- 更多参考视频 / 背景音乐可进一步扩展。

## License

[MIT](LICENSE)