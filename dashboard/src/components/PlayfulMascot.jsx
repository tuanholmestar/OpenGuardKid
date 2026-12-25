import React, { useId } from 'react';

const SIZE_MAP = {
  sm: 'w-10 h-10',
  md: 'w-16 h-16',
  lg: 'w-24 h-24',
  xl: 'w-32 h-32',
};

const MOOD_PALETTES = {
  happy: {
    mainStart: '#38BDF8',
    mainEnd: '#0284C7',
    earColor: '#0EA5E9',
    accent: '#FBBF24',
  },
  wave: {
    mainStart: '#38BDF8',
    mainEnd: '#2563EB',
    earColor: '#0284C7',
    accent: '#F59E0B',
  },
  shield: {
    mainStart: '#34D399',
    mainEnd: '#059669',
    earColor: '#10B981',
    accent: '#FBBF24',
  },
  sleepy: {
    mainStart: '#A5B4FC',
    mainEnd: '#6366F1',
    earColor: '#818CF8',
    accent: '#FDE047',
  },
  celebrate: {
    mainStart: '#FBBF24',
    mainEnd: '#F97316',
    earColor: '#F59E0B',
    accent: '#34D399',
  },
  locked: {
    mainStart: '#C084FC',
    mainEnd: '#7C3AED',
    earColor: '#9333EA',
    accent: '#FBBF24',
  },
};

/**
 * Guardy — Adorable Bear-Cloud Shield Guardian Mascot (100% pure inline SVG)
 */
