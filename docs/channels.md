# القنوات — مرجع رسمي

آخر تحديث: 6 ديسمبر 2026. المصدر: وركفلو `Token inventory (read only)` اللي بيسأل
YouTube API (`channels?part=snippet,contentDetails,brandingSettings&mine=true`) لكل توكن في السيكرتس.
ممنوع التخمين في أرقام القنوات: أي شغل جديد ياخد من الجدول ده.

| بادئة التوكن (secret prefix) | channel id | الاسم على يوتيوب | الهاندل |
|---|---|---|---|
| `YOUTUBE` | `UCVblnk8Gg2eWhB5-6KN-RZw` | نجوم | `@nojoomstudio` |
| `BW_YOUTUBE` | `UC1mu2hpYay3zg8BrhcfPnOQ` | ByteWatch | `@bytewatchar` |
| `CASHCOMPASS_YOUTUBE` | `UC92ypg2KR1jh7OuVWyKIRpQ` | CashCompass | `@cashcompassar` |
| `CRAFTBITE_YOUTUBE` | `UCwNnH4H7Z7Hd3S_pSzmNHvw` | كرافت بايت | `@craftbitear` |
| `FOCUSLAB_YOUTUBE` | `UCl95NhcYMFCBpUFK0c1pdrA` | FocusLab | `@focuslabar` |
| `SPECSCOPE_YOUTUBE` | `UCAlm2UMRK0u4BFwCApV6MBA` | SpecScope | `@specscopear` |
| `WHYWORKS_YOUTUBE` | `UCbv6yKBTDLA10tZucUWXXMA` | WhyWorks | `@whyworksar` |

## نجوم و WealthRadar

`UCVblnk8Gg2eWhB5-6KN-RZw` قناة واحدة، اسمها الرسمي على يوتيوب **نجوم**، وهي نفسها اللي
محتوى **WealthRadar** بينزل عليها. الدليل (6 ديسمبر 2026):

- فيديو «أسواق المال ببساطة | WealthRadar» منشور على قناة نجوم (5 أيام قبل التاريخ ده).
- البحث جوه القناة عن `WealthRadar` بيرجّع فيديوهاتها تحت اسم نجوم.
- القناة قديمة: Joined May 1, 2020، حوالي 25 فيديو.

مفيش دليل على قناة منفصلة اسمها WealthRadar. أي وكيل بيلاقي «WealthRadar» في مكان تاني
لازم يترجمها لـ `UCVblnk8Gg2eWhB5-6KN-RZw` (بادئة `YOUTUBE`).

## قنوات من غير توكن

من التسعة، الاتنين دول مالهمش أي توكن في السيكرتس: **GarageSense** و **Scribble Pals**.
أي شغل عليهم محتاج موافقة OAuth خاصة بالقناة (نفس لينك الموافقة، مع اختيار القناة).

## صلاحيات التوكنات

التوكنات الحالية مش كلها بتكتب: توكن ByteWatch قراءة فقط (403 insufficient scopes)،
وتوكن CashCompass بيرفض الكتابة على فيديو قناة تانية (403 Forbidden). الكتابة مضمونة
بس بعد موافقة `youtube.force-ssl` جديدة لكل قناة، والتحقق بيتم بـ no-op update
والتأكد إنه رجّع 200 قبل أي تعديل حقيقي.

## ألوان القنوات (البراندنج)

الملف الرسمي: [`newsflow/branding/channels.json`](../newsflow/branding/channels.json) — إصدار 1، 6 ديسمبر 2026.
كل قيمة hex حرفية، و`null` معناها إن العنصر مش ظاهر في الفريم اللي اتسحب منه اللون، مش قيمة ناقصة.

| القناة | الخلفية | الخلفية التانية | السطح | الأساسي | الثانوي | الحبر | النص |
| --- | --- | --- | --- | --- | --- | --- | --- |
| نجوم | `#07101F` | — | `#040C16` | `#D4AF62` | `#2DDAC3` | `#040C16` | `#FFFFFF` |
| ByteWatch | `#080E28` | — | `#040C16` | `#00E0FF` | `#2DDAC3` | `#040C16` | `#FFFFFF` |
| كرافت بايت | `#4D1E0B` | `#853F25` | `#1C0B03` | `#FB933A` | `#FBE689` | `#3C1B0A` | `#FFFDF4` |
| سبيك سكوب | `#0A0E19` | — | `#17202F` | `#3AA8FD` | `#FFC33E` | `#FFFFFF` | `#FFFFFF` |
| فوكس لاب | `#0D2A2E` | `#154C47` | `#071A18` | `#5FEAD5` | `#FEE678` | `#002223` | `#FBFFFF` |
| واي ووركس | `#091B49` | `#1B3379` | `#3A5099` | `#FACC16` | `#38BDF6` | `#1D387F` | `#F8FFFF` |
| كاش كومباس | `#276F5B` | `#95D7F1` | `#E5D7AA` | `#FFC526` | `#EB3B3B` | `#121C25` | `#FFFFFF` |

منين جت الألوان: نجوم و ByteWatch من الريبو نفسه (`newsflow/cover/cover_config.json` و
`newsflow/profile.py` و `newsflow/rendering.py`). الخمسة الباقيين مسحوبين من فريم لكل قناة
(كرافت بايت `AK6i3PWBuvM`، سبيك سكوب `t5zynrqON3I`، فوكس لاب `fTWli2nGMk0`، واي ووركس
`JsCvgVj2_ko`، كاش كومباس `euI4QBnIAl0`): k-means بـ 8 عناقيد على شريط 9:16 المركزي، وبعدها
mode patch 11×11 على العناصر المسمّاة (البادج، دواير الأرقام، الأزرار، الهيدلاين، بوكس الكابشن،
شريط التقدم). لكل لون في الملف حقل `provenance` بيقول اتسحب من أنهي عنصر.

