#!/usr/bin/env python3
"""
CCTV Voice Mastering — Zero-Cost Broadcast-Grade Chinese Documentary Voiceover & Mastering CLI.

Turns raw Edge-TTS (or your own recorded / commercial TTS dry vocal WAV) into
warm, broadcast-ready documentary narration with:
  - Sentence splitting & digital silence trimming (35ms natural breath edges)
  - Documentary narrative pacing + frame-locked timeline.json & SRT subtitles
  - 4-band broadcast vocal EQ (HPF + chest warmth + diction clarity + de-essing)
  - 6% asymmetric 3-tap studio early reflections (17 / 29 / 43 ms, 3.5 kHz LPF)
  - 120ms look-ahead sidechain ducking (-7.5 dB) + 1800 Hz dynamic mid-scoop (-2.5 dB)
  - Two-pass EBU R128 loudness normalization (-14.0 LUFS / True Peak <= -1.2 dBTP)

License: MIT
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
import numpy as np
from scipy import signal
import soundfile as sf

SR = 48000

PRESETS = {
    "heritage": {
        "label": "国宝纪录片 · 央视男中音",
        "desc": "博物馆文物、青铜器、历史人文纪录片",
        "voice": "zh-CN-YunyangNeural",
        "rate": "-6%",
        "pitch": "-2Hz",
        "hpf_hz": 75.0,
        "eq": [(165.0, 1.8, 1.1), (3100.0, 1.6, 1.3), (6800.0, -2.2, 2.2)],
        "booth_wet": 1.0,
        "clause_split_cjk": 24,
        "rhythm_scale": 1.00,
        "cadence_span_pct": 3,
        "cadence_pitch_hz": 1,
        "intra_gap_default": 0.48,
        "duck_db_default": -7.5,
        "duck_release_s": 0.48,
    },
    "tech_pavilion": {
        "label": "科技展馆 · 大国重器男声",
        "desc": "高科技展厅提报片、工业制造、数字孪生",
        "voice": "zh-CN-YunyangNeural",
        "rate": "-2%",
        "pitch": "-1Hz",
        "hpf_hz": 80.0,
        "eq": [(155.0, 1.4, 1.1), (3400.0, 2.0, 1.3), (7000.0, -2.0, 2.2)],
        "booth_wet": 0.85,
        "clause_split_cjk": 24,
        "rhythm_scale": 0.88,
        "cadence_span_pct": 2,
        "cadence_pitch_hz": 1,
        "intra_gap_default": 0.44,
        "duck_db_default": -7.5,
        "duck_release_s": 0.45,
    },
    "warm_curator": {
        "label": "人文策展 · 温情女声",
        "desc": "艺术馆、书画非遗、城市温度与品牌叙事（意群渐慢留白＋近讲暖声母带）",
        "voice": "en-US-AvaMultilingualNeural",
        "rate": "-7%",
        "pitch": "-1Hz",
        "hpf_hz": 85.0,
        "eq": [
            (185.0, 2.2, 1.0),
            (2950.0, -1.9, 1.3),
            (6600.0, -2.8, 2.2),
            (10800.0, 1.8, 0.8),
        ],
        "booth_wet": 1.0,
        "tube_drive": 1.18,
        "refl_lpf": 3100.0,
        "reflections": [(21.0, 0.042, 0.028), (36.0, 0.024, 0.036), (54.0, 0.018, 0.016)],
        "lyrical_arc": True,
        "clause_split_cjk": 10,
        "rhythm_scale": 1.12,
        "cadence_span_pct": 7,
        "cadence_pitch_hz": 2,
        "intra_gap_default": 0.54,
        "duck_db_default": -6.2,
        "duck_release_s": 0.62,
    },
    "science_story": {
        "label": "清朗科普 · 青年叙事男声",
        "desc": "科普动画、科技评测、青少年互动展项",
        "voice": "zh-CN-YunxiNeural",
        "rate": "-4%",
        "pitch": "-1Hz",
        "hpf_hz": 80.0,
        "eq": [(175.0, 1.3, 1.1), (3100.0, 1.5, 1.3), (6900.0, -2.2, 2.2)],
        "booth_wet": 0.90,
        "clause_split_cjk": 22,
        "rhythm_scale": 0.95,
        "cadence_span_pct": 3,
        "cadence_pitch_hz": 1,
        "intra_gap_default": 0.46,
        "duck_db_default": -7.0,
        "duck_release_s": 0.48,
    },
}


def find_ffmpeg() -> str:
    for cand in (
        shutil.which("ffmpeg"),
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        "/usr/bin/ffmpeg",
    ):
        if cand and os.path.exists(cand):
            return cand
    raise FileNotFoundError("ffmpeg not found. Please install ffmpeg and ensure it is on PATH.")


def find_edge_tts_cmd() -> list[str]:
    py_dir = Path(sys.executable).parent
    for name in ("edge-tts", "edge-tts.exe"):
        cand = py_dir / name
        if cand.exists():
            return [str(cand)]
    found = shutil.which("edge-tts")
    if found:
        return [found]
    return [sys.executable, "-m", "edge_tts"]


def biquad_peaking(f0: float, gain_db: float, q: float, sr: int = SR):
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / sr
    alpha = math.sin(w0) / (2.0 * q)
    b0 = 1.0 + alpha * A
    b1 = -2.0 * math.cos(w0)
    b2 = 1.0 - alpha * A
    a0 = 1.0 + alpha / A
    a1 = -2.0 * math.cos(w0)
    a2 = 1.0 - alpha / A
    return np.array([b0, b1, b2]) / a0, np.array([1.0, a1 / a0, a2 / a0])


def parse_script_input(input_path: str | None, inline_text: str | None):
    """Return normalized list of shot dicts: [{"shot": 1, "shot_id": "S01", "lines": [(id, text), ...]}]."""
    shots = []
    if inline_text:
        # Support either '||'/'|' shorthand or normal multi-line paragraphs
        if "||" in inline_text or "|" in inline_text:
            blocks = [b.strip() for b in inline_text.split("||") if b.strip()]
            idx = 1
            for s_i, blk in enumerate(blocks, 1):
                items = [x.strip() for x in blk.split("|") if x.strip()]
                lines = []
                for txt in items:
                    lines.append((f"L{idx:02d}", txt))
                    idx += 1
                if lines:
                    shots.append({"shot": s_i, "shot_id": f"S{s_i:02d}", "lines": lines})
            return shots
        raw_lines = inline_text.splitlines()
    else:
        assert input_path and os.path.exists(input_path), f"Input script not found: {input_path}"
        if input_path.lower().endswith(".json"):
            data = json.load(open(input_path, encoding="utf-8"))
            if isinstance(data, dict) and "shots" in data:
                idx = 1
                for s_i, s in enumerate(data["shots"], 1):
                    lines = []
                    for ln in s.get("lines", []):
                        if isinstance(ln, dict):
                            lid = ln.get("id", f"L{idx:02d}")
                            txt = ln["text"].strip()
                        else:
                            lid, txt = f"L{idx:02d}", str(ln).strip()
                        if txt:
                            lines.append((lid, txt))
                            idx += 1
                    if lines:
                        shots.append({
                            "shot": int(s.get("shot", s_i)),
                            "shot_id": s.get("shot_id", f"S{s_i:02d}"),
                            "lines": lines,
                        })
                return shots
            if isinstance(data, list):
                by_shot = {}
                for idx, item in enumerate(data, 1):
                    s_num = int(item.get("shot", idx))
                    lid = item.get("id", f"L{idx:02d}")
                    txt = item["text"].strip()
                    if txt:
                        by_shot.setdefault(s_num, []).append((lid, txt))
                for s_num in sorted(by_shot):
                    shots.append({"shot": s_num, "shot_id": f"S{s_num:02d}", "lines": by_shot[s_num]})
                return shots
            raise ValueError("Unsupported JSON script schema.")
        raw_lines = open(input_path, encoding="utf-8").read().splitlines()

    cur = []
    idx = 1
    s_i = 1
    for raw in raw_lines:
        s = raw.strip()
        if not s:
            if cur:
                shots.append({"shot": s_i, "shot_id": f"S{s_i:02d}", "lines": cur})
                s_i += 1
                cur = []
            continue
        if s.startswith("#") or s.startswith("<!--"):
            continue
        s = re.sub(r"^[-*•]\s+", "", s)
        if s:
            cur.append((f"L{idx:02d}", s))
            idx += 1
    if cur:
        shots.append({"shot": s_i, "shot_id": f"S{s_i:02d}", "lines": cur})
    return shots


MANDARIN_ANCHOR_RE = re.compile(
    r"[的了着过里在是想那这几灯钓顺刚云处实东车风门见观听问间开会后们个说还从往让把被给没很更最]"
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _is_safe_lyrical_clause(seg: str, require_mandarin_anchor: bool) -> bool:
    cjk_n = len(CJK_RE.findall(seg))
    if cjk_n < 6:
        return False
    if require_mandarin_anchor and not MANDARIN_ANCHOR_RE.search(seg):
        return False
    return True


def _merge_safe_clauses(raw_clauses: list[str], require_mandarin_anchor: bool) -> list[str]:
    merged: list[str] = []
    buf = ""
    for seg in raw_clauses:
        buf = (buf + seg) if buf else seg
        if _is_safe_lyrical_clause(buf, require_mandarin_anchor):
            merged.append(buf)
            buf = ""
    if buf:
        if merged:
            merged[-1] += buf
        else:
            merged.append(buf)
    if len(merged) > 1 and not _is_safe_lyrical_clause(merged[-1], require_mandarin_anchor):
        merged[-2] += merged.pop()
    return merged


def smart_segment_shots(
    shots: list[dict], preset_cfg: dict, require_mandarin_anchor: bool = False
) -> list[dict]:
    """Zero-Agent deterministic segmentation: split raw paragraphs at sentence marks and long sentences at clauses."""
    clause_thresh = int(preset_cfg.get("clause_split_cjk", 24))
    expanded = []
    idx = 1
    for s in shots:
        shot_segs: list[str] = []
        for _, text in s["lines"]:
            # 1) Split multi-sentence unformatted paragraphs at sentence-ending punctuation
            sents = [
                p.strip()
                for p in re.findall(r"[^。！？…]+(?:[。！？…]+['\"”’」』）)]*|$)", text)
                if p.strip()
            ]
            if not sents:
                sents = [text.strip()]
            # 2) Split overly long sentences (or poetic lines in warm_curator) at internal clause marks
            for sent in sents:
                if len(CJK_RE.findall(sent)) > clause_thresh and re.search(r"[，；：—]", sent):
                    clauses = [
                        p.strip()
                        for p in re.findall(r"[^，；：—]+(?:[，；：—]+|$)", sent)
                        if p.strip()
                    ]
                    shot_segs.extend(_merge_safe_clauses(clauses, require_mandarin_anchor))
                else:
                    shot_segs.append(sent)

        if require_mandarin_anchor and len(shot_segs) > 1:
            shot_segs = _merge_safe_clauses(shot_segs, require_mandarin_anchor=True)

        new_lines = []
        for seg in shot_segs:
            new_lines.append((f"L{idx:02d}", seg))
            idx += 1
        expanded.append({
            "shot": s["shot"],
            "shot_id": s["shot_id"],
            "lines": new_lines,
        })
    return expanded


def compute_punct_gap(text: str, intra_gap: float, rhythm_scale: float = 1.0) -> float:
    """Deterministic punctuation-weighted breath interval (zero LLM needed)."""
    s = re.sub(r"[\s'\"”’」』）)]+$", "", text.strip())
    if s.endswith("…") or s.endswith("..."):
        return round(max(intra_gap, 1.15 * rhythm_scale), 3)
    if s.endswith(("。", "！", "？", "!", "?")):
        return round(max(intra_gap, 0.98 * rhythm_scale), 3)
    if s.endswith(("；", "：", "—", ";", ":")):
        return round(max(intra_gap, 0.66 * rhythm_scale), 3)
    return round(intra_gap, 3)


def trim_and_normalize_mono(data: np.ndarray, lyrical: bool = False) -> np.ndarray:
    if data.ndim > 1:
        data = np.mean(data, axis=1)
    thresh = 10.0 ** (-48.0 / 20.0)
    active = np.where(np.abs(data) > thresh)[0]
    if len(active) > 0:
        pad_lead = int(0.035 * SR)
        pad_tail = int((0.055 if lyrical else 0.035) * SR)
        i0 = max(0, int(active[0]) - pad_lead)
        i1 = min(len(data), int(active[-1]) + pad_tail)
        trimmed = data[i0:i1].copy()
    else:
        trimmed = data.copy()
    if lyrical:
        fn_in = min(int(0.015 * SR), len(trimmed) // 4)
        fn_out = min(int(0.045 * SR), len(trimmed) // 3)
        if fn_in > 1:
            trimmed[:fn_in] *= np.linspace(0.0, 1.0, fn_in)
        if fn_out > 1:
            trimmed[-fn_out:] *= 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fn_out)))
    else:
        fn = min(int(0.012 * SR), len(trimmed) // 4)
        if fn > 1:
            trimmed[:fn] *= np.linspace(0.0, 1.0, fn)
            trimmed[-fn:] *= np.linspace(1.0, 0.0, fn)
    rms = float(np.sqrt(np.mean(trimmed ** 2))) + 1e-12
    return np.clip(trimmed * (10.0 ** (-20.0 / 20.0) / rms), -0.95, 0.95)


def synth_and_trim_lines(shots, tts_dir, voice, rate, pitch, edge_tts_cmd, ffmpeg_bin, preset_cfg: dict):
    os.makedirs(tts_dir, exist_ok=True)
    measured = {}
    lyrical_arc = bool(preset_cfg.get("lyrical_arc", False))
    span_r = int(preset_cfg.get("cadence_span_pct", 3))
    span_p = int(preset_cfg.get("cadence_pitch_hz", 1))
    total_lines = sum(len(s["lines"]) for s in shots)
    base_r = int(str(rate).replace("%", "").strip())
    base_p = int(str(pitch).replace("Hz", "").strip())
    line_idx = 0
    for s in shots:
        for lid, text in s["lines"]:
            if lyrical_arc:
                frac = line_idx / max(1, total_lines - 1)
                dr = int(round(span_r * (frac ** 1.15)))
                dp = int(round(span_p * frac))
            else:
                if total_lines >= 2 and line_idx == total_lines - 1:
                    dr, dp = span_r, span_p
                elif total_lines >= 3 and line_idx == total_lines - 2:
                    dr, dp = 1, 0
                else:
                    dr, dp = 0, 0
            line_rate = f"{base_r - dr:+d}%"
            line_pitch = f"{base_p - dp:+d}Hz"

            mp3_p = os.path.join(tts_dir, f"{lid}.mp3")
            wav_p = os.path.join(tts_dir, f"{lid}.wav")
            cmd = edge_tts_cmd + [
                "--voice", voice,
                f"--rate={line_rate}",
                f"--pitch={line_pitch}",
                "--text", text,
                "--write-media", mp3_p,
            ]
            last_err = None
            for attempt in range(1, 4):
                try:
                    subprocess.run(cmd, check=True)
                    last_err = None
                    break
                except subprocess.CalledProcessError as exc:
                    last_err = exc
                    time.sleep(1.5 * attempt)
            if last_err is not None:
                raise last_err
            subprocess.run(
                [ffmpeg_bin, "-y", "-v", "error", "-i", mp3_p, "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", wav_p],
                check=True,
            )
            data, sr_in = sf.read(wav_p, dtype="float64")
            assert sr_in == SR
            trimmed = trim_and_normalize_mono(data, lyrical=lyrical_arc)
            if lyrical_arc:
                cjk_n = len(CJK_RE.findall(text))
                if 0 < line_idx < total_lines - 1 and cjk_n <= 7:
                    trimmed = trimmed * (10.0 ** (-0.8 / 20.0))
                elif line_idx == total_lines - 1:
                    trimmed = trimmed * (10.0 ** (-0.9 / 20.0))
                    taper_n = min(int(0.220 * SR), len(trimmed) // 2)
                    if taper_n > 1:
                        t_arr = np.linspace(0.0, math.pi, taper_n)
                        trimmed[-taper_n:] *= 0.72 + 0.28 * 0.5 * (1.0 + np.cos(t_arr))
            dur_s = len(trimmed) / SR
            measured[lid] = {
                "id": lid,
                "text": text,
                "dur_s": dur_s,
                "rate": line_rate,
                "pitch": line_pitch,
                "wav": trimmed,
            }
            print(f"  TTS {lid} ({line_rate}/{line_pitch}): {dur_s:.3f}s | {text}", flush=True)
            line_idx += 1
    return measured


def build_timeline(shots, measured, fps, cold_open, intra_gap, inter_gap, finale_tail, target_duration, rhythm_scale: float = 1.0):
    total_speech = sum(v["dur_s"] for v in measured.values())
    n_inter = max(0, len(shots) - 1)

    intra_gaps_by_shot = []
    total_intra = 0.0
    for s in shots:
        gaps = []
        for j in range(len(s["lines"]) - 1):
            g = compute_punct_gap(s["lines"][j][1], intra_gap, rhythm_scale)
            gaps.append(g)
            total_intra += g
        intra_gaps_by_shot.append(gaps)

    base_total = total_speech + cold_open + finale_tail + total_intra + n_inter * inter_gap
    if target_duration is not None and target_duration > 0:
        min_inter = n_inter * 0.90
        min_total = total_speech + cold_open + finale_tail + total_intra + min_inter
        total_dur = max(float(target_duration), float(math.ceil(min_total)))
        inter_each = (total_dur - total_speech - cold_open - finale_tail - total_intra) / max(1, n_inter) if n_inter else 0.0
    else:
        total_dur = float(math.ceil(base_total * fps) / fps)
        inter_each = inter_gap

    shots_out = []
    lines_out = []
    cursor = 0.0
    for idx, s in enumerate(shots):
        shot_start = cursor
        speech_cursor = cold_open if idx == 0 else (shot_start + inter_each * 0.52)
        shot_lines = []
        shot_gaps = intra_gaps_by_shot[idx]
        for j, (lid, text) in enumerate(s["lines"]):
            if j > 0:
                speech_cursor += shot_gaps[j - 1]
            m = measured[lid]
            d = m["dur_s"]
            if j < len(s["lines"]) - 1:
                gap_after = round(shot_gaps[j], 3)
            elif idx < len(shots) - 1:
                gap_after = round(inter_each, 3)
            else:
                gap_after = round(finale_tail, 3)
            entry = {
                "id": lid,
                "shot": s["shot"],
                "text": text,
                "rate": m.get("rate", ""),
                "pitch": m.get("pitch", ""),
                "start_s": round(speech_cursor, 4),
                "end_s": round(speech_cursor + d, 4),
                "dur_s": round(d, 4),
                "gap_after_s": gap_after,
            }
            shot_lines.append(entry)
            lines_out.append(entry)
            speech_cursor += d

        if idx < len(shots) - 1:
            f_end = int(round((speech_cursor + inter_each * 0.48) * fps))
        else:
            f_end = int(round(max(total_dur, speech_cursor + finale_tail) * fps))
        f_start = 1 if idx == 0 else shots_out[-1]["f_end"] + 1
        shots_out.append({
            "shot": s["shot"],
            "shot_id": s["shot_id"],
            "start_s": round((f_start - 1) / fps, 4),
            "end_s": round(f_end / fps, 4),
            "dur_s": round((f_end - f_start + 1) / fps, 4),
            "f_start": f_start,
            "f_end": f_end,
            "n_frames": f_end - f_start + 1,
            "lines": shot_lines,
        })
        cursor = f_end / fps

    n_frames = shots_out[-1]["f_end"]
    return {
        "fps": fps,
        "sr": SR,
        "duration_s": round(n_frames / fps, 4),
        "n_frames": n_frames,
        "total_speech_s": round(total_speech, 3),
        "shots": shots_out,
        "lines": lines_out,
    }


def write_srt(lines, srt_path):
    def fmt_ts(sec: float) -> str:
        ms = int(round(max(0.0, sec) * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    blocks = []
    for i, ln in enumerate(lines, 1):
        blocks.append(f"{i}\n{fmt_ts(ln['start_s'])} --> {fmt_ts(ln['end_s'])}\n{ln['text']}\n")
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(blocks))


def apply_broadcast_vocal_chain(mono: np.ndarray, preset_cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    n_samples = len(mono)
    # 4-band broadcast vocal EQ chain
    b_hp, a_hp = signal.butter(2, preset_cfg["hpf_hz"] / (SR * 0.5), btype="highpass")
    mono = signal.lfilter(b_hp, a_hp, mono)
    for f0, gdb, q in preset_cfg["eq"]:
        b, a = biquad_peaking(f0, gdb, q)
        mono = signal.lfilter(b, a, mono)

    # Optional warm tube harmonic saturation for intimate condenser presets
    if preset_cfg.get("tube_drive"):
        drv = float(preset_cfg["tube_drive"])
        mono = np.tanh(mono * drv) / math.tanh(drv)

    # Subtle short studio/gallery early reflections
    refl_lpf = float(preset_cfg.get("refl_lpf", 3500.0))
    b_lp, a_lp = signal.butter(2, refl_lpf / (SR * 0.5), btype="lowpass")
    soft = signal.lfilter(b_lp, a_lp, mono) * preset_cfg["booth_wet"]
    v_l = mono.copy()
    v_r = mono.copy()
    taps = preset_cfg.get("reflections", [(17.0, 0.032, 0.020), (29.0, 0.018, 0.028), (43.0, 0.014, 0.012)])
    for d_ms, gl, gr in taps:
        d = int(round(d_ms * 0.001 * SR))
        if d < n_samples:
            v_l[d:] += soft[:-d] * gl
            v_r[d:] += soft[:-d] * gr
    return np.stack([v_l, v_r], axis=1), mono


def process_voice_bus(timeline, measured, preset_cfg):
    n_samples = int(round(timeline["duration_s"] * SR))
    mono = np.zeros(n_samples, dtype=np.float64)
    for ln in timeline["lines"]:
        wav = measured[ln["id"]]["wav"]
        i0 = int(round(ln["start_s"] * SR))
        take = min(len(wav), n_samples - i0)
        if take > 0:
            mono[i0 : i0 + take] += wav[:take]
    return apply_broadcast_vocal_chain(mono, preset_cfg)


def load_bgm_aligned(bgm_path, n_samples, ffmpeg_bin, tmp_dir, bgm_level_db: float = -27.5):
    tmp_bgm = os.path.join(tmp_dir, "_bgm_48k.wav")
    subprocess.run(
        [ffmpeg_bin, "-y", "-v", "error", "-i", bgm_path, "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s24le", tmp_bgm],
        check=True,
    )
    bgm, _ = sf.read(tmp_bgm, dtype="float64")
    if bgm.ndim == 1:
        bgm = np.stack([bgm, bgm], axis=1)
    if len(bgm) < n_samples:
        xf = min(int(0.8 * SR), len(bgm) // 4)
        out = bgm.copy()
        while len(out) < n_samples:
            if xf > 0:
                w = np.linspace(0.0, 1.0, xf)[:, None]
                seam = out[-xf:] * (1.0 - w) + bgm[:xf] * w
                out = np.vstack([out[:-xf], seam, bgm[xf:]])
            else:
                out = np.vstack([out, bgm])
        bgm = out[:n_samples]
    else:
        bgm = bgm[:n_samples].copy()
    fi = min(int(0.15 * SR), n_samples // 4)
    fo = min(int(1.20 * SR), n_samples // 3)
    bgm[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
    bgm[-fo:] *= (np.linspace(1.0, 0.0, fo) ** 1.6)[:, None]
    rms = float(np.sqrt(np.mean(bgm ** 2))) + 1e-12
    return bgm * (10.0 ** (bgm_level_db / 20.0) / rms)


def mix_with_sidechain(voice_stereo, voice_mono, bgm_stereo, duck_db=-7.5, release_s=0.480):
    n = len(voice_mono)
    win_n = int(0.050 * SR)
    env = signal.fftconvolve(np.abs(voice_mono), np.ones(win_n) / win_n, mode="same")
    act = (env > 0.008).astype(np.float64)
    la = int(0.120 * SR)
    act_la = np.zeros_like(act)
    if la < n:
        act_la[:-la] = np.maximum(act[:-la], act[la:])
    else:
        act_la[:] = act
    ds = 48
    act_1k = act_la[::ds]
    sr_1k = SR / ds
    a_att = math.exp(-1.0 / (0.090 * sr_1k))
    a_rel = math.exp(-1.0 / (float(release_s) * sr_1k))
    sm_1k = np.empty_like(act_1k)
    cur = 0.0
    for i, x in enumerate(act_1k):
        cur = (a_att * cur + (1.0 - a_att) * x) if x > cur else (a_rel * cur + (1.0 - a_rel) * x)
        sm_1k[i] = cur
    duck_env = np.interp(np.arange(n), np.arange(len(sm_1k)) * ds, sm_1k)

    duck_gain = 10.0 ** ((duck_db * duck_env) / 20.0)
    b_sc, a_sc = biquad_peaking(1800.0, -2.5, 1.2)
    bgm_scooped = np.column_stack([
        signal.lfilter(b_sc, a_sc, bgm_stereo[:, 0]),
        signal.lfilter(b_sc, a_sc, bgm_stereo[:, 1]),
    ])
    bgm_ducked = (bgm_stereo * (1.0 - duck_env[:, None]) + bgm_scooped * duck_env[:, None]) * duck_gain[:, None]
    mix = voice_stereo * 1.18 + bgm_ducked * 0.85
    peak = float(np.max(np.abs(mix))) + 1e-12
    if peak > 0.92:
        mix *= 0.92 / peak
    return mix


def loudnorm_two_pass(in_wav, out_wav, target_lufs, ffmpeg_bin):
    p1 = subprocess.run(
        [
            ffmpeg_bin, "-y", "-i", in_wav,
            "-af", f"loudnorm=I={target_lufs}:TP=-1.2:LRA=9.0:print_format=json",
            "-f", "null", "-",
        ],
        capture_output=True, text=True, check=True,
    )
    m = re.search(r"\{\s*\"input_i\".*?\}", p1.stderr, re.S)
    assert m, f"loudnorm JSON parse failed:\n{p1.stderr[-500:]}"
    st = json.loads(m.group(0))
    flt = (
        f"loudnorm=I={target_lufs}:TP=-1.2:LRA=9.0:linear=true:"
        f"measured_I={st['input_i']}:measured_LRA={st['input_lra']}:"
        f"measured_TP={st['input_tp']}:measured_thresh={st['input_thresh']}:"
        f"offset={st['target_offset']}"
    )
    subprocess.run(
        [ffmpeg_bin, "-y", "-v", "error", "-i", in_wav, "-af", flt, "-ar", str(SR), "-c:a", "pcm_s24le", out_wav],
        check=True,
    )
    ver = subprocess.run(
        [ffmpeg_bin, "-i", out_wav, "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    summary = [ln.strip() for ln in ver.stderr.splitlines() if re.match(r"^\s*(I:|LRA:|Peak:)", ln)]
    return summary[-3:]


def run_pipeline(
    *,
    out_dir: str,
    preset: str = "heritage",
    input_path: str | None = None,
    inline_text: str | None = None,
    voice_wav_path: str | None = None,
    bgm_path: str | None = None,
    voice: str | None = None,
    rate: str | None = None,
    pitch: str | None = None,
    fps: int = 30,
    cold_open: float = 1.50,
    intra_gap: float | None = None,
    inter_gap: float = 1.35,
    finale_tail: float = 3.40,
    target_duration: float | None = None,
    duck_db: float | None = None,
    bgm_level_db: float = -27.5,
    lufs: float = -14.0,
) -> dict:
    """Programmatic entry point shared by CLI and Web Console (app.py)."""
    t0 = time.time()
    ffmpeg_bin = find_ffmpeg()
    preset_cfg = PRESETS[preset]
    eff_intra_gap = intra_gap if intra_gap is not None else float(preset_cfg.get("intra_gap_default", 0.50))
    eff_duck_db = duck_db if duck_db is not None else float(preset_cfg.get("duck_db_default", -7.5))
    eff_release_s = float(preset_cfg.get("duck_release_s", 0.480))
    lyrical_arc = bool(preset_cfg.get("lyrical_arc", False))

    os.makedirs(out_dir, exist_ok=True)
    tmp_dir = os.path.join(out_dir, "_tts_lines")
    os.makedirs(tmp_dir, exist_ok=True)

    result = {"preset": preset, "preset_label": preset_cfg["label"], "files": {}}

    if voice_wav_path:
        # Mode 2: Master an external recorded or commercial TTS dry vocal WAV/MP3
        conv_wav = os.path.join(tmp_dir, "_ext_voice_48k.wav")
        subprocess.run(
            [ffmpeg_bin, "-y", "-v", "error", "-i", voice_wav_path, "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", conv_wav],
            check=True,
        )
        raw_mono, _ = sf.read(conv_wav, dtype="float64")
        trimmed = trim_and_normalize_mono(raw_mono)
        pad_pre = np.zeros(int(round(cold_open * SR)), dtype=np.float64)
        pad_post = np.zeros(int(round(min(finale_tail, 2.5) * SR)), dtype=np.float64)
        mono = np.concatenate([pad_pre, trimmed, pad_post])
        voice_stereo, voice_mono = apply_broadcast_vocal_chain(mono, preset_cfg)
        result["duration_s"] = round(len(mono) / SR, 3)
        result["mode"] = "external_voice_wav"
    else:
        edge_tts_cmd = find_edge_tts_cmd()
        v_name = voice or preset_cfg["voice"]
        v_rate = rate or preset_cfg["rate"]
        v_pitch = pitch or preset_cfg["pitch"]
        shots = parse_script_input(input_path, inline_text)
        assert shots, "No narration lines parsed from input!"
        shots = smart_segment_shots(
            shots, preset_cfg, require_mandarin_anchor=("Multilingual" in v_name)
        )
        measured = synth_and_trim_lines(
            shots, tmp_dir, v_name, v_rate, v_pitch, edge_tts_cmd, ffmpeg_bin, preset_cfg
        )
        timeline = build_timeline(
            shots,
            measured,
            fps,
            cold_open,
            eff_intra_gap,
            inter_gap,
            finale_tail,
            target_duration,
            rhythm_scale=float(preset_cfg.get("rhythm_scale", 1.0)),
        )
        timeline["preset"] = preset
        timeline["voice"] = v_name

        tl_path = os.path.join(out_dir, "timeline.json")
        srt_path = os.path.join(out_dir, "subtitles.srt")
        with open(tl_path, "w", encoding="utf-8") as f:
            json.dump(timeline, f, ensure_ascii=False, indent=2)
        write_srt(timeline["lines"], srt_path)
        result["files"]["timeline"] = tl_path
        result["files"]["srt"] = srt_path
        result["duration_s"] = timeline["duration_s"]
        result["timeline_lines"] = timeline["lines"]
        result["mode"] = "edge_tts"
        voice_stereo, voice_mono = process_voice_bus(timeline, measured, preset_cfg)

    raw_voice_wav = os.path.join(tmp_dir, "_voice_raw.wav")
    voice_master_wav = os.path.join(out_dir, "voice_master.wav")
    sf.write(raw_voice_wav, voice_stereo.astype(np.float32), SR, subtype="PCM_24")
    v_metrics = loudnorm_two_pass(raw_voice_wav, voice_master_wav, lufs, ffmpeg_bin)
    result["files"]["voice_master"] = voice_master_wav
    result["voice_metrics"] = " | ".join(v_metrics)

    if bgm_path:
        bgm_stereo = load_bgm_aligned(bgm_path, len(voice_mono), ffmpeg_bin, tmp_dir, bgm_level_db=bgm_level_db)
        raw_mix = mix_with_sidechain(
            voice_stereo, voice_mono, bgm_stereo, duck_db=eff_duck_db, release_s=eff_release_s
        )
        raw_mix_wav = os.path.join(tmp_dir, "_mix_raw.wav")
        mix_master_wav = os.path.join(out_dir, "mix_master.wav")
        sf.write(raw_mix_wav, raw_mix.astype(np.float32), SR, subtype="PCM_24")
        m_metrics = loudnorm_two_pass(raw_mix_wav, mix_master_wav, lufs, ffmpeg_bin)
        result["files"]["mix_master"] = mix_master_wav
        result["mix_metrics"] = " | ".join(m_metrics)

    result["elapsed_s"] = round(time.time() - t0, 2)
    return result


def main():
    p = argparse.ArgumentParser(description="CCTV-Documentary Chinese Voiceover & Broadcast Mastering CLI")
    p.add_argument("--input", help="Script file (.txt, .md, or .json)")
    p.add_argument("--text", help="Inline text (use '|' between lines, '||' between shots)")
    p.add_argument("--voice-wav", help="Optional existing dry vocal WAV/MP3 (skip Edge-TTS, apply broadcast EQ/reflections/ducking directly)")
    p.add_argument("--out-dir", required=True, help="Output directory")
    p.add_argument("--preset", choices=list(PRESETS.keys()), default="heritage")
    p.add_argument("--voice", help="Override edge-tts voice name")
    p.add_argument("--rate", help="Override rate, e.g. -6%%")
    p.add_argument("--pitch", help="Override pitch, e.g. -2Hz")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--cold-open", type=float, default=1.50)
    p.add_argument("--intra-gap", type=float, default=None)
    p.add_argument("--inter-gap", type=float, default=1.35)
    p.add_argument("--finale-tail", type=float, default=3.40)
    p.add_argument("--target-duration", type=float, default=None)
    p.add_argument("--bgm", help="Optional BGM audio path (.wav/.mp3) for 120ms look-ahead sidechain ducking")
    p.add_argument("--duck-db", type=float, default=None)
    p.add_argument("--bgm-level-db", type=float, default=-27.5, help="Baseline BGM RMS dBFS before ducking (default -27.5 vocal-first)")
    p.add_argument("--lufs", type=float, default=-14.0)
    args = p.parse_args()

    res = run_pipeline(
        out_dir=args.out_dir,
        preset=args.preset,
        input_path=args.input,
        inline_text=args.text,
        voice_wav_path=args.voice_wav,
        bgm_path=args.bgm,
        voice=args.voice,
        rate=args.rate,
        pitch=args.pitch,
        fps=args.fps,
        cold_open=args.cold_open,
        intra_gap=args.intra_gap,
        inter_gap=args.inter_gap,
        finale_tail=args.finale_tail,
        target_duration=args.target_duration,
        duck_db=args.duck_db,
        bgm_level_db=args.bgm_level_db,
        lufs=args.lufs,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