export function PlayfulMascot({
  mood = 'happy',
  size = 'md',
  animate = true,
  className = '',
  label = 'Linh vật Guardy của OpenGuard Kids',
}) {
  const uid = useId().replace(/:/g, '');
  const palette = MOOD_PALETTES[mood] || MOOD_PALETTES.happy;
  const sizeCls = SIZE_MAP[size] || SIZE_MAP.md;

  return (
    <div
      role="img"
      aria-label={label}
      className={`inline-flex items-center justify-center select-none shrink-0 ${sizeCls} ${
        animate ? 'animate-float-slow' : ''
      } ${className}`}
    >
      <svg
        viewBox="0 0 120 120"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="w-full h-full drop-shadow-sm overflow-visible"
      >
        <defs>
          <linearGradient id={`body-${uid}`} x1="20" y1="16" x2="100" y2="108" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor={palette.mainStart} />
            <stop offset="100%" stopColor={palette.mainEnd} />
          </linearGradient>
          <linearGradient id={`face-${uid}`} x1="30" y1="30" x2="90" y2="95" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" />
            <stop offset="100%" stopColor="#FFFBEB" />
          </linearGradient>
        </defs>

        {/* Soft ground shadow */}
        <ellipse cx="60" cy="112" rx="28" ry="5" fill="#94A3B8" fillOpacity="0.22" />

        {/* Cute Round Bear Ears */}
        <circle cx="31" cy="27" r="13" fill={palette.earColor} />
        <circle cx="31" cy="27" r="7.5" fill="#FEF3C7" />
        <circle cx="89" cy="27" r="13" fill={palette.earColor} />
        <circle cx="89" cy="27" r="7.5" fill="#FEF3C7" />

        {/* Shield-Cloud Guardian Body */}
        <path
          d="M60 17C82 17 98 25 98 49C98 76 82 95 60 105C38 95 22 76 22 49C22 25 38 17 60 17Z"
          fill={`url(#body-${uid})`}
          stroke="#FFFFFF"
          strokeWidth="3.5"
        />

        {/* Cozy Cream Face & Tummy Patch */}
        <path
          d="M60 28C77 28 88 35 88 52C88 71 75 86 60 93C45 86 32 71 32 52C32 35 43 28 60 28Z"
          fill={`url(#face-${uid})`}
        />

        {/* Left & Right Little Paws */}
        {mood === 'wave' ? (
          <>
            {/* Left paw resting */}
            <ellipse cx="23" cy="64" rx="8" ry="6.5" transform="rotate(-15 23 64)" fill={palette.mainStart} stroke="#FFFFFF" strokeWidth="2.2" />
            {/* Right paw cheerfully waving high! */}
            <g className="origin-center">
              <ellipse cx="101" cy="45" rx="9" ry="7" transform="rotate(-35 101 45)" fill={palette.mainStart} stroke="#FFFFFF" strokeWidth="2.4" />
              <path d="M110 32C113 34 115 38 114 42" stroke={palette.accent} strokeWidth="2.5" strokeLinecap="round" />
              <path d="M106 27C111 28 116 32 117 37" stroke={palette.accent} strokeWidth="2" strokeLinecap="round" opacity="0.7" />
            </g>
          </>
        ) : mood === 'celebrate' ? (
          <>
            <ellipse cx="20" cy="47" rx="8.5" ry="6.5" transform="rotate(32 20 47)" fill={palette.mainStart} stroke="#FFFFFF" strokeWidth="2.2" />
            <ellipse cx="100" cy="47" rx="8.5" ry="6.5" transform="rotate(-32 100 47)" fill={palette.mainStart} stroke="#FFFFFF" strokeWidth="2.2" />
          </>
        ) : (
          <>
            <ellipse cx="23" cy="64" rx="8" ry="6.5" transform="rotate(-15 23 64)" fill={palette.mainStart} stroke="#FFFFFF" strokeWidth="2.2" />
            <ellipse cx="97" cy="64" rx="8" ry="6.5" transform="rotate(15 97 64)" fill={palette.mainStart} stroke="#FFFFFF" strokeWidth="2.2" />
          </>
        )}

        {/* Rosy Cheeks */}
        <ellipse cx="41" cy="58" rx="6" ry="3.8" fill="#FDA4AF" fillOpacity="0.78" />
        <ellipse cx="79" cy="58" rx="6" ry="3.8" fill="#FDA4AF" fillOpacity="0.78" />

        {/* Expressive Eyes based on Mood */}
        {mood === 'sleepy' ? (
          <>
            <path d="M41 49C43.5 52.5 48.5 52.5 51 49" stroke="#1E293B" strokeWidth="3" strokeLinecap="round" />
            <path d="M69 49C71.5 52.5 76.5 52.5 79 49" stroke="#1E293B" strokeWidth="3" strokeLinecap="round" />
          </>
        ) : mood === 'celebrate' ? (
          <>
            <path d="M41 51C43.5 46.5 48.5 46.5 51 51" stroke="#1E293B" strokeWidth="3.2" strokeLinecap="round" />
            <path d="M69 51C71.5 46.5 76.5 46.5 79 51" stroke="#1E293B" strokeWidth="3.2" strokeLinecap="round" />
          </>
        ) : mood === 'wave' ? (
          <>
            {/* Left sparkling eye + right cute wink */}
            <circle cx="46" cy="49" r="5" fill="#1E293B" />
            <circle cx="44.3" cy="47.2" r="1.8" fill="#FFFFFF" />
            <path d="M69 50C71.5 46 76.5 46 79 50" stroke="#1E293B" strokeWidth="3.2" strokeLinecap="round" />
          </>
        ) : (
          <>
            <circle cx="46" cy="49" r="5" fill="#1E293B" />
            <circle cx="44.3" cy="47.2" r="1.9" fill="#FFFFFF" />
            <circle cx="47.6" cy="50.8" r="0.9" fill="#FFFFFF" />
            <circle cx="74" cy="49" r="5" fill="#1E293B" />
            <circle cx="72.3" cy="47.2" r="1.9" fill="#FFFFFF" />
            <circle cx="75.6" cy="50.8" r="0.9" fill="#FFFFFF" />
          </>
        )}

        {/* Cute Little Bear Snout & Mouth */}
        <ellipse cx="60" cy="54" rx="4" ry="2.8" fill="#334155" />
        {mood === 'celebrate' ? (
          <path
            d="M52 59C52 59 55 66 60 66C65 66 68 59 68 59Z"
            fill="#FB7185"
            stroke="#1E293B"
            strokeWidth="2.2"
            strokeLinejoin="round"
          />
        ) : mood === 'sleepy' ? (
          <circle cx="60" cy="61" r="2.4" fill="#FB7185" stroke="#1E293B" strokeWidth="1.8" />
        ) : mood === 'locked' ? (
          <path d="M54 60C56.5 63 63.5 63 66 60" stroke="#1E293B" strokeWidth="2.5" strokeLinecap="round" />
        ) : (
          <path d="M52.5 59.5C55.5 64.5 64.5 64.5 67.5 59.5" stroke="#1E293B" strokeWidth="2.7" strokeLinecap="round" />
        )}

        {/* Belly Emblem (Shield Check / Cozy Lock / Heart Star) */}
        {mood === 'locked' ? (
          <g transform="translate(49, 69)">
            <rect x="3" y="8" width="16" height="13" rx="4" fill="#FBBF24" stroke="#B45309" strokeWidth="1.8" />
            <path d="M7 8V5.5C7 3.3 8.8 1.5 11 1.5C13.2 1.5 15 3.3 15 5.5V8" stroke="#B45309" strokeWidth="2" strokeLinecap="round" />
            <circle cx="11" cy="14.5" r="1.8" fill="#92400E" />
          </g>
        ) : mood === 'shield' ? (
          <g transform="translate(48, 68)">
            <path d="M12 2L21 5.5V12C21 17.5 17.2 21.8 12 23.5C6.8 21.8 3 17.5 3 12V5.5L12 2Z" fill="#10B981" stroke="#047857" strokeWidth="1.6" />
            <path d="M8.5 12.5L11 15L16 9.8" stroke="#FFFFFF" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />
          </g>
        ) : (
          <path
            d="M60 72L62.6 77.3L68.4 78.1L64.2 82.2L65.2 88L60 85.2L54.8 88L55.8 82.2L51.6 78.1L57.4 77.3L60 72Z"
            fill="#FBBF24"
            stroke="#F59E0B"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        )}

        {/* Top Crown / Floating Stars / Zzz accents */}
        {mood === 'celebrate' && (
          <>
            <path
              d="M47 18L51 8L60 14L69 8L73 18H47Z"
              fill="#FDE047"
              stroke="#D97706"
              strokeWidth="2"
              strokeLinejoin="round"
            />
            <circle cx="16" cy="24" r="3" fill="#34D399" />
            <circle cx="104" cy="22" r="3.2" fill="#FB7185" />
            <circle cx="108" cy="78" r="2.6" fill="#38BDF8" />
          </>
        )}

        {mood === 'sleepy' && (
          <g fill="#6366F1" fontWeight="800" fontFamily="Nunito, sans-serif">
            <text x="88" y="20" fontSize="11">z</text>
            <text x="96" y="13" fontSize="14">Z</text>
            <path d="M16 25C19.5 24.5 22 21.5 22.5 18C24.5 20.5 24 25 20.5 27.5C18.5 28.8 16.8 27 16 25Z" fill="#FBBF24" />
          </g>
        )}

        {(mood === 'happy' || mood === 'wave' || mood === 'shield') && (
          <>
            <path
              d="M99 14L100.8 18.2L105 20L100.8 21.8L99 26L97.2 21.8L93 20L97.2 18.2L99 14Z"
              fill="#FBBF24"
            />
            <circle cx="17" cy="34" r="2.5" fill="#FBBF24" />
          </>
        )}
      </svg>
    </div>
  );
}

