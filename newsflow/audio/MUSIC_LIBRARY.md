# مكتبة الموسيقى — سجل المصادر والتراخيص

قاعدة ثابتة: مفيش موسيقى تدخل أي فيديو من غير سطر في الملف ده، فيه اسم المقطع ولينك صفحته والمدة وتاريخ التحميل ونص الترخيص زي ما هو مكتوب على المصدر.

## قاعدة إلزامية (6 ديسمبر 2026) — ممنوع Content ID

- المصدر الوحيد المسموح دلوقتي: **تراكات CC0 المفحوصة تحت** (مكتبة `newsflow/audio/library/`)، اتفحصت على صفحاتها في OpenGameArt قبل التحميل.
- سبب استبعاد Content ID: يوتيوب نفسه بيقول إن المحتوى المرخّص بترخيص مفتوح أو الـpublic domain مش مؤهل لدخول Content ID (support.google.com/youtube/answer/2605065). يعني مفيش حد يملك حق حصري يرفعه على النظام.
- **Pixabay ممنوع**: كل التركات اللي اتفحصت (٦ تراكات، منها البيانو الوثائقي) عليها شارة «Content ID Registered».
- **The_Mountain ممنوع** في أي فيديو جديد (شارة Content ID). الفيديو القديم اللي اتبنى عليه مسموح.

## التراكات المعتمدة (CC0)

### 1. Another August — cynicmusic (The Cynic Project)
- الصفحة: https://opengameart.org/content/another-august
- الترخيص: CC0 1.0 — مفيش attribution مطلوب.
- الملف: `/downloads/another_august-ecb688b5.mp3` — 3:27 (206.6 ث)، MP3 320 kbps، 44.1 kHz، ستيريو.
- لاودنس متكامل: -18.9 LUFS. الطابع: بيانو هادي وثائقي.
- تاريخ التحميل: 2026-12-06.
- استُخدم في: كرافت بايت 6 ديسمبر (d6-cb-deep).

### 2. Calm Piano 1 (Vaporware) — cynicmusic
- الصفحة: https://opengameart.org/content/calm-piano-1-vaporware
- الترخيص: CC0 1.0.
- الملف: `/downloads/calm_piano_vaporware-f756b41b.mp3` — 2:45 (165.0 ث)، MP3 320 kbps، 44.1 kHz.
- لاودنس: -18.5 LUFS. الطابع: بيانو هادي.

### 3. Calm Ambient 3 (Lifewave 2k) — cynicmusic
- الصفحة: https://opengameart.org/content/calm-ambient-3-lifewave-2k
- الترخيص: CC0.
- الملف: `/downloads/calm_ambient_lifewave-054df326.mp3` — 3:07 (187.3 ث)، MP3 320 kbps، 44.1 kHz.
- لاودنس: -17.7 LUFS. الطابع: أمبيانت هادي.
- استُخدم في: سبيك سكوب 6 ديسمبر (d6-sp-deep).

### 4. First Light Particles — yoiyami
- الصفحة: https://opengameart.org/content/first-light-particles-%E2%80%93-cc0-atmospheric-pianoambient-track
- الترخيص: CC0 1.0.
- الملف: `/downloads/first_light_particles-5569240e.mp3` — 2:12 (131.7 ث)، MP3 48 kHz.
- لاودنس: -18.4 LUFS. الطابع: بيانو/أمبيانت جوي وثائقي.

### 5. Ancient Mysteries — sperrylion
- الصفحة: https://opengameart.org/content/ancient-mysteries
- الترخيص: CC0.
- الملف: `/downloads/ancient_mysteries-4cd0a2f6.mp3` — 2:00 (120.0 ث)، MP3 48 kHz.
- لاودنس: -11.0 LUFS (عالي، محتاج تخفيض حوالي 7 dB إضافي قبل الاستخدام). الطابع: توتر وثائقي.

## مقاطع مرفوضة

### Piano Documentary — The_Mountain (Pixabay)
- شارة «Content ID Registered» على صفحته → claim متوقع. ممنوع في أي فيديو جديد.

### Piano for Documentaries — Fabio_Martinez (Freesound)
- صفحة الصوت اتحذفت ("This sound has been deleted") → الترخيص مش قابل للإثبات.

## طريقة المكس (ثابتة)
1. الموسيقى 22 dB تحت الصوت أثناء الكلام (متوسط على كل الجمل).
2. Ducking 3 dB بيتحسب من توقيتات الجمل نفسها.
3. مفيش موسيقى في أول 2.5 ثانية، دخول تدريجي 1.5 ث.
4. الموسيقى بتطفي على آخر 1.5 ثانية من الفيديو.
5. الملف النهائي -16 LUFS وأعلى قمة تحت -1.5 dBTP.
6. لو الفيديو أطول من التراك: قص لوسط التراك الصلب + لف بكرّوس فيد 2 ثانية.
7. السكربت: `/downloads/voice/music/mix_music.py`.

## سجل التجارب
- 2026-12-06: كرافت بايت (Another August) — 51.16 ث، متوسط الموسيقى 22.3 dB تحت الكلام، أعلى لحظة 18.1، سكتات 18.0، -16.2 LUFS، -2.0 dBTP.
- 2026-12-06: سبيك سكوب (Calm Ambient 3) — 56.52 ث، متوسط 22.3، أعلى لحظة 19.4، سكتات 16.0، -16.2 LUFS، -1.5 dBTP.
