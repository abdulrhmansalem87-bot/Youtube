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