const KID_THEMES = [
  {
    bg: 'bg-amber-100 border-amber-300 text-amber-900',
    motif: 'bear',
    accent: '#F59E0B',
    ear: '#FBBF24',
  },
  {
    bg: 'bg-sky-100 border-sky-300 text-sky-900',
    motif: 'cat',
    accent: '#0284C7',
    ear: '#38BDF8',
  },
  {
    bg: 'bg-emerald-100 border-emerald-300 text-emerald-900',
    motif: 'bunny',
    accent: '#059669',
    ear: '#34D399',
  },
  {
    bg: 'bg-purple-100 border-purple-300 text-purple-900',
    motif: 'star',
    accent: '#7C3AED',
    ear: '#C084FC',
  },
  {
    bg: 'bg-rose-100 border-rose-300 text-rose-900',
    motif: 'fox',
    accent: '#E11D48',
    ear: '#FB7185',
  },
];

const AVATAR_SIZE_MAP = {
  sm: 'w-8 h-8 rounded-xl',
  md: 'w-11 h-11 rounded-2xl',
  lg: 'w-14 h-14 rounded-2xl',
};

function hashName(str = '', index = 0) {
  let h = index;
  for (let i = 0; i < str.length; i += 1) {
    h = (h * 31 + str.charCodeAt(i)) >>> 0;
  }
  return h;
}

/**
 * Cheerful Pastel Kid Avatar with Cute SVG Animal/Star Motif
 */
