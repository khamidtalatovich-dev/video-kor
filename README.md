# video-kor 🎬🔊

**A Claude Code skill that lets Claude "watch" a video — picture AND sound.**
Claude can't play videos directly. `video-kor` turns a video into things Claude can read:
contact sheets of frames, a speaker-separated transcript, measured voice tone, music and sound
effects — all merged into **one timeline**.

> 🇺🇿 O'zbekcha tavsif pastda — [O'zbekcha](#ozbekcha)

## What you get

Run it on `clip.mp4` and you get a `clip_tahlil/` folder:

| File | What's inside |
|---|---|
| `tahlil.md` | Main report: duration, loudness (LUFS), scene cuts, speakers, and a timeline of 🎬 cuts, 🗣 lines (who said what + tone tags), 🔊 audio events (laughter, door…), ⏸ pauses, 🎵 music on/off, 💥 sharp hits |
| `sheets/sheet_XX.jpg` | Frame grids with timestamps; red **KESIM** = new scene |
| `frames/*.jpg` | Individual frames |
| `audio/vocals.wav`, `audio/musiqa.wav` | Voice and background separated (Demucs) — handy for dubbing |
| `audio/spektr.png`, `audio/tolqin.png` | Spectrogram and waveform |
| `tahlil.json` | Raw data, word-level timestamps |

Tone tags are estimates from measurements (loudness dB, pitch Hz, words/sec, pitch slope at
the end of a sentence): *loud/shouting, whisper, high/low pitch, expressive, monotone, fast,
slow, rising end (question), falling end (final)*.

Report labels are in Uzbek; Claude reads them fine and answers in your language.

## Install

1. **ffmpeg** on PATH — <https://ffmpeg.org/download.html>
2. **Python 3.10+** and packages:
   ```bash
   pip install -r requirements.txt
   ```
   (Demucs pulls in PyTorch; CPU is enough.)
3. Copy the skill into Claude Code's skills folder:
   ```bash
   git clone https://github.com/khamidtalatovich-dev/video-kor ~/.claude/skills/video-kor
   ```
4. **Transcription** — pick one:
   - **ElevenLabs Scribe** (default, best: separates speakers, detects laughter/doors/etc.)
     — set `ELEVENLABS_API_KEY` in your environment. Uses your ElevenLabs credits.
   - **faster-whisper** (free, local, no speaker separation) — add `--whisper`.
     If Scribe fails, the script falls back to whisper automatically.

## Use

In Claude Code just say *"analyze this video: path/to/clip.mp4"* — or run it yourself:

```bash
python -X utf8 ~/.claude/skills/video-kor/scripts/analyze.py "clip.mp4" [--til uz|ru|en] [--no-demucs] [--whisper] [--scene 0.3] [--interval 1] [--out DIR]
```

| Option | Meaning |
|---|---|
| `--til` | Speech language code (better accuracy). Empty = auto |
| `--no-demucs` | Skip voice/music separation — faster for long videos, no music analysis |
| `--whisper` | Local faster-whisper instead of ElevenLabs |
| `--scene` | Scene-cut sensitivity 0.2–0.5 (default 0.3) |
| `--interval` | Seconds between frames (default: ≤30 s → 1 s, ≤2 min → 2 s, longer → ~60 frames total) |

Speed: a 20 s reel takes about 1 minute on CPU. Demucs is the slowest step.

Environment variables: `ELEVENLABS_API_KEY`, `SCRIBE_MODEL` (optional), `WHISPER_MODEL` (default `small`).

## Limits

- Tone tags are measured guesses — sarcasm or hidden emotion needs the text and frames too.
- Speaker separation sometimes splits one person in two or merges similar voices.
- "Music on/off" counts music and sound effects together.
- Frames are sampled, so very fast motion between frames can be missed.

---

## O'zbekcha

**video-kor** — Claude Code uchun skill. U Claude'ga videoni tasviri va ovozi bilan "ko'rish" imkonini beradi.

Video quyidagilarga aylantiriladi:
- vaqt belgisi qo'yilgan kadrlar to'plami;
- kim nima deganini ko'rsatadigan matn (gapiruvchilar ajratilgan holda);
- ovoz ohangi: baland yoki past, tez yoki sekin, savol ohangi, his-hayajon;
- pauzalar, fon musiqa va tovush effektlari (kulgi, eshik, zarba).

Bularning hammasi bitta **vaqt jadvali**ga yig'iladi.

Reference reels'ni o'rganish, dublyaj tayyorlash va o'z videongizni tekshirish uchun qulay.

### O'rnatish
1. `ffmpeg` o'rnating.
2. Kerakli kutubxonalarni o'rnating: `pip install -r requirements.txt`
3. Skillni yuklab oling: `git clone https://github.com/khamidtalatovich-dev/video-kor ~/.claude/skills/video-kor`
4. `ELEVENLABS_API_KEY` muhit o'zgaruvchisini qo'shing. Kalit bo'lmasa, bepul `--whisper` rejimidan foydalaning.

### Ishlatish
Claude Code'da shunchaki yozing: **"shu videoni ko'r: E:\video.mp4"**

## License

MIT — see [LICENSE](LICENSE).
