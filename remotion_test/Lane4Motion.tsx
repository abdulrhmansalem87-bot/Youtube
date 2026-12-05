import React, { useEffect, useState } from "react";
import {
  AbsoluteFill,
  continueRender,
  delayRender,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export const W = 1080;
export const H = 1920;
export const FPS = 30;

const BG = "#561428";
const ACCENT = "#FF6E84";
const TAG = "#96E2FF";
const GOLD = "#E9BE58";
const INK = "#0A0C16";

const CARD_FRAMES = 100;
const TAIL_FRAMES = 60;
export const LANE4_FRAMES = CARD_FRAMES * 4 + TAIL_FRAMES * 2;

const CARDS = [
  { kind: "hook" as const, text: "العناية الصباحية ٣ خطوات" },
  { kind: "step" as const, n: "١", text: "غسول لطيف" },
  { kind: "step" as const, n: "٢", text: "سيروم اختياري" },
  { kind: "step" as const, n: "٣", text: "واقٍ شمسي ٣٠" },
  { kind: "small" as const, text: "معلومات عامة وليست نصيحة طبية." },
  { kind: "small" as const, text: "المصدر: كليفلاند كلينك" },
];

const useArabicFont = () => {
  const [handle] = useState(() => delayRender("font"));
  useEffect(() => {
    let done = false;
    const finish = () => {
      if (!done) {
        done = true;
        continueRender(handle);
      }
    };
    Promise.all([
      new FontFace("NotoAr", `url(${staticFile("NotoSansArabic-Bold.ttf")})`, { weight: "700" }).load(),
      new FontFace("NotoAr", `url(${staticFile("NotoSansArabic-Regular.ttf")})`, { weight: "400" }).load(),
    ])
      .then((faces) => {
        faces.forEach((f) => document.fonts.add(f));
        finish();
      })
      .catch(finish);
    setTimeout(finish, 4000);
  }, [handle]);
};

const Background: React.FC<{ frame: number }> = ({ frame }) => {
  const drift = Math.sin(frame / 90) * 60;
  const drift2 = Math.cos(frame / 70) * 50;
  return (
    <AbsoluteFill style={{ backgroundColor: BG }}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(60% 40% at ${50 + drift / 6}% ${22 + drift2 / 12}%, rgba(255,110,132,0.28), transparent 70%)`,
        }}
      />
      <AbsoluteFill
        style={{
          background: `radial-gradient(55% 35% at ${45 - drift / 8}% ${78 - drift2 / 14}%, rgba(150,226,255,0.14), transparent 72%)`,
        }}
      />
      <AbsoluteFill
        style={{
          background: "radial-gradient(120% 90% at 50% 50%, transparent 40%, rgba(0,0,0,0.55) 100%)",
        }}
      />
      <AbsoluteFill
        style={{
          opacity: 0.07,
          backgroundImage:
            "repeating-linear-gradient(0deg, rgba(255,255,255,0.35) 0px, rgba(255,255,255,0.35) 1px, transparent 1px, transparent 6px)",
        }}
      />
    </AbsoluteFill>
  );
};

const TopBar: React.FC<{ frame: number; total: number }> = ({ frame, total }) => {
  const p = interpolate(frame, [0, total - 1], [0, 1], { extrapolateRight: "clamp" });
  return (
    <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 10, background: "rgba(255,255,255,0.08)" }}>
      <div style={{ height: "100%", width: `${p * 100}%`, background: `linear-gradient(90deg, ${ACCENT}, ${GOLD})` }} />
    </div>
  );
};

const Brand: React.FC<{ frame: number }> = ({ frame }) => {
  const { fps } = useVideoConfig();
  const s = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 22 });
  return (
    <div
      style={{
        position: "absolute",
        bottom: 96,
        width: "100%",
        textAlign: "center",
        opacity: 0.55 + 0.45 * s,
        transform: `translateY(${(1 - s) * 14}px)`,
      }}
    >
      <span style={{ color: GOLD, fontFamily: "NotoAr", fontWeight: 700, fontSize: 40, letterSpacing: 1 }}>
        نجوم
      </span>
      <span style={{ color: ACCENT, fontSize: 40, marginRight: 14 }}>•</span>
    </div>
  );
};

const Words: React.FC<{ text: string; frame: number; fps: number; size: number; delay: number; color: string; instant?: boolean }> = ({
  text,
  frame,
  fps,
  size,
  delay,
  color,
  instant,
}) => {
  const words = text.split(" ");
  return (
    <div
      dir="rtl"
      style={{
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "center",
        gap: `0 ${size * 0.24}px`,
        fontFamily: "NotoAr",
        fontWeight: 700,
        fontSize: size,
        lineHeight: 1.28,
        color,
      }}
    >
      {words.map((w, i) => {
        const s = instant
          ? 1
          : spring({
              frame: frame - delay - i * 4,
              fps,
              config: { damping: 14, stiffness: 130, mass: 0.7 },
            });
        return (
          <span
            key={i}
            style={{
              display: "inline-block",
              opacity: Math.min(1, s * 1.4),
              transform: `translateY(${(1 - s) * size * 0.45}px) scale(${0.86 + 0.14 * s})`,
            }}
          >
            {w}
          </span>
        );
      })}
    </div>
  );
};

const HookCard: React.FC<{ frame: number; fps: number }> = ({ frame, fps }) => {
  const s = spring({ frame, fps, config: { damping: 16, stiffness: 120 }, durationInFrames: 26 });
  return (
    <div style={{ position: "absolute", inset: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "0 90px" }}>
      <div
        style={{
          width: 220,
          height: 8,
          background: ACCENT,
          borderRadius: 8,
          marginBottom: 54,
        }}
      />
      <Words text={CARDS[0].text} frame={frame} fps={fps} size={104} delay={4} color="#FFFFFF" instant />
      <div
        style={{
          marginTop: 52,
          fontFamily: "NotoAr",
          fontWeight: 700,
          fontSize: 34,
          color: TAG,
          opacity: 1,
        }}
      >
        ثلاث خطوات فقط
      </div>
    </div>
  );
};

const StepCard: React.FC<{ frame: number; fps: number; n: string; text: string; idx: number }> = ({
  frame,
  fps,
  n,
  text,
  idx,
}) => {
  const badge = spring({ frame, fps, config: { damping: 12, stiffness: 140, mass: 0.8 } });
  const ring = spring({ frame: frame - 6, fps, config: { damping: 20, stiffness: 90 } });
  const dots = [1, 2, 3];
  return (
    <div style={{ position: "absolute", inset: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center" }}>
      <div style={{ position: "relative", width: 300, height: 300, marginBottom: 70 }}>
        <div
          style={{
            position: "absolute",
            inset: 0,
            borderRadius: 300,
            border: `4px solid ${ACCENT}`,
            opacity: 0.35,
            transform: `scale(${0.6 + 0.55 * ring})`,
          }}
        />
        <div
          style={{
            position: "absolute",
            inset: 34,
            borderRadius: 300,
            background: `linear-gradient(160deg, ${ACCENT}, #C9304F)`,
            boxShadow: `0 26px 70px rgba(255,110,132,0.35)`,
            transform: `scale(${badge}) rotate(${(1 - badge) * -8}deg)`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <span style={{ fontFamily: "NotoAr", fontWeight: 700, fontSize: 150, color: "#FFFFFF", lineHeight: 1 }}>{n}</span>
        </div>
      </div>
      <Words text={text} frame={frame} fps={fps} size={96} delay={10} color="#FFFFFF" />
      <div style={{ display: "flex", gap: 18, marginTop: 64 }}>
        {dots.map((d) => (
          <div
            key={d}
            style={{
              width: d === idx ? 54 : 16,
              height: 16,
              borderRadius: 16,
              background: d === idx ? ACCENT : "rgba(255,255,255,0.25)",
            }}
          />
        ))}
      </div>
    </div>
  );
};

const SmallCard: React.FC<{ frame: number; fps: number; text: string }> = ({ frame, fps, text }) => {
  const s = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 20 });
  return (
    <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center", padding: "0 120px" }}>
      <div
        dir="rtl"
        style={{
          fontFamily: "NotoAr",
          fontWeight: 400,
          fontSize: 56,
          color: "rgba(255,255,255,0.92)",
          textAlign: "center",
          lineHeight: 1.5,
          opacity: s,
          transform: `translateY(${(1 - s) * 18}px)`,
          padding: "48px 56px",
          border: "2px solid rgba(255,255,255,0.14)",
          borderRadius: 28,
          background: "rgba(0,0,0,0.18)",
        }}
      >
        {text}
      </div>
    </div>
  );
};