export function KidAvatar({ name = 'Bé', index = 0, size = 'md', className = '' }) {
  const theme = KID_THEMES[hashName(name, index) % KID_THEMES.length];
  const sizeCls = AVATAR_SIZE_MAP[size] || AVATAR_SIZE_MAP.md;

  return (
    <div
      title={name}
      aria-hidden="true"
      className={`inline-flex items-center justify-center border-2 shadow-sm shrink-0 select-none ${theme.bg} ${sizeCls} ${className}`}
    >
      <svg viewBox="0 0 48 48" fill="none" className="w-4/5 h-4/5">
        {theme.motif === 'bunny' ? (
          <>
            <ellipse cx="17" cy="11" rx="4" ry="8.5" fill={theme.ear} />
            <ellipse cx="31" cy="11" rx="4" ry="8.5" fill={theme.ear} />
            <ellipse cx="17" cy="11" rx="2" ry="5.5" fill="#FFFDF7" />
            <ellipse cx="31" cy="11" rx="2" ry="5.5" fill="#FFFDF7" />
          </>
        ) : theme.motif === 'cat' || theme.motif === 'fox' ? (
          <>
            <path d="M11 21L14 9L22 16Z" fill={theme.ear} />
            <path d="M37 21L34 9L26 16Z" fill={theme.ear} />
          </>
        ) : (
          <>
            <circle cx="14" cy="14" r="5.5" fill={theme.ear} />
            <circle cx="34" cy="14" r="5.5" fill={theme.ear} />
          </>
        )}
        <circle cx="24" cy="26" r="14" fill="#FFFFFF" stroke={theme.accent} strokeWidth="2.2" />
        <circle cx="19" cy="24.5" r="2.1" fill="#1E293B" />
        <circle cx="29" cy="24.5" r="2.1" fill="#1E293B" />
        <ellipse cx="15.5" cy="28" rx="2.5" ry="1.5" fill="#FDA4AF" />
        <ellipse cx="32.5" cy="28" rx="2.5" ry="1.5" fill="#FDA4AF" />
        <path d="M20.5 29.5C22 32 26 32 27.5 29.5" stroke="#1E293B" strokeWidth="2" strokeLinecap="round" />
        {theme.motif === 'star' && (
          <path d="M24 6L25.6 9.5L29.5 10L26.6 12.6L27.4 16.4L24 14.5L20.6 16.4L21.4 12.6L18.5 10L22.4 9.5L24 6Z" fill="#FBBF24" />
        )}
      </svg>
    </div>
  );
}

/**
 * Subtle decorative floating pastel clouds & twinkling stars for Hero, Auth & Kid View
 */
export function FloatingClouds({ className = '' }) {
  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none select-none overflow-hidden absolute inset-0 ${className}`}
    >
      {/* Left fluffy cloud */}
      <svg
        viewBox="0 0 180 90"
        fill="none"
        className="w-36 sm:w-48 text-white/85 absolute -left-6 top-6 animate-float-slow"
      >
        <path
          d="M42 74H142C157 74 168 63 168 49C168 36 158 26 145 25C140 11 126 2 110 2C92 2 77 14 74 30C70 28 65 27 60 27C44 27 31 40 31 56C31 57 31 58 31.2 59C23 61 18 67 18 74H42Z"
          fill="currentColor"
        />
      </svg>

      {/* Right fluffy cloud */}
      <svg
        viewBox="0 0 180 90"
        fill="none"
        className="w-32 sm:w-44 text-sky-100/80 absolute right-4 top-10 animate-float-slow"
        style={{ animationDelay: '1.3s' }}
      >
        <path
          d="M42 74H142C157 74 168 63 168 49C168 36 158 26 145 25C140 11 126 2 110 2C92 2 77 14 74 30C70 28 65 27 60 27C44 27 31 40 31 56C31 57 31 58 31.2 59C23 61 18 67 18 74H42Z"
          fill="currentColor"
        />
      </svg>

      {/* Twinkling sunny stars */}
      <svg
        viewBox="0 0 32 32"
        fill="none"
        className="w-6 h-6 text-amber-400/70 absolute left-[18%] top-16 animate-wiggle-gentle"
      >
        <path d="M16 2L19.5 12.5L30 16L19.5 19.5L16 30L12.5 19.5L2 16L12.5 12.5L16 2Z" fill="currentColor" />
      </svg>
      <svg
        viewBox="0 0 32 32"
        fill="none"
        className="w-5 h-5 text-sky-400/60 absolute right-[22%] top-24 animate-wiggle-gentle"
        style={{ animationDelay: '0.8s' }}
      >
        <path d="M16 2L19.5 12.5L30 16L19.5 19.5L16 30L12.5 19.5L2 16L12.5 12.5L16 2Z" fill="currentColor" />
      </svg>
    </div>
  );
}

const BADGE_TONES = {
  sky: 'bg-sky-100 text-sky-900 border-sky-200',
  mint: 'bg-emerald-100 text-emerald-900 border-emerald-200',
  sunny: 'bg-amber-100 text-amber-900 border-amber-300',
  coral: 'bg-rose-100 text-rose-900 border-rose-200',
  lavender: 'bg-purple-100 text-purple-900 border-purple-200',
  neutral: 'bg-slate-100 text-slate-800 border-slate-200',
};

export function PlayfulBadge({ tone = 'sky', children, className = '', title }) {
  const toneCls = BADGE_TONES[tone] || BADGE_TONES.sky;
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-extrabold border ${toneCls} ${className}`}
    >
      {children}
    </span>
  );
}

export default PlayfulMascot;
