#!/usr/bin/env python
"""video-kor: videoni tasviri va ovozi bilan tahlil qilib, bitta vaqt jadvaliga yig'adi.

Ishlatish:
    python analyze.py VIDEO [--out PAPKA] [--til uz] [--no-demucs] [--whisper]

Natija (PAPKA ichida, default: VIDEO yonida <nom>_tahlil/):
    tahlil.md        - asosiy hisobot: vaqt jadvali (kadr + gap + ohang + musiqa + effekt)
    tahlil.json      - xom ma'lumotlar
    sheets/*.jpg     - kadrlar to'plami (vaqt belgisi bilan)
    frames/*.jpg     - alohida kadrlar
    audio/spektr.png, audio/tolqin.png - ovoz grafigi
    audio/vocals.wav, audio/musiqa.wav - ajratilgan ovoz va fon (Demucs)
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def log(msg):
    print(f"[video-kor] {msg}", flush=True)


def run(cmd, **kw):
    # Windows ba'zan band paytda process ochishni rad etadi (WinError 5) - qayta urinamiz
    import time
    for attempt in range(6):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(1.5 * (attempt + 1))


def ts(t):
    m, s = divmod(max(t, 0), 60)
    return f"{int(m)}:{s:04.1f}"


# ---------------------------------------------------------------- probe / extract

def probe(video):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
             "-of", "json", str(video)])
    info = json.loads(r.stdout)
    dur = float(info["format"]["duration"])
    vs = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    return dur, vs, has_audio


def extract_audio(video, adir):
    full = adir / "full.wav"
    mono16 = adir / "mono16k.wav"
    mp3 = adir / "upload.mp3"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "2", "-ar", "44100", str(full)])
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(mono16)])
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "22050", "-b:a", "64k", str(mp3)])
    return full, mono16, mp3


def audio_pictures(full, adir):
    run(["ffmpeg", "-y", "-v", "error", "-i", str(full), "-lavfi",
         "showspectrumpic=s=1400x400:legend=1:scale=log", str(adir / "spektr.png")])
    run(["ffmpeg", "-y", "-v", "error", "-i", str(full), "-lavfi",
         "showwavespic=s=1400x250:split_channels=0:colors=0x3a86ff", str(adir / "tolqin.png")])


def loudness(full):
    r = run(["ffmpeg", "-v", "info", "-i", str(full), "-af", "ebur128", "-f", "null", "-"])
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else None


# ---------------------------------------------------------------- frames

def scene_cuts(video, thr):
    r = run(["ffmpeg", "-v", "info", "-i", str(video), "-vf", f"select='gt(scene,{thr})',showinfo", "-an", "-f", "null", "-"])
    return [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]


def extract_frames(video, dur, thr, fdir, interval):
    """Bitta ffmpeg chaqiruvida: har `interval` soniyada bitta kadr + har sahna kesimidagi kadr."""
    for old in fdir.glob("*.jpg"):
        old.unlink()
    sel = f"isnan(prev_selected_t)+gte(t-prev_selected_t\\,{interval})+gt(scene\\,{thr})"
    r = run(["ffmpeg", "-y", "-v", "info", "-i", str(video), "-an",
             "-vf", f"select='{sel}',showinfo,scale=360:-2", "-fps_mode", "vfr", "-q:v", "4",
             str(fdir / "tmp_%05d.jpg")])
    times = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    out = []
    for i, t in enumerate(times, 1):
        src = fdir / f"tmp_{i:05d}.jpg"
        if src.exists():
            dst = fdir / f"f_{t:07.2f}.jpg"
            src.replace(dst)
            out.append((t, dst))
    return out


def contact_sheets(frames, cuts, sdir, cols=4, rows=3):
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype("arial.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    sheets = []
    per = cols * rows
    for i in range(0, len(frames), per):
        chunk = frames[i:i + per]
        ims = [Image.open(p).convert("RGB") for _, p in chunk]
        w, h = ims[0].size
        sheet = Image.new("RGB", (cols * w, rows * h), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        for j, ((t, _), im) in enumerate(zip(chunk, ims)):
            x, y = (j % cols) * w, (j // cols) * h
            sheet.paste(im.resize((w, h)), (x, y))
            is_cut = any(abs(t - c) <= 0.25 for c in cuts)
            label = ts(t) + ("  KESIM" if is_cut else "")
            d.rectangle([x, y, x + 150 + (90 if is_cut else 0), y + 30], fill=(0, 0, 0))
            d.text((x + 6, y + 3), label, fill=(255, 80, 80) if is_cut else (255, 255, 0), font=font)
        p = sdir / f"sheet_{len(sheets) + 1:02d}.jpg"
        sheet.save(p, quality=85)
        sheets.append((chunk[0][0], chunk[-1][0], p))
    return sheets


# ---------------------------------------------------------------- transcription

def scribe(mp3, lang):
    import requests
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise RuntimeError("ELEVENLABS_API_KEY yo'q")
    last = None
    for model in [os.environ.get("SCRIBE_MODEL"), "scribe_v2", "scribe_v1"]:
        if not model:
            continue
        data = {"model_id": model, "diarize": "true", "tag_audio_events": "true", "timestamps_granularity": "word"}
        if lang:
            data["language_code"] = lang
        with open(mp3, "rb") as f:
            r = requests.post("https://api.elevenlabs.io/v1/speech-to-text", headers={"xi-api-key": key},
                              data=data, files={"file": ("audio.mp3", f, "audio/mpeg")}, timeout=600)
        if r.ok:
            j = r.json()
            j["_model"] = model
            return j
        last = f"{model}: {r.status_code} {r.text[:300]}"
        if r.status_code in (401, 402, 403):
            break
    raise RuntimeError(f"Scribe xatosi: {last}")


def whisper(mono16, lang):
    from faster_whisper import WhisperModel
    m = WhisperModel(os.environ.get("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    segs, info = m.transcribe(str(mono16), language=lang, word_timestamps=True, vad_filter=True)
    words = []
    for s in segs:
        for w in s.words or []:
            words.append({"text": w.word.strip(), "start": w.start, "end": w.end, "type": "word", "speaker_id": "?"})
    return {"language_code": info.language, "words": words, "_model": "faster-whisper"}


def build_utterances(words, gap=0.6):
    """So'zlarni gapiruvchi va pauza bo'yicha gaplarga yig'adi."""
    utts, events = [], []
    cur = None
    for w in words:
        typ = w.get("type", "word")
        if typ == "spacing":
            continue
        if typ == "audio_event":
            events.append({"t": w["start"], "end": w["end"], "text": w["text"]})
            continue
        spk = w.get("speaker_id") or "?"
        if cur and (spk != cur["speaker"] or w["start"] - cur["end"] > gap):
            utts.append(cur)
            cur = None
        if not cur:
            cur = {"speaker": spk, "start": w["start"], "end": w["end"], "words": []}
        cur["words"].append(w["text"])
        cur["end"] = w["end"]
    if cur:
        utts.append(cur)
    for u in utts:
        u["text"] = re.sub(r"\s+([,.!?;:])", r"\1", " ".join(u["words"])).strip()
        u["n_words"] = len(u["words"])
        del u["words"]
    return utts, events


