# CCTV Voice Mastering · 央视纪录片级 AI 配音与自动闪避母带调音台

> **嫌免费 Edge-TTS 读稿总是生硬、赶稿、一股塑料味？**  
> 这套全本地零成本声学母带工具把传了几十年的广播音频工程翻译成 Python DSP：**拆句切静音留气口 ＋ 四段广播 EQ ＋ 6% 非对称棚录早期反射 ＋ 120ms 前瞻侧链闪避 ＋ 双遍 `-14.0 LUFS` 广电响度母带**。  
> 同步附带 **本地可视化网页调音台（零额外 UI 依赖）**、**命令行 CLI** 与 **Claude Code / Cursor / Codex / Antigravity 开箱即用 AI Skill**。

![本地可视化网页调音台](docs/fig05_webui_console.jpg)

---

## 为什么直接用 Edge-TTS 总觉得「塑料」？

排查下来，绝大多数时候问题不在免费音色本身，而在四个被忽略的声学工程细节：

1. **整段赶稿、零气口**：默认 `5.4 字/秒` 连读，句间几乎没呼吸感。本项目逐句独立合成、裁掉 `<-48 dBFS` 死静音（保留 `35 ms` 自然柔边），再按纪录片节奏插入 `1.50 s` 片头破暗、`0.50 s` 幕内停顿、`1.15–1.60 s` 换镜呼吸，并自动吐出 30fps 整数帧 `timeline.json` 与 `.srt` 字幕。
2. **高频齿音发毛、贴耳干声**：串联四段广播 EQ（`75 Hz` 高通去闷 → `165 Hz +1.8 dB` 补男中音胸腔 → `3.1 kHz +1.6 dB` 提清晰咬字 → `6.8 kHz -2.2 dB` 压齿音），再叠加 `17 / 29 / 43 ms` 非对称立体声早期反射（`3.5 kHz` 低通，仅 `6%` 湿声），瞬间去掉 AI 干声味。
3. **人声与配乐在中频打架**：扫描人声包络，在旁白开口前 **`120 ms` 提前把配乐平滑压低 `-7.5 dB`**，同时在 `1800 Hz` 动态挖槽 `-2.5 dB` 让出人声主频段；停顿后 `480 ms` 配乐自然托起。
4. **外放响度不稳**：`ffmpeg` 双遍 `loudnorm` 锁死 **`-14.0 LUFS` / True Peak ≤ `-1.2 dBTP`**，手机、耳机、展厅大屏听感一致。

![实测波形对比](docs/fig01_four_flaws_diagnosis.jpg)
![四段广播 EQ 与 6% 棚录早期反射](docs/fig02_4band_eq_and_studio_air.jpg)
![120ms 前瞻侧链闪避包络](docs/fig03_120ms_sidechain_ducking_curve.jpg)

---

## 三种零门槛用法（30 秒上手）

### 前置依赖（仅 4 个轻量 Python 包 ＋ `ffmpeg`）
```bash
git clone https://github.com/waytosea-oss/cctv-voice-mastering.git
cd cctv-voice-mastering
pip install -r requirements.txt
# macOS 如未安装 ffmpeg：brew install ffmpeg
```

### 用法 1｜本地可视化网页调音台（推荐给剪辑师与展馆同行，不懂代码直接用）
```bash
python app.py
```
浏览器自动打开 `http://127.0.0.1:7860`：
- 贴入解说文案（或切到「上传已有干声 WAV」拖入自己录的/商用 TTS 干声）；
- 点选四档场景预设（**国宝纪录片 / 科技展馆 / 温情策展女声 / 清朗科普**）；
- 可选拖入一段配乐 MP3/WAV，调节闪避深度与目标响度；
- 点击 **「一键生成央视级母带」**，在线盲听对比并一键打包下载 `.zip`（含 `mix_master.wav`、`voice_master.wav`、`subtitles.srt`、`timeline.json`）。

### 用法 2｜装进 Claude Code / Cursor / Codex / Antigravity（直接喊中文口令）
把仓库里的 `skills/documentary-voice-mastering` 复制到你的 AI 工具技能目录：
```bash
# Claude Code
cp -r skills/documentary-voice-mastering ~/.claude/skills/

# Antigravity / 通用 agents skills
cp -r skills/documentary-voice-mastering ~/.agents/skills/

# Codex
cp -r skills/documentary-voice-mastering ~/.codex/skills/
```
之后在对话里直接说：**「央视配音，科技馆风，给这段文案配音并混入这段 BGM」**，AI 自动跑完母带与字幕。

### 用法 3｜命令行批处理（适合接入视频自动化流水线）
```bash
# 1) Edge-TTS 逐句合成 + 央视母带 + 配乐 120ms 自动闪避
python voice_mastering.py \
  --input examples/bronze_mirror_demo.json \
  --bgm your_bgm.mp3 \
  --preset heritage \
  --out-dir ./out

# 2) 外接自录干声 / 商用 TTS 干声，直接过四段广播 EQ + 6% 棚录反射 + 自动闪避
python voice_mastering.py \
  --voice-wav your_dry_voice.wav \
  --bgm your_bgm.mp3 \
  --preset tech_pavilion \
  --out-dir ./out
```

---

## 四档预设参数一览

| 预设 (`--preset`) | 适用场景 | 底层语音 | 语速 / 音高 | 高通 | 胸声 / 咬字 / 去齿音 EQ |
|---|---|---|---|---|---|
| `heritage`（默认） | 文博国宝、青铜器、历史纪录片 | `zh-CN-YunyangNeural` | `-6%` / `-2Hz` | `75 Hz` | `165 Hz (+1.8 dB)` / `3.1 kHz (+1.6 dB)` / `6.8 kHz (-2.2 dB)` |
| `tech_pavilion` | 高科技展馆提报片、大国重器 | `zh-CN-YunyangNeural` | `-2%` / `-1Hz` | `80 Hz` | `155 Hz (+1.4 dB)` / `3.4 kHz (+2.0 dB)` / `7.0 kHz (-2.0 dB)` |
| `warm_curator` | 人文艺术馆、书画非遗、温情导览 | `zh-CN-XiaoxiaoNeural` | `-6%` / `-1Hz` | `90 Hz` | `210 Hz (+1.4 dB)` / `3.2 kHz (+1.3 dB)` / `7.2 kHz (-2.5 dB)` |
| `science_story` | 科普动画、评测视频、青年叙事 | `zh-CN-YunxiNeural` | `-4%` / `-1Hz` | `80 Hz` | `175 Hz (+1.3 dB)` / `3.1 kHz (+1.5 dB)` / `6.9 kHz (-2.2 dB)` |

---

## 合规与开源说明

- 本仓库全部声学 DSP、网页调音台与 Skill 代码采用 **MIT License** 开源，可自由二次开发与商用。
- 内置默认的 `edge-tts` 调用微软 Edge 在线朗读接口，仅供个人学习、开源演示与原型测试；如需大规模商业发行，请使用 `--voice-wav` 模式或网页调音台的「上传已有干声」模式，接入自录干声或已获商用授权的 TTS 音源，同样可完整享用本项目的广播 EQ、棚录反射与 120ms 自动闪避母带链。

---

作者：**Tilo**（展馆策划人，公众号「Tilo的硅基生活」）
