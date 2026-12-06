/**
 * A visitor drawn as a small flat-illustrated character instead of an emoji.
 *
 * The backend still sends an emoji per persona (it encodes age, gender and
 * hair); this reads those traits out of it and draws the person. `seed` only
 * varies what the emoji leaves open (skin tone, shirt), so a crowd of the same
 * emoji still looks like different people, and the same visitor always looks
 * the same. All artwork is original, drawn here in SVG.
 */

import type { CSSProperties } from "react";

export interface Traits {
  gender: "man" | "woman" | "person";
  age: "adult" | "older" | "old";
  hair: "short" | "long" | "curly" | "bald" | "sides" | "bun";
  hairColor: "brown" | "dark" | "blond" | "red" | "white" | "grey";
  beard: boolean;
  skin: number | null;
}

const SKIN = ["#F6D3B3", "#EBB892", "#C98E66", "#9A6845", "#6B4630"];
/** Emoji skin-tone modifiers 🏻–🏿, in SKIN order. */
const TONES = ["\u{1F3FB}", "\u{1F3FC}", "\u{1F3FD}", "\u{1F3FE}", "\u{1F3FF}"];
const HAIR: Record<Traits["hairColor"], { fill: string; shade: string; brow: string }> = {
  brown: { fill: "#5A3A26", shade: "#43291A", brow: "#43291A" },
  dark: { fill: "#2A201C", shade: "#171110", brow: "#171110" },
  blond: { fill: "#E3B75C", shade: "#C79536", brow: "#B07F2A" },
  red: { fill: "#B4532C", shade: "#8E3C1D", brow: "#8E3C1D" },
  white: { fill: "#E4E0DA", shade: "#C9C3BB", brow: "#A8A29A" },
  grey: { fill: "#AFA9A2", shade: "#8F8982", brow: "#7A746D" },
};
/** Shirts: the brand burgundy first, then muted tones that sit beside it. */
const SHIRTS = ["#5E0B16", "#2F4858", "#3F6E5A", "#C8553D", "#6C5B7B", "#D9A441", "#2A2626", "#7A8B99"];
const INK = "#1F1A1A";

/** Reads a persona emoji into the traits drawn. Unknown strings fall back to an adult with short hair. */
export function traits(avatar: string): Traits {
  const has = (s: string) => avatar.includes(s);
  const female = has("♀");
  const male = has("♂");
  const t: Traits = { gender: "person", age: "adult", hair: "short", hairColor: "brown", beard: false, skin: null };

  if (has("👵")) Object.assign(t, { gender: "woman", age: "old", hair: "bun", hairColor: "white" });
  else if (has("👴")) Object.assign(t, { gender: "man", age: "old", hair: "sides", hairColor: "white", beard: false });
  else if (has("🧓")) Object.assign(t, { age: "old", hair: "short", hairColor: "grey" });
  else if (has("🧔")) Object.assign(t, { gender: "man", beard: true });
  else if (has("👩")) Object.assign(t, { gender: "woman", hair: "long" });
  else if (has("👨")) t.gender = "man";
  else if (has("👱")) Object.assign(t, { hairColor: "blond", gender: female ? "woman" : male ? "man" : "person" });

  if (t.gender === "woman" && t.hair === "short") t.hair = "long";
  if (has("🦱")) t.hair = "curly";
  if (has("🦰")) t.hairColor = "red";
  if (has("🦳")) {
    t.hairColor = "white";
    if (t.age === "adult") t.age = "older";
  }
  if (has("🦲")) {
    t.hair = "bald";
    if (t.age === "adult") t.age = "older";
  }
  const tone = TONES.findIndex((m) => has(m));
  t.skin = tone >= 0 ? tone : null;
  return t;
}