# ---------------------------------------------------------------- separation

def separate(full, adir):
    import soundfile as sf
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    model = get_model("htdemucs")
    model.eval()
    wav, sr = sf.read(str(full), always_2d=True)
    wav = wav.T.astype(np.float32)
    if sr != model.samplerate:
        import librosa
        wav = librosa.resample(wav, orig_sr=sr, target_sr=model.samplerate)
    if wav.shape[0] == 1:
        wav = np.repeat(wav, 2, axis=0)
    t = torch.from_numpy(wav)
    ref = t.mean(0)
    mu, sd = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        src = apply_model(model, ((t - mu) / sd)[None], device="cpu", split=True, overlap=0.25, progress=False)[0]
    src = src * sd + mu
    vi = model.sources.index("vocals")
    vocals = src[vi].numpy()
    music = (src.sum(0) - src[vi]).numpy()
    vp, mp = adir / "vocals.wav", adir / "musiqa.wav"
    sf.write(str(vp), vocals.T, model.samplerate)
    sf.write(str(mp), music.T, model.samplerate)
    return vp, mp


# ---------------------------------------------------------------- acoustics

def load_mono(path, sr=16000):
    import librosa
    y, _ = librosa.load(str(path), sr=sr, mono=True)
    return y


def db(x):
    return 20 * np.log10(np.maximum(x, 1e-6))


