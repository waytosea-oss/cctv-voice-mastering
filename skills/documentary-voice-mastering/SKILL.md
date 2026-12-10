---
name: documentary-voice-mastering
description: Generate CCTV-documentary-grade Chinese narration, frame-locked timelines, SRT subtitles, and broadcast -14 LUFS 120ms look-ahead sidechain-ducked mixes using local edge-tts (or external dry vocal WAV) + Python DSP + FFmpeg. Use whenever the user asks for "央视配音", "纪录片配音", "去AI干声", "去Edge-TTS塑料味", "配音自动闪避母带", or selects presets heritage / tech_pavilion / warm_curator / science_story.
---

# Documentary Voice Mastering Skill (`documentary-voice-mastering`)

Turn raw `Edge-TTS` (or any existing dry vocal WAV/MP3) into warm, studio-mastered Chinese documentary narration with automatic frame-locked `timeline.json`, `.srt` subtitles, and `-14.0 LUFS` sidechain-ducked BGM mixes.

## Quick Presets
- `heritage` (default — 国宝纪录片): `zh-CN-YunyangNeural` (`-6%` / `-2Hz`), `75 Hz` HPF, `165 Hz (+1.8 dB)`, `3100 Hz (+1.6 dB)`, `6800 Hz (-2.2 dB)`.
- `tech_pavilion` (科技展馆风): `zh-CN-YunyangNeural` (`-2%` / `-1Hz`), `80 Hz` HPF, `155 Hz (+1.4 dB)`, `3400 Hz (+2.0 dB)`, `7000 Hz (-2.0 dB)`.
- `warm_curator` (温情女声): `zh-CN-XiaoxiaoNeural` (`-6%` / `-1Hz`), `90 Hz` HPF, `210 Hz (+1.4 dB)`, `3200 Hz (+1.3 dB)`, `7200 Hz (-2.5 dB)`.
- `science_story` (清朗科普风): `zh-CN-YunxiNeural` (`-4%` / `-1Hz`), `80 Hz` HPF, `175 Hz (+1.3 dB)`, `3100 Hz (+1.5 dB)`, `6900 Hz (-2.2 dB)`.

## CLI Execution
```bash
# Edge-TTS + Documentary Mastering + Optional BGM 120ms Sidechain Ducking
python3 scripts/voice_mastering.py \
  --input script.txt \
  --preset heritage \
  --bgm bgm.mp3 \
  --out-dir ./out

# Master an existing recorded or commercial TTS dry vocal WAV directly
python3 scripts/voice_mastering.py \
  --voice-wav dry_vocal.wav \
  --preset heritage \
  --bgm bgm.mp3 \
  --out-dir ./out
```

## Outputs
- `voice_master.wav` (48 kHz / 24-bit broadcast vocal master, `-14.0 LUFS`)
- `mix_master.wav` (48 kHz / 24-bit look-ahead sidechain-ducked mix, `-14.0 LUFS`, if `--bgm` provided)
- `subtitles.srt` (exact sentence-locked subtitles)
- `timeline.json` (30fps integer-frame shot & line timing for Blender / non-linear editors)