/** Small stable hash, so the same seed always picks the same skin and shirt. */
function hash(value: string): number {
  let h = 2166136261;
  for (let i = 0; i < value.length; i++) {
    h ^= value.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export function PersonaFigure({
  avatar,
  seed = avatar,
  className,
  style,
  title,
}: {
  avatar: string;
  /** Varies what the emoji leaves open. Pass something stable per visitor. */
  seed?: string | number;
  className?: string;
  style?: CSSProperties;
  /** Accessible name; omit when a parent already names the visitor. */
  title?: string;
}) {
  const t = traits(avatar);
  const h = hash(`${avatar}|${seed}`);
  const skin = SKIN[t.skin ?? h % SKIN.length];
  const shirt = SHIRTS[(h >>> 8) % SHIRTS.length];
  const hairColor = t.hairColor === "brown" && (h >>> 16) % 3 === 0 ? "dark" : t.hairColor;
  const hair = HAIR[hairColor];
  const glasses = t.age === "old" || (t.age === "older" && (h >>> 20) % 2 === 0);

  return (
    <svg
      viewBox="0 0 160 170"
      className={className}
      style={style}
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
    >
      {/* Long hair falls behind the head and shoulders. */}
      {t.hair === "long" && (
        <path d="M38 72 C34 34 56 22 80 22 C104 22 126 34 122 72 L126 128 C108 136 52 136 34 128 Z" fill={hair.shade} />
      )}
      {t.hair === "curly" && t.gender === "woman" && (
        <g fill={hair.shade}>
          <circle cx="40" cy="96" r="14" />
          <circle cx="120" cy="96" r="14" />
          <circle cx="42" cy="116" r="12" />
          <circle cx="118" cy="116" r="12" />
        </g>
      )}

      {/* Shoulders and shirt. */}
      <path d="M16 170 C16 138 42 120 80 120 C118 120 144 138 144 170 Z" fill={shirt} />
      <path d="M66 120 L80 140 L94 120 Z" fill={skin} />
      <path d="M66 120 L80 140 L94 120" fill="none" stroke="#000" strokeOpacity="0.12" strokeWidth="3" strokeLinejoin="round" />
      {/* Neck. */}
      <rect x="68" y="96" width="24" height="30" rx="10" fill={skin} />
      <rect x="68" y="96" width="24" height="14" fill="#000" fillOpacity="0.1" />

      {/* Ears and head. */}
      <circle cx="45" cy="74" r="8" fill={skin} />
      <circle cx="115" cy="74" r="8" fill={skin} />
      <ellipse cx="80" cy="68" rx="35" ry="39" fill={skin} />

      {/* Beard, under the face details. */}
      {t.beard && (
        <path
          d="M45 70 C45 104 62 116 80 116 C98 116 115 104 115 70 C111 86 104 92 96 92 C90 88 70 88 64 92 C56 92 49 86 45 70 Z"
          fill={hair.fill}
        />
      )}

      <HairTop style={t.hair} gender={t.gender} fill={hair.fill} shade={hair.shade} />

      {/* Brows, eyes, cheeks, smile. */}
      <g stroke={hair.brow} strokeWidth="3.5" strokeLinecap="round" fill="none">
        <path d="M60 60 Q66 56 72 59" />
        <path d="M88 59 Q94 56 100 60" />
      </g>
      <circle cx="66" cy="71" r="4" fill={INK} />
      <circle cx="94" cy="71" r="4" fill={INK} />
      <circle cx="67.4" cy="69.6" r="1.3" fill="#fff" />
      <circle cx="95.4" cy="69.6" r="1.3" fill="#fff" />
      <circle cx="57" cy="84" r="6" fill="#E0706A" fillOpacity="0.28" />
      <circle cx="103" cy="84" r="6" fill="#E0706A" fillOpacity="0.28" />
      <path d="M77 76 Q80 82 83 78" fill="none" stroke="#000" strokeOpacity="0.18" strokeWidth="2.5" strokeLinecap="round" />
      {t.beard ? (
        <path d="M70 94 Q80 101 90 94" fill="none" stroke={INK} strokeWidth="3" strokeLinecap="round" />
      ) : (
        <path d="M70 90 Q80 98 90 90" fill="none" stroke={INK} strokeWidth="3" strokeLinecap="round" />
      )}
      {t.age === "old" && (
        <g stroke="#000" strokeOpacity="0.16" strokeWidth="2" strokeLinecap="round" fill="none">
          <path d="M52 66 Q50 70 52 74" />
          <path d="M108 66 Q110 70 108 74" />
          <path d="M70 46 Q80 43 90 46" />
        </g>
      )}

      {glasses && (
        <g fill="#fff" fillOpacity="0.18" stroke={INK} strokeWidth="3">
          <circle cx="66" cy="71" r="11" />
          <circle cx="94" cy="71" r="11" />
          <path d="M77 70 Q80 67 83 70 M55 69 L46 66 M105 69 L114 66" fill="none" />
        </g>
      )}
    </svg>
  );
}

function HairTop({
  style,
  gender,
  fill,
  shade,
}: {
  style: Traits["hair"];
  gender: Traits["gender"];
  fill: string;
  shade: string;
}) {
  switch (style) {
    case "bald":
      return <path d="M60 38 Q70 32 80 33" fill="none" stroke="#fff" strokeOpacity="0.5" strokeWidth="4" strokeLinecap="round" />;
    case "sides":
      // Bald on top, a fringe of hair above the ears.
      return (
        <g fill={fill}>
          {[
            [49, 48, 7],
            [43, 56, 8],
            [42, 65, 7],
            [111, 48, 7],
            [117, 56, 8],
            [118, 65, 7],
          ].map(([cx, cy, r], i) => (
            <circle key={i} cx={cx} cy={cy} r={r} stroke={shade} strokeWidth="1.5" />
          ))}
          <path d="M60 38 Q70 32 80 33" fill="none" stroke="#fff" strokeOpacity="0.5" strokeWidth="4" strokeLinecap="round" />
        </g>
      );
    case "bun":
      return (
        <g>
          <circle cx="80" cy="22" r="14" fill={shade} />
          <path d="M44 66 C40 36 58 26 80 26 C102 26 120 36 116 66 C110 50 96 42 80 42 C64 42 50 50 44 66 Z" fill={fill} />
        </g>
      );
    case "long":
      return <path d="M44 74 C38 38 58 26 80 26 C104 26 122 38 116 74 C112 56 104 46 92 42 C84 52 62 56 50 54 C46 60 45 66 44 74 Z" fill={fill} />;
    case "curly":
      return (
        <g fill={fill}>
          {[
            [48, 56, 11],
            [52, 40, 12],
            [66, 30, 13],
            [82, 27, 13],
            [98, 31, 13],
            [110, 42, 12],
            [113, 57, 11],
            [80, 42, 14],
          ].map(([cx, cy, r], i) => (
            <circle key={i} cx={cx} cy={cy} r={r} />
          ))}
          {gender === "woman" && (
            <>
              <circle cx="42" cy="74" r="11" />
              <circle cx="118" cy="74" r="11" />
            </>
          )}
        </g>
      );
    default:
      return (
        <g>
          <path d="M44 68 C40 36 58 24 80 24 C104 24 121 36 116 68 C114 56 110 50 104 46 C92 50 66 50 54 44 C48 50 46 58 44 68 Z" fill={fill} />
          <path d="M54 44 C66 50 92 50 104 46" fill="none" stroke={shade} strokeWidth="3" strokeLinecap="round" />
        </g>
      );
  }
}