def prosody(y, sr, utts):
    import librosa
    hop = 320
    f0, voiced, _ = librosa.pyin(y, fmin=65, fmax=700, sr=sr, frame_length=1280, hop_length=hop)
    rms = librosa.feature.rms(y=y, frame_length=1280, hop_length=hop)[0]
    n = min(len(f0), len(rms))
    f0, voiced, rms = f0[:n], voiced[:n], rms[:n]
    times = librosa.frames_to_time(np.arange(n), sr=sr, hop_length=hop)

    for u in utts:
        m = (times >= u["start"]) & (times <= u["end"])
        seg_f0 = f0[m & voiced]
        seg_f0 = seg_f0[~np.isnan(seg_f0)]
        seg_rms = rms[m]
        u["loud_db"] = float(db(np.percentile(seg_rms, 90))) if seg_rms.size else None
        u["pitch_hz"] = float(np.median(seg_f0)) if seg_f0.size >= 3 else None
        u["pitch_range_st"] = (float(12 * np.log2(np.percentile(seg_f0, 95) / np.percentile(seg_f0, 5)))
                               if seg_f0.size >= 5 else None)
        u["rate_wps"] = u["n_words"] / max(u["end"] - u["start"], 0.2)
        # gap oxiridagi ohang: oxirgi 0.6s ning boshi va oxiri
        tail = (times >= u["end"] - 0.6) & (times <= u["end"]) & voiced
        tf = f0[tail]
        tf = tf[~np.isnan(tf)]
        if tf.size >= 6:
            k = max(2, len(tf) // 3)
            u["end_slope_st"] = float(12 * np.log2(np.median(tf[-k:]) / np.median(tf[:k])))
        else:
            u["end_slope_st"] = None

    by_spk = {}
    for u in utts:
        by_spk.setdefault(u["speaker"], []).append(u)
    all_loud = [u["loud_db"] for u in utts if u["loud_db"] is not None]
    gl = float(np.median(all_loud)) if all_loud else None
    stats = {}
    for spk, us in by_spk.items():
        ps = [u["pitch_hz"] for u in us if u["pitch_hz"]]
        pm = float(np.median(ps)) if ps else None
        for u in us:
            tags = []
            if u["loud_db"] is not None and gl is not None:
                d = u["loud_db"] - gl
                if d > 5:
                    tags.append("BALAND (baqirish/hayajon)")
                elif d > 2.5:
                    tags.append("balandroq")
                elif d < -6:
                    tags.append("PAST (shivir/sekin)")
                elif d < -3:
                    tags.append("pastroq")
            if u["pitch_hz"] and pm:
                st = 12 * np.log2(u["pitch_hz"] / pm)
                if st > 3:
                    tags.append("ton yuqori")
                elif st < -3:
                    tags.append("ton past")
            if u["pitch_range_st"] is not None:
                if u["pitch_range_st"] > 12:
                    tags.append("ifodali/emotsional ohang")
                elif u["pitch_range_st"] < 4 and u["n_words"] >= 4:
                    tags.append("bir xil (monoton) ohang")
            if u["n_words"] >= 3:
                if u["rate_wps"] > 3.8:
                    tags.append("tez")
                elif u["rate_wps"] < 1.8:
                    tags.append("sekin/cho'zib")
            if u["end_slope_st"] is not None:
                if u["end_slope_st"] > 2.5:
                    tags.append("oxiri ko'tariladi (savol/hayrat)")
                elif u["end_slope_st"] < -4:
                    tags.append("oxiri tushadi (qat'iy/yakun)")
            u["tags"] = tags
        stats[spk] = {"median_pitch_hz": pm, "n_utts": len(us),
                      "talk_sec": round(sum(u["end"] - u["start"] for u in us), 1)}
    return stats


def pauses(utts, min_gap=0.5):
    out = []
    s = sorted(utts, key=lambda u: u["start"])
    for a, b in zip(s, s[1:]):
        g = b["start"] - a["end"]
        if g >= min_gap:
            out.append({"t": a["end"], "dur": round(g, 2)})
    return out


def music_analysis(path, dur):
    import librosa
    sr = 22050
    y = load_mono(path, sr)
    hop = 2205  # 0.1s
    rms = librosa.feature.rms(y=y, frame_length=4410, hop_length=hop)[0]
    d = db(rms)
    t = librosa.frames_to_time(np.arange(len(d)), sr=sr, hop_length=hop)
    ds = np.convolve(d, np.ones(5) / 5, mode="same")  # 0.5s silliqlash
    peak = float(np.percentile(ds, 95)) if ds.size else -90.0
    on = ds > max(peak - 25, -50)

    # holat o'zgarishlari, 1 s dan qisqa "teshiklar" e'tiborga olinmaydi
    segs = []
    i = 0
    while i < len(on):
        j = i
        while j < len(on) and on[j] == on[i]:
            j += 1
        st, en = float(t[i]), float(t[j]) if j < len(t) else dur
        if segs and (en - st < 1.0 or segs[-1]["on"] == bool(on[i])):
            segs[-1]["end"] = en
        else:
            segs.append({"start": st, "end": en, "on": bool(on[i])})
        i = j
    for s in segs:
        m = (t >= s["start"]) & (t < s["end"])
        s["level_db"] = float(np.median(ds[m])) if s["on"] and m.any() else None

    tempo = None
    if any(s["on"] for s in segs):
        try:
            tempo = float(np.atleast_1d(librosa.feature.rhythm.tempo(y=y, sr=sr))[0])
        except Exception:
            try:
                tempo = float(np.atleast_1d(librosa.beat.tempo(y=y, sr=sr))[0])
            except Exception:
                tempo = None

    # keskin tovushlar (zarba, eshik, effekt): energiya 0.1 s ichida keskin sakraydi
    hits = []
    diff = np.diff(d)
    for k in np.argsort(diff)[::-1][:40]:
        if diff[k] > 12 and d[k + 1] > peak - 20:
            tt = float(t[k + 1])
            if all(abs(tt - h["t"]) > 0.4 for h in hits):
                hits.append({"t": tt, "jump_db": round(float(diff[k]), 1)})
    hits.sort(key=lambda h: h["t"])
    return {"segments": segs, "tempo_bpm": tempo, "hits": hits[:15]}


# ---------------------------------------------------------------- report

def write_report(out, meta, utts, events, pz, music, spk_stats, cuts, sheets):
    dur = meta["dur"]
    lines = [f"# Video tahlili: {meta['name']}", ""]
    lines += [f"- Davomiyligi: **{dur:.1f} s**, o'lcham {meta['size']}",
              f"- Til: {meta.get('lang')}, transkripsiya: {meta.get('stt')}",
              f"- Umumiy balandlik: {meta.get('lufs')} LUFS (Instagram uchun ~-14 yaxshi)",
              f"- Sahna kesimlari: {len(cuts)} ta" + (f" (o'rtacha har {dur / (len(cuts) + 1):.1f} s)" if cuts else ""),
              f"- Gapiruvchilar: {len(spk_stats)}"]
    for spk, s in spk_stats.items():
        p = s["median_pitch_hz"]
        g = ""
        if p:
            g = " (erkak ovoziga o'xshash)" if p < 165 else " (ayol/bola ovoziga o'xshash)"
        lines.append(f"  - **{spk}**: {s['n_utts']} gap, {s['talk_sec']} s gapirgan, o'rtacha ton "
                     f"{f'{p:.0f} Hz' if p else '?'}{g}")
    if music:
        cover = sum(s["end"] - s["start"] for s in music["segments"] if s["on"])
        lines.append(f"- Fon musiqa/effektlar: videoning {cover / dur * 100:.0f}% qismida"
                     + (f", tempi ~{music['tempo_bpm']:.0f} BPM" if music.get("tempo_bpm") else ""))
    lines += ["", "## Kadrlar to'plami", ""]
    for a, b, p in sheets:
        lines.append(f"- `{p.relative_to(out).as_posix()}` — {ts(a)} … {ts(b)}")
    lines += ["- `audio/spektr.png`, `audio/tolqin.png` — ovoz grafigi", ""]

    ev = []
    for c in cuts:
        ev.append((c, 0, "🎬 **SAHNA KESIMI**"))
    for u in utts:
        tg = ", ".join(u.get("tags", []))
        ev.append((u["start"], 2, f"🗣 **{u['speaker']}** ({ts(u['start'])}–{ts(u['end'])}): «{u['text']}»"
                   + (f"  \n   ↳ _{tg}_" if tg else "")))
    for e in events:
        ev.append((e["t"], 3, f"🔊 Ovoz hodisasi: **{e['text']}**"))
    for p in pz:
        ev.append((p["t"], 4, f"⏸ Pauza {p['dur']} s"))
    if music:
        for s in music["segments"]:
            if s["on"]:
                ev.append((s["start"], 1, f"🎵 Fon musiqa/effekt BOR (daraja {s['level_db']:.0f} dB) — {ts(s['end'])} gacha"))
            elif s["start"] > 0.3:
                ev.append((s["start"], 1, f"🔇 Fon musiqa YO'Q — {ts(s['end'])} gacha"))
        for h in music["hits"]:
            ev.append((h["t"], 3, f"💥 Keskin tovush/effekt (+{h['jump_db']} dB)"))
    ev.sort(key=lambda x: (x[0], x[1]))
    lines += ["## Vaqt jadvali", ""]
    for t, _, txt in ev:
        lines.append(f"- **{ts(t)}** — {txt}")
    lines += ["", "---", "_Ohang teglari o'lchovlardan taxmin qilingan (balandlik, ton, tezlik), 100% aniq emas. "
              "Kayfiyatni gap matni va kadrlar bilan birga baholang._"]
    (out / "tahlil.md").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out")
    ap.add_argument("--til", help="nutq tili kodi (uz, ru, en). Bo'sh qoldirilsa avtomatik")
    ap.add_argument("--no-demucs", action="store_true", help="ovoz/musiqani ajratmaslik (tezroq)")
    ap.add_argument("--whisper", action="store_true", help="ElevenLabs o'rniga mahalliy faster-whisper")
    ap.add_argument("--scene", type=float, default=0.3, help="sahna kesimi sezgirligi (0.2-0.5)")
    ap.add_argument("--interval", type=float, help="kadrlar oralig'i, soniya")
    a = ap.parse_args()

    video = Path(a.video).resolve()
    out = Path(a.out).resolve() if a.out else video.parent / f"{video.stem}_tahlil"
    for sub in ("frames", "sheets", "audio"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    adir, fdir, sdir = out / "audio", out / "frames", out / "sheets"

    dur, vs, has_audio = probe(video)
    log(f"{video.name}: {dur:.1f}s, audio={'bor' if has_audio else 'yoq'}")
    meta = {"name": video.name, "dur": dur, "size": f"{vs['width']}x{vs['height']}" if vs else "-"}

    cuts, sheets = [], []
    if vs:
        log("sahna kesimlari...")
        cuts = scene_cuts(video, a.scene)
        interval = a.interval or (1.0 if dur <= 30 else 2.0 if dur <= 120 else dur / 60)
        log(f"kadrlar (har {interval:.1f}s + kesimlar)...")
        frames = extract_frames(video, dur, a.scene, fdir, interval)
        if frames:
            sheets = contact_sheets(frames, cuts, sdir)

    utts, events, pz, music, spk_stats, stt = [], [], [], None, {}, None
    if has_audio:
        full, mono16, mp3 = extract_audio(video, adir)
        audio_pictures(full, adir)
        meta["lufs"] = loudness(full)

        log("nutqni matnga aylantirish...")
        try:
            stt = whisper(mono16, a.til) if a.whisper else scribe(mp3, a.til)
        except Exception as e:
            log(f"Scribe ishlamadi ({e}); faster-whisper ga o'tdim")
            stt = whisper(mono16, a.til)
        meta["stt"], meta["lang"] = stt.get("_model"), stt.get("language_code")
        utts, events = build_utterances(stt.get("words", []))
        pz = pauses(utts)

        vocals_path, music_path = None, None
        if not a.no_demucs:
            log("ovoz va musiqani ajratish (Demucs, CPU)...")
            try:
                vocals_path, music_path = separate(full, adir)
            except Exception as e:
                log(f"Demucs xatosi: {e}")
        log("ohang tahlili...")
        if utts:
            spk_stats = prosody(load_mono(vocals_path or mono16, 16000), 16000, utts)
        if music_path:
            music = music_analysis(music_path, dur)

        for f in (mono16, mp3):
            f.unlink(missing_ok=True)

    write_report(out, meta, utts, events, pz, music, spk_stats, cuts, sheets)
    (out / "tahlil.json").write_text(json.dumps({
        "meta": meta, "cuts": cuts, "utterances": utts, "audio_events": events, "pauses": pz,
        "music": music, "speakers": spk_stats,
        "words": stt.get("words") if stt else None}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    log(f"TAYYOR: {out / 'tahlil.md'}")


if __name__ == "__main__":
    main()
