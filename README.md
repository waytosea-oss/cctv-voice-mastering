# CCTV Voice Mastering · 央视纪录片级 AI 配音与自动闪避母带调音台

> **嫌免费 Edge-TTS 读稿总是生硬、赶稿、一股塑料味？**  
> 这套全本地零成本声学母带工具把传了几十年的广播音频工程翻译成 Python DSP：**拆句切静音留气口 ＋ 四段广播 EQ ＋ 6% 非对称棚录早期反射 ＋ 120ms 前瞻侧链闪避 ＋ 双遍 `-14.0 LUFS` 广电响度母带**。  
> 同步附带 **本地可视化网页调音台（零额外 UI 依赖）**、**命令行 CLI** 与 **Claude Code / Cursor / Codex / Antigravity 开箱即用 AI Skill**。

![本地可视化网页调音台](docs/fig05_webui_console.jpg)

---

## 核心原理：靠大模型 AI 吗？没有 Agent 能用吗？

- **零大模型 API、零 Token，完全不需要 AI Agent！**
- 整套优化机制全部固化在本地 `voice_mastering.py` 的确定性规则与音频 DSP 算法里：没有 Claude Code / Antigravity 的普通用户，只需运行 `python app.py`，把一整段没分行的中文直接粘贴进本地网页调音台，点一下按钮即可跑完全套优化，并在页面实时看到每一句自动切分出的语速、音高和呼吸气口秒数。

### 四步纯本地自动调音引擎

1. **智能标点拆句 ＋ 呼吸气口尺**：即使贴入一整段无换行的长文，也会自动按 `。！？` 切句、按长句逗号拆意群（并对多语种声线加中文锚点守卫防误判），逐句裁掉 `<-48 dBFS` 死静音后，按标点轻重自动排间隔——逗号短换气（约 `0.44–0.54 s`）、分号／冒号转折停顿（约 `0.66 s`）、句号深呼吸（约 `0.98–1.10 s`）、省略号与换镜大留白（`1.15–1.45 s`）。
2. **起承转合语速与音高曲线**：不再整篇一个死速度到底——系统按句子在全文中的位置自动施加柔和的尾句渐慢与音高微沉（抒情女声档从 `-7%` 渐慢至 `-14%` 并带 `220 ms` 余弦柔收）。
3. **四段广播 EQ ＋ 棚录空气感**：串联高通去闷、胸腔厚度补偿、去高频齿音／去中高频塑料感（`2.95 kHz` 柔化）与非对称早期反射，把贴耳干声变成真实录音棚质感。
4. **120ms 前瞻侧链闪避 ＋ `-14.0 LUFS` 双遍母带**：扫描人声包络，在开口前 `120 ms` 提前平滑压低配乐（`-6.2 ~ -7.5 dB`）并在 `1800 Hz` 动态让位，遇到呼吸气口自动托起音乐，最终锁死广电响度标准。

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
| `warm_curator` | 人文艺术馆、书画非遗、温情导览 | `en-US-AvaMultilingualNeural` | `-7% ~ -14%` / `-1Hz ~ -3Hz` | `85 Hz` | `185 Hz (+2.2 dB)` / `2.95 kHz (-1.9 dB 去塑料)` / `6.6 kHz (-2.8 dB)` / `10.8 kHz (+1.8 dB 空气感)` |
| `science_story` | 科普动画、评测视频、青年叙事 | `zh-CN-YunxiNeural` | `-4%` / `-1Hz` | `80 Hz` | `175 Hz (+1.3 dB)` / `3.1 kHz (+1.5 dB)` / `6.9 kHz (-2.2 dB)` |

---

## 合规与开源说明

- 本仓库全部声学 DSP、网页调音台与 Skill 代码采用 **MIT License** 开源，可自由二次开发与商用。
- 内置默认的 `edge-tts` 调用微软 Edge 在线朗读接口，仅供个人学习、开源演示与原型测试；如需大规模商业发行，请使用 `--voice-wav` 模式或网页调音台的「上传已有干声」模式，接入自录干声或已获商用授权的 TTS 音源，同样可完整享用本项目的广播 EQ、棚录反射与 120ms 自动闪避母带链。

---

作者：**Tilo**（展馆策划人，公众号「Tilo的硅基生活」）
