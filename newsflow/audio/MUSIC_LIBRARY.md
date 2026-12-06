# مكتبة الموسيقى — سجل المصادر والتراخيص

قاعدة ثابتة: مفيش موسيقى تدخل أي فيديو من غير سطر في الملف ده، فيه اسم المقطع ولينك صفحته والمدة وتاريخ التحميل ونص الترخيص زي ما هو مكتوب على المصدر.

## قاعدة إلزامية من 6 ديسمبر 2026 — ممنوع Content ID

- المصدر الافتراضي للموسيقى بقى **YouTube Audio Library** جوه YouTube Studio، بفلتر «Attribution not required»: مفيش كريدت مطلوب ومفيش Content ID claims من الأصل.
- **Pixabay ممنوع من النهاردة** إلا لو التراك اتفحص على صفحته وطلع **من غير شارة «Content ID Registered»**. الشارة معناها إن التراك مسجّل في Content ID، والنتيجة المتوقعة: إعلانات على الفيديو ومنع مونيتايز لحد ما الـclaim يتشال.
- أي تراك جديد لازم يتسجل هنا بسطر كامل، ولو مصدره Pixabay لازم شهادة الترخيص `.txt` تتنزّل وتتحفظ في نفس المجلد.

## مقاطع معتمدة

### 1. Piano Documentary — The_Mountain
- **لينك الصفحة:** https://pixabay.com/music/modern-classical-piano-documentary-567436/
- **المصدر:** Pixabay (https://pixabay.com/music/)
- **المؤلف:** The_Mountain
- **المدة على الصفحة:** 1:22 — الملف الفعلي 82.55 ثانية
- **تاريخ التحميل:** 6 ديسمبر 2026، 7:37 ص (توقيت القاهرة)
- **الملف:** `the_mountain_piano_documentary_567436.mp3` — 2,641,502 بايت — MP3 256 kbps، 44.1 kHz، ستيريو
- **رابط التحميل المباشر (CDN):** https://cdn.pixabay.com/download/audio/2026/07/14/audio_979c9f366a.mp3?filename=the_mountain-piano-documentary-567436.mp3
- **نص الترخيص على صفحة المقطع (زي ما هو):**
  > Free for use under the Pixabay Content License
- **صفحة الترخيص:** https://pixabay.com/service/license-summary/
- **من نص الترخيص (زي ما هو):**
  > Use Content without having to attribute the author (although giving credit is always appreciated by our community!)
  > You cannot sell or distribute Content (either in digital or physical form) on a Standalone basis. Standalone means where no creative effort has been applied to the Content and it remains in substantially the same form as it exists on our website.
  > If Content contains any recognisable trademarks, logos or brands, you cannot use that Content for commercial purposes in relation to goods and services.
- **قياسات تقنية:** Loudness متكامل -14.6 LUFS، المدى 4.1 LU، أعلى قمة -0.5 dBFS.
- **الاستخدام المعتمد:** خلفية تحت الكلام على -25dB مع ducking، ومن غير موسيقى في أول 2-3 ثواني.
- **حالة Content ID:** اتفحصت صفحة المقطع 6 ديسمبر 2026 وفيها شارة **«Content ID Registered»** — يعني claim متوقع على يوتيوب. حسب توثيق Pixabay: الـclaim مش بيمنع النشر، لكنه بيحط إعلانات ويمنع المونيتايز لحد ما يتشال، والحل نزاع على الـclaim بشهادة الترخيص.
- **شهادة الترخيص:** `PIXABAY_LICENSE_CERTIFICATE_567436.txt` في نفس المجلد (اتنزّلت من صفحة التراك 6 ديسمبر 2026، 09:04 UTC). بتستخدم في نزاع الـclaim على يوتيوب.
- **الاستخدام:** الفيديو الواحد الجاهز اللي اتبنى عليه مسموح؛ ممنوع أي فيديو جديد يتبني على التراك ده (قاعدة 6 ديسمبر 2026 فوق).

## مقاطع مرفوضة

### Piano for Documentaries — Fabio_Martinez (Freesound)
- كان متحمّل من Freesound (sound 731621) وميتاداتا Openverse بتقول CC0 1.0.
- **السبب:** صفحة الصوت نفسها بقت بتقول "This sound has been deleted" — المصدر مش موجود ومش قادرين نثبت الترخيص من مكانه. اترمى.

## طريقة المكس (ثابتة لحد ما تتغير بقرار)
1. الموسيقى تحت الكلام بـ25dB.
2. Ducking: توطى أوتوماتيك مع الكلام وترجع في السكتات.
3. مفيش موسيقى في أول 2-3 ثواني، تدخل تدريجي بعد أول جملة.
4. السكتات الطويلة: الموسيقى تفضل واطية، مش تعلو.
5. الفيديو النهائي على -16 LUFS و-1.5 dBTP.
