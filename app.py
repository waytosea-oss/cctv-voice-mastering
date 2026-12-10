#!/usr/bin/env python3
"""
CCTV Voice Mastering — Zero-Extra-Dependency Local Visual Web Mixing Console (app.py)

Run:
  python app.py
Opens http://127.0.0.1:7860 in your browser — paste narration text (or upload an
existing dry vocal WAV), pick one of 4 documentary presets, optionally drop a BGM
track, preview broadcast-mastered audio live, and download WAV + SRT + timeline ZIP.
"""
import argparse
import base64
import json
import os
import tempfile
import threading
import uuid
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from voice_mastering import PRESETS, run_pipeline

JOBS_ROOT = Path(tempfile.gettempdir()) / "cctv_voice_mastering_jobs"
JOBS_ROOT.mkdir(parents=True, exist_ok=True)

HTML_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>央视纪录片级 AI 配音调音台 · CCTV Voice Mastering</title>
<style>
  :root {
    --bg: #13110e; --card: #1d1a15; --card2: #25211b; --line: #383126;
    --gold: #d4a353; --silk: #eee3ce; --muted: #9e917b; --grn: #6bc48a; --red: #e07666;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--silk); font: 15px/1.65 -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif; }
  .wrap { max-width: 1120px; margin: 0 auto; padding: 26px 22px 60px; }
  header { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; border-bottom: 1px solid var(--line); padding-bottom: 18px; margin-bottom: 22px; flex-wrap: wrap; }
  header h1 { margin: 0 0 4px; font-size: 24px; letter-spacing: 0.4px; }
  header p { margin: 0; color: var(--muted); font-size: 13.5px; }
  .pill { font-size: 12px; color: #13110e; background: var(--gold); padding: 3px 11px; border-radius: 99px; font-weight: 700; }
  .grid { display: grid; grid-template-columns: 1.25fr 0.95fr; gap: 22px; align-items: start; }
  @media (max-width: 880px) { .grid { grid-template-columns: 1fr; } }
  .panel { background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 20px; }
  .panel h2 { margin: 0 0 14px; font-size: 16px; color: var(--gold); display: flex; align-items: center; justify-content: space-between; }
  .tabs { display: flex; gap: 8px; margin-bottom: 14px; }
  .tab { flex: 1; background: var(--card2); border: 1px solid var(--line); color: var(--muted); border-radius: 10px; padding: 9px 12px; cursor: pointer; font-weight: 600; font-size: 13.5px; }
  .tab.active { background: rgba(212,163,83,0.14); border-color: var(--gold); color: var(--silk); }
  textarea { width: 100%; min-height: 155px; background: #14120f; color: var(--silk); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; font: 14.5px/1.7 inherit; resize: vertical; }
  .preset-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 14px 0; }
  .preset-card { background: var(--card2); border: 1px solid var(--line); border-radius: 11px; padding: 11px 13px; cursor: pointer; transition: border-color .15s, background .15s; }
  .preset-card.active { border-color: var(--gold); background: rgba(212,163,83,0.12); }
  .preset-card b { display: block; font-size: 14px; color: var(--silk); margin-bottom: 2px; }
  .preset-card span { display: block; font-size: 12px; color: var(--muted); }
  .row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 12px; }
  .field label { display: block; font-size: 12.5px; color: var(--muted); margin-bottom: 5px; }
  .field input[type=file] { width: 100%; background: #14120f; border: 1px dashed var(--line); border-radius: 10px; padding: 9px; color: var(--muted); font-size: 12.5px; }
  .field input[type=range] { width: 100%; accent-color: var(--gold); }
  .btn-main { width: 100%; margin-top: 16px; background: var(--gold); color: #13110e; border: none; border-radius: 11px; padding: 13px 16px; font-size: 15px; font-weight: 700; cursor: pointer; }
  .btn-main:disabled { opacity: 0.55; cursor: wait; }
  .btn-sm { background: var(--card2); color: var(--silk); border: 1px solid var(--line); border-radius: 8px; padding: 5px 10px; font-size: 12px; cursor: pointer; }
  .status { margin-top: 12px; font-size: 13px; color: var(--muted); min-height: 20px; }
  .status.ok { color: var(--grn); }
  .status.err { color: var(--red); }
  .chain-box { background: #161410; border: 1px solid var(--line); border-radius: 11px; padding: 13px 15px; margin-bottom: 14px; font-size: 13px; }
  .chain-box b { color: var(--gold); }
  .out-card { background: var(--card2); border: 1px solid var(--line); border-radius: 11px; padding: 13px 15px; margin-bottom: 12px; }
  .out-card h3 { margin: 0 0 8px; font-size: 14px; color: var(--silk); display: flex; justify-content: space-between; }
  .out-card audio { width: 100%; height: 36px; }
  .plan-list { display: flex; flex-direction: column; gap: 6px; max-height: 220px; overflow-y: auto; font-size: 12.5px; }
  .plan-row { display: grid; grid-template-columns: 42px 1fr auto; gap: 8px; align-items: baseline; background: #191612; border: 1px solid #302a21; border-radius: 7px; padding: 6px 9px; }
  .plan-id { color: var(--gold); font-weight: 700; font-family: ui-monospace, monospace; }
  .plan-meta { color: var(--muted); white-space: nowrap; font-size: 11.5px; }
  .plan-meta b { color: var(--grn); font-weight: 600; }
  .dl-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  .dl-btn { text-decoration: none; background: #2c261d; color: var(--silk); border: 1px solid var(--line); border-radius: 8px; padding: 7px 12px; font-size: 12.5px; font-weight: 600; }
  .dl-btn.primary { background: var(--gold); color: #13110e; border-color: var(--gold); }
  .note { font-size: 12px; color: var(--muted); margin-top: 14px; line-height: 1.6; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>央视纪录片级 AI 配音调音台 <span style="color:var(--gold);font-weight:400;font-size:16px;">CCTV Voice Mastering</span></h1>
      <p>拆句留气口 · 四段广播 EQ · 6% 棚录早期反射 · 120ms 前瞻侧链闪避 · -14.0 LUFS 广电母带</p>
    </div>
    <span class="pill">MIT 开源 · 全本地零成本</span>
  </header>

  <div class="grid">
    <div class="panel">
      <h2>
        <span>① 输入声源与场景调音</span>
        <button class="btn-sm" onclick="loadDemo()">载入青铜镜示范稿</button>
      </h2>
      <div class="tabs">
        <button class="tab active" id="tabTts" onclick="setMode('tts')">Edge-TTS 文案生成（零成本）</button>
        <button class="tab" id="tabWav" onclick="setMode('wav')">上传已有干声 WAV（商用推荐）</button>
      </div>

      <div id="boxTts">
        <textarea id="scriptInput" placeholder="直接粘贴整段中文文案即可（无需 AI Agent、无需手动分行，系统会自动按句号/逗号拆句留气口；空行代表换镜大留白）..."></textarea>
      </div>
      <div id="boxWav" style="display:none;" class="field">
        <label>上传自己录制的干声或商用 TTS 音频（.wav / .mp3）</label>
        <input type="file" id="voiceFile" accept=".wav,.mp3,.m4a,.flac" />
      </div>

      <div class="preset-grid" id="presetGrid"></div>

      <div class="row2">
        <div class="field">
          <label>可选配乐 BGM（自动开启 120ms 前瞻闪避）</label>
          <input type="file" id="bgmFile" accept=".wav,.mp3,.m4a,.flac" />
        </div>
        <div class="field">
          <label>侧链闪避深度：<b id="duckVal">-7.5</b> dB ｜ 目标响度：<b id="lufsVal">-14.0</b> LUFS</label>
          <input type="range" id="duckSlider" min="-12" max="-3" step="0.5" value="-7.5" oninput="document.getElementById('duckVal').textContent=this.value" />
          <input type="range" id="lufsSlider" min="-18" max="-11" step="0.5" value="-14.0" oninput="document.getElementById('lufsVal').textContent=this.value" />
        </div>
      </div>

      <button class="btn-main" id="btnRun" onclick="runMastering()">▶ 一键生成央视级母带（WAV + SRT + 时间轴）</button>
      <div class="status" id="status">就绪：直接点上方按钮即可体验默认青铜镜解说词母带效果。</div>
    </div>

    <div class="panel">
      <h2><span>② 声学母带链实时参数与试听</span></h2>
      <div class="chain-box" id="chainInfo">
        <b>当前声学链：</b><br/>
        • 高通滤波：75 Hz 二阶去浑浊<br/>
        • 四段广播 EQ：165 Hz (+1.8 dB) · 3.1 kHz (+1.6 dB) · 6.8 kHz (-2.2 dB 去齿音)<br/>
        • 棚录空气感：17 / 29 / 43 ms 非对称早期反射（3.5 kHz 低通，6% 湿声）<br/>
        • 自动闪避：人声开口前 120 ms 平滑压低配乐 -7.5 dB ＋ 1800 Hz 挖槽 -2.5 dB
      </div>

      <div id="resultArea">
        <div class="out-card">
          <h3><span>🎙️ 纯人声广播母带（voice_master.wav）</span><span id="vMeta" style="color:var(--muted);font-size:12px;">待生成</span></h3>
          <audio id="audVoice" controls></audio>
        </div>
        <div class="out-card" id="mixCard" style="display:none;">
          <h3><span>🎬 配乐自动闪避成片混音（mix_master.wav）</span><span id="mMeta" style="color:var(--muted);font-size:12px;">待生成</span></h3>
          <audio id="audMix" controls></audio>
        </div>
        <div class="out-card" id="planCard" style="display:none;">
          <h3><span>🎛️ 自动拆句与呼吸气口明细（纯本地规则解算 · 无需 AI Agent）</span><span id="pMeta" style="color:var(--muted);font-size:12px;"></span></h3>
          <div class="plan-list" id="planList"></div>
        </div>
        <div class="dl-row" id="dlRow"></div>
      </div>

      <div class="note">
        <b>合规提示</b>：内置 Edge-TTS 适合个人学习、开源演示与原型试听；大规模商业发行请切至上方「上传已有干声」模式，拖入自录干声或已授权商用 TTS 音频，直接享用全套广播 EQ、棚录反射与 120ms 自动闪避母带链。
      </div>
    </div>
  </div>
</div>

<script>
let currentMode = 'tts';
let currentPreset = 'heritage';
let presetsData = {};

function loadDemo() {
  document.getElementById('scriptInput').value =
    "战国四山纹青铜镜，直径一百八十六毫米，重四百二十克。\\n\\n" +
    "四枚山字斜立四方，羽状地纹细若游丝。\\n\\n" +
    "两千三百年前的铸镜匠人，把整座山河收进了掌心。";
}

function setMode(m) {
  currentMode = m;
  document.getElementById('tabTts').classList.toggle('active', m === 'tts');
  document.getElementById('tabWav').classList.toggle('active', m === 'wav');
  document.getElementById('boxTts').style.display = m === 'tts' ? 'block' : 'none';
  document.getElementById('boxWav').style.display = m === 'wav' ? 'block' : 'none';
}

function selectPreset(k) {
  currentPreset = k;
  document.querySelectorAll('.preset-card').forEach(el => {
    el.classList.toggle('active', el.dataset.key === k);
  });
  const p = presetsData[k];
  if (!p) return;
  const defDuck = (p.duck_db_default !== undefined && p.duck_db_default !== null) ? p.duck_db_default : -7.5;
  const duckSlider = document.getElementById('duckSlider');
  const duckVal = document.getElementById('duckVal');
  if (duckSlider && duckVal) {
    duckSlider.value = defDuck;
    duckVal.textContent = Number(defDuck).toFixed(1);
  }
  const eqStr = p.eq.map(e => `${e[0]}Hz (${e[1] > 0 ? '+' : ''}${e[1]}dB)`).join(' · ');
  document.getElementById('chainInfo').innerHTML =
    `<b>当前预设：${p.label}</b><br/>` +
    `• 底声设置：${p.voice}（语速 ${p.rate} / 音高 ${p.pitch}）<br/>` +
    `• 四段广播 EQ：${p.hpf_hz}Hz 高通 · ${eqStr}<br/>` +
    `• 棚录早期反射：17 / 29 / 43 ms 非对称微延迟（3.5kHz 低通，湿声系数 ${p.booth_wet}）<br/>` +
    `• 自动闪避：120ms 前瞻侧链压缩 ＋ 1800Hz 动态挖槽 -2.5dB`;
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({ name: file.name, data: reader.result.split(',')[1] });
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

async function runMastering() {
  const btn = document.getElementById('btnRun');
  const st = document.getElementById('status');
  btn.disabled = true;
  st.className = 'status';
  st.textContent = '⏳ 正在执行拆句合成、四段广播 EQ、早期反射与双遍 -14 LUFS 母带处理...';

  try {
    const payload = {
      mode: currentMode,
      preset: currentPreset,
      text: document.getElementById('scriptInput').value,
      duck_db: parseFloat(document.getElementById('duckSlider').value),
      lufs: parseFloat(document.getElementById('lufsSlider').value),
    };
    const vFile = document.getElementById('voiceFile').files[0];
    if (currentMode === 'wav') {
      if (!vFile) throw new Error('请先选择要处理的干声 WAV/MP3 文件');
      payload.voice_file = await fileToBase64(vFile);
    }
    const bFile = document.getElementById('bgmFile').files[0];
    if (bFile) payload.bgm_file = await fileToBase64(bFile);

    const resp = await fetch('/api/render', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok || data.error) throw new Error(data.error || '生成失败');

    document.getElementById('audVoice').src = data.urls.voice_master + '?t=' + Date.now();
    document.getElementById('vMeta').textContent = data.voice_metrics || `${data.duration_s}s`;
    if (data.urls.mix_master) {
      document.getElementById('mixCard').style.display = 'block';
      document.getElementById('audMix').src = data.urls.mix_master + '?t=' + Date.now();
      document.getElementById('mMeta').textContent = data.mix_metrics || `${data.duration_s}s`;
    } else {
      document.getElementById('mixCard').style.display = 'none';
    }
    const planCard = document.getElementById('planCard');
    const planList = document.getElementById('planList');
    if (Array.isArray(data.timeline_lines) && data.timeline_lines.length > 0) {
      planCard.style.display = 'block';
      document.getElementById('pMeta').textContent = `自动切分 ${data.timeline_lines.length} 个气口意群`;
      planList.innerHTML = data.timeline_lines.map((ln, idx) => {
        const isLast = idx === data.timeline_lines.length - 1;
        const gapTxt = isLast ? `片尾余韵 ${ln.gap_after_s}s` : `气口 +${ln.gap_after_s}s`;
        return `<div class="plan-row"><span class="plan-id">${ln.id}</span><span>${ln.text}</span><span class="plan-meta">${ln.rate}/${ln.pitch} · ${ln.dur_s.toFixed(2)}s · <b>${gapTxt}</b></span></div>`;
      }).join('');
    } else {
      planCard.style.display = 'none';
    }
    const dl = document.getElementById('dlRow');
    dl.innerHTML = `<a class="dl-btn primary" href="${data.urls.zip}" download>📦 打包下载全套母带 (.zip)</a>` +
      `<a class="dl-btn" href="${data.urls.voice_master}" download>🎙️ 下载人声母带 WAV</a>` +
      (data.urls.mix_master ? `<a class="dl-btn" href="${data.urls.mix_master}" download>🎬 下载闪避混音 WAV</a>` : '') +
      (data.urls.srt ? `<a class="dl-btn" href="${data.urls.srt}" download>📝 下载 SRT 字幕</a>` : '') +
      (data.urls.timeline ? `<a class="dl-btn" href="${data.urls.timeline}" download>⏱️ 下载锁帧 timeline.json</a>` : '');
    st.className = 'status ok';
    st.textContent = `✅ 完成！耗时 ${data.elapsed_s}s，成片时长 ${data.duration_s}s，已可直接试听和下载。`;
  } catch (e) {
    st.className = 'status err';
    st.textContent = '❌ 出错：' + e.message;
  } finally {
    btn.disabled = false;
  }
}

fetch('/api/presets').then(r => r.json()).then(d => {
  presetsData = d;
  const grid = document.getElementById('presetGrid');
  Object.entries(d).forEach(([k, v]) => {
    const card = document.createElement('div');
    card.className = 'preset-card' + (k === currentPreset ? ' active' : '');
    card.dataset.key = k;
    card.innerHTML = `<b>${v.label}</b><span>${v.desc}</span>`;
    card.onclick = () => selectPreset(k);
    grid.appendChild(card);
  });
  selectPreset(currentPreset);
  loadDemo();
});
</script>
</body>
</html>
"""


class ConsoleHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, code: int, obj: dict):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if parsed.path == "/api/presets":
            self._send_json(200, PRESETS)
            return
        if parsed.path.startswith("/files/"):
            rel = parsed.path[len("/files/"):]
            target = (JOBS_ROOT / rel).resolve()
            if not str(target).startswith(str(JOBS_ROOT.resolve())) or not target.is_file():
                self.send_error(404)
                return
            ext = target.suffix.lower()
            ctype = {
                ".wav": "audio/wav",
                ".srt": "text/plain; charset=utf-8",
                ".json": "application/json; charset=utf-8",
                ".zip": "application/zip",
            }.get(ext, "application/octet-stream")
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path != "/api/render":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            job_id = uuid.uuid4().hex[:10]
            job_dir = JOBS_ROOT / job_id
            job_dir.mkdir(parents=True, exist_ok=True)

            voice_wav_path = None
            if body.get("mode") == "wav" and body.get("voice_file"):
                vf = body["voice_file"]
                vp = job_dir / ("in_voice_" + Path(vf["name"]).name)
                vp.write_bytes(base64.b64decode(vf["data"]))
                voice_wav_path = str(vp)

            bgm_path = None
            if body.get("bgm_file"):
                bf = body["bgm_file"]
                bp = job_dir / ("in_bgm_" + Path(bf["name"]).name)
                bp.write_bytes(base64.b64decode(bf["data"]))
                bgm_path = str(bp)

            res = run_pipeline(
                out_dir=str(job_dir),
                preset=body.get("preset", "heritage"),
                inline_text=body.get("text") if not voice_wav_path else None,
                voice_wav_path=voice_wav_path,
                bgm_path=bgm_path,
                duck_db=float(body.get("duck_db", -7.5)),
                lufs=float(body.get("lufs", -14.0)),
            )

            zip_path = job_dir / f"cctv_voice_master_{job_id}.zip"
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in res["files"].values():
                    if os.path.exists(p):
                        zf.write(p, arcname=Path(p).name)

            urls = {"zip": f"/files/{job_id}/{zip_path.name}"}
            for k, p in res["files"].items():
                urls[k] = f"/files/{job_id}/{Path(p).name}"
            res["urls"] = urls
            self._send_json(200, res)
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


def main():
    p = argparse.ArgumentParser(description="Launch CCTV Voice Mastering local Web Mixing Console")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=7860)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()

    url = f"http://{args.host}:{args.port}"
    server = ThreadingHTTPServer((args.host, args.port), ConsoleHandler)
    print(f"🎙️  CCTV Voice Mastering Web Console running at {url}", flush=True)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.", flush=True)


if __name__ == "__main__":
    main()