export const Lane4Motion: React.FC = () => {
  useArabicFont();
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const bounds: number[] = [];
  let acc = 0;
  for (let i = 0; i < CARDS.length; i++) {
    const d = i < 4 ? CARD_FRAMES : TAIL_FRAMES;
    bounds.push(acc);
    acc += d;
  }
  let active = 0;
  for (let i = 0; i < bounds.length; i++) if (frame >= bounds[i]) active = i;
  const local = frame - bounds[active];
  const fadeIn = active === 0 ? 1 : interpolate(local, [0, 6], [0, 1], { extrapolateRight: "clamp" });
  const fadeOut = interpolate(local, [ (active < 4 ? CARD_FRAMES : TAIL_FRAMES) - 8, (active < 4 ? CARD_FRAMES : TAIL_FRAMES) - 1 ], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const card = CARDS[active];

  return (
    <AbsoluteFill style={{ backgroundColor: BG }}>
      <Background frame={frame} />
      <TopBar frame={frame} total={LANE4_FRAMES} />
      <AbsoluteFill style={{ opacity: Math.min(fadeIn, fadeOut) }}>
        {card.kind === "hook" && <HookCard frame={local} fps={fps} />}
        {card.kind === "step" && <StepCard frame={local} fps={fps} n={(card as any).n} text={(card as any).text} idx={active} />}
        {card.kind === "small" && <SmallCard frame={local} fps={fps} text={(card as any).text} />}
      </AbsoluteFill>
      {active >= CARDS.length - 1 ? <Brand frame={frame - bounds[bounds.length - 1]} /> : null}
    </AbsoluteFill>
  );
};
