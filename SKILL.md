---
name: video-kor
description: Videoni tasviri VA ovozi bilan "ko'rib" tahlil qiladi - kadrlar, sahna kesimlari, kim nima dedi (gapiruvchilarni ajratib), ovoz ohangi (baland/past, tez/sekin, savol ohangi, emotsiya), pauzalar, fon musiqa, tovush effektlari (eshik, kulgi, zarba) - va hammasini bitta vaqt jadvaliga yig'adi. Foydalanuvchi videoni ko'rishni, tahlil qilishni, reference reels'ni o'rganishni, "videoni ko'r", "shu videoni tahlil qil", "ovozlari bilan ko'r", dublyaj uchun videoni tushunishni so'raganda ishlat. Fayllar - mp4, mov, webm, mkv.
---

# video-kor — videoni ovozi bilan ko'rish

Claude videoni to'g'ridan-to'g'ri ko'ra/eshita olmaydi. Bu skill videoni Claude o'qiy oladigan
narsalarga aylantiradi: kadrlar to'plami (rasm) + ovozning o'lchangan tavsifi (matn) + bitta vaqt jadvali.

## 1. Ishga tushirish

```bash
python -X utf8 ~/.claude/skills/video-kor/scripts/analyze.py "VIDEO_YO'LI" [--til uz] [--no-demucs] [--whisper] [--out PAPKA]
```

- Natija default `VIDEO_nomi_tahlil/` papkasiga, video yoniga yoziladi.
- `--til uz|ru|en` — til aniq bo'lsa bering (aniqlik oshadi). Bo'sh bo'lsa avtomatik.
- `--no-demucs` — ovoz/musiqani ajratmaydi. Uzun videolar uchun (10+ daqiqa) tezroq, lekin musiqa tahlili bo'lmaydi.
- `--whisper` — ElevenLabs o'rniga mahalliy faster-whisper (bepul, lekin gapiruvchilarni ajratmaydi va kulgi/eshik kabi hodisalarni topmaydi).
- `--scene 0.2..0.5` — sahna kesimi sezgirligi (default 0.3; kam kesim topsa 0.2 qiling).
- `--interval N` — kadrlar oralig'i (default: ≤30s → 1s, ≤2daq → 2s, uzunroq → jami ~60 kadr).

Vaqt: 20 s reels ≈ 1 daqiqa (CPU). Demucs eng sekin qism — 1 daqiqa video ≈ 1-2 daqiqa.
Uzun videoni `run_in_background` bilan ishga tushiring.

Talablar (o'rnatish — README.md da): ffmpeg, Python: librosa, soundfile, demucs, torch (CPU), Pillow, requests,
faster-whisper. `ELEVENLABS_API_KEY` muhit o'zgaruvchisi (Scribe ElevenLabs kreditidan foydalanadi).

## 2. Natijani o'qish (shu tartibda)

1. **`tahlil.md`** — avval shuni Read qiling. Ichida:
   - umumiy: davomiylik, LUFS balandlik, kesimlar soni, gapiruvchilar (ton Hz → erkak/ayol taxmini), musiqa ulushi
   - **vaqt jadvali**: 🎬 kesim, 🗣 gap (gapiruvchi + matn + ohang teglari), 🔊 ovoz hodisasi (Scribe: kulgi, eshik, xo'rsinish...),
     ⏸ pauza, 🎵/🔇 fon musiqa bor/yo'q, 💥 keskin tovush (effekt/zarba)
2. **`sheets/sheet_XX.jpg`** — HAR BIRINI Read qiling (rasm). Har kadrda vaqt yozilgan, qizil "KESIM" = yangi sahna.
   Kadrlarni jadvaldagi vaqtlar bilan moslashtiring: kim gapiryapti, yuz ifodasi, harakat.
3. Kerak bo'lsa: `audio/spektr.png` (ovoz spektri), `audio/tolqin.png` (to'lqin), `frames/f_SSSS.ss.jpg` (alohida kadr, yaqindan ko'rish uchun),
   `tahlil.json` (so'zma-so'z vaqtlar, raqamlar).
4. `audio/vocals.wav` va `audio/musiqa.wav` — ajratilgan ovoz va fon. Montajda qayta ishlatish mumkin (masalan dublyajda fon musiqasini saqlab qolish).

## 3. Tahlil yozish

Jadval + kadrlarni birlashtirib, odam tilida xulosa bering:
- **Syujet**: sahnama-sahna nima bo'ladi (kadr + gap birga).
- **Ovoz**: kim qanday gapiradi — teglarni kontekst bilan izohlang ("BALAND + oxiri ko'tariladi" + jahldor yuz → baqirib so'rayapti).
- **Ritm**: kesimlar orasidagi o'rtacha vaqt, pauzalar qayerda (hazil oldidan pauza = punchline), gap tezligi.
- **Ovoz dizayni**: musiqa qayerda kiradi/to'xtaydi (to'xtashi ko'pincha kulminatsiya), effektlar qaysi harakatga to'g'ri keladi.
- **Texnik**: LUFS (-14 atrofida yaxshi; -20 dan past = juda past), sahnalar davomiyligi.
- So'ralsa: nima ishlagan, nima yaxshilansa bo'ladi, o'z reels'imizga nimani olish kerak.

## Cheklovlar (foydalanuvchiga halol ayting)

- Ohang teglari o'lchovdan **taxmin**: balandlik (dB), ton (Hz), tezlik (so'z/s), gap oxiridagi ton yo'nalishi.
  Kinoya, yashirin emotsiya kabi narsalarni faqat matn + kadr bilan birga taxmin qilish mumkin.
- Gapiruvchilarni ajratish ba'zan bitta odamni ikkiga bo'ladi yoki o'xshash ovozlarni birlashtiradi — kadrlarga qarab tekshiring.
- Musiqa "bor/yo'q" — Demucs'ning ovozsiz qismi bo'yicha; u musiqa bilan tovush effektlarini birga sanaydi.
- O'zbek tilida Scribe ba'zan so'zlarni xato yozadi — ma'noni kontekstdan tiklang.
