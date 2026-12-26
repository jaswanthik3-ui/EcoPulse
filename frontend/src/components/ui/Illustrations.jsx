/** Cohesive Earthora-inspired vector illustrations and brand mark for EcoPulse. */

export function EcoLeafLogo({ className = 'w-9 h-9' }) {
  return (
    <svg viewBox="0 0 48 48" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="ecoLogoGrad" x1="0" y1="0" x2="48" y2="48" gradientUnits="userSpaceOnUse">
          <stop stopColor="#4ade80" />
          <stop offset="1" stopColor="#16a34a" />
        </linearGradient>
      </defs>
      <circle cx="24" cy="24" r="22" fill="url(#ecoLogoGrad)" fillOpacity="0.22" stroke="#4ade80" strokeWidth="1.8" />
      <path
        d="M14 31C14 19 23 13 34 13C34 25 27 34 14 31Z"
        fill="url(#ecoLogoGrad)"
      />
      <path
        d="M14 31C20 26 26 21 32 15"
        stroke="#052e16"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeOpacity="0.55"
      />
    </svg>
  );
}

export function EcoCoachBot({ className = 'w-28 h-28' }) {
  return (
    <svg viewBox="0 0 140 140" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="botBody" x1="30" y1="30" x2="110" y2="120" gradientUnits="userSpaceOnUse">
          <stop stopColor="#ffffff" />
          <stop offset="1" stopColor="#dcfce7" />
        </linearGradient>
        <linearGradient id="botScreen" x1="40" y1="45" x2="100" y2="80" gradientUnits="userSpaceOnUse">
          <stop stopColor="#093f24" />
          <stop offset="1" stopColor="#14532d" />
        </linearGradient>
      </defs>
      <ellipse cx="70" cy="128" rx="34" ry="7" fill="#16a34a" fillOpacity="0.16" />
      {/* Sprout antenna */}
      <path d="M70 36V23" stroke="#16a34a" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M70 25C62 15 51 17 50 24C57 28 66 28 70 25Z" fill="#22c55e" />
      <path d="M70 23C77 12 90 13 92 21C84 26 75 26 70 23Z" fill="#4ade80" />
      {/* Ears */}
      <rect x="26" y="54" width="12" height="24" rx="6" fill="#22c55e" />
      <rect x="102" y="54" width="12" height="24" rx="6" fill="#22c55e" />
      {/* Head */}
      <rect x="34" y="34" width="72" height="54" rx="22" fill="url(#botBody)" stroke="#86efac" strokeWidth="2.5" />
      {/* Face screen */}
      <rect x="44" y="45" width="52" height="30" rx="12" fill="url(#botScreen)" />
      {/* Eyes */}
      <circle cx="59" cy="58" r="4.5" fill="#4ade80" />
      <circle cx="81" cy="58" r="4.5" fill="#4ade80" />
      <circle cx="60.5" cy="56.5" r="1.5" fill="#ffffff" />
      <circle cx="82.5" cy="56.5" r="1.5" fill="#ffffff" />
      {/* Smile */}
      <path d="M62 66C65 70 75 70 78 66" stroke="#86efac" strokeWidth="2.5" strokeLinecap="round" />
      {/* Body */}
      <rect x="46" y="91" width="48" height="32" rx="15" fill="url(#botBody)" stroke="#86efac" strokeWidth="2" />
      <circle cx="70" cy="107" r="7" fill="#dcfce7" />
      <path d="M66 109C66 104 70 102 74 102C74 107 71 110 66 109Z" fill="#16a34a" />
      {/* Arms */}
      <path d="M46 101C36 99 30 104 31 112" stroke="#4ade80" strokeWidth="6" strokeLinecap="round" />
      <path d="M94 101C104 97 110 92 110 86" stroke="#4ade80" strokeWidth="6" strokeLinecap="round" />
      {/* Floating leaf */}
      <path d="M107 85C108 75 117 72 122 76C120 83 114 87 107 85Z" fill="#22c55e" />
    </svg>
  );
}

export function EcoGlobeIllustration({ className = 'w-56 h-56' }) {
  return (
    <svg viewBox="0 0 240 240" fill="none" className={className} aria-hidden="true">
      <defs>
        <radialGradient id="globeGlow" cx="50%" cy="50%" r="50%">
          <stop stopColor="#4ade80" stopOpacity="0.38" />
          <stop offset="1" stopColor="#4ade80" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="oceanGrad" x1="60" y1="50" x2="180" y2="190" gradientUnits="userSpaceOnUse">
          <stop stopColor="#38bdf8" />
          <stop offset="0.55" stopColor="#0284c7" />
          <stop offset="1" stopColor="#0f766e" />
        </linearGradient>
        <linearGradient id="landGrad" x1="70" y1="60" x2="170" y2="180" gradientUnits="userSpaceOnUse">
          <stop stopColor="#86efac" />
          <stop offset="1" stopColor="#16a34a" />
        </linearGradient>
      </defs>
      <circle cx="120" cy="120" r="112" fill="url(#globeGlow)" />
      {/* Orbit ring */}
      <ellipse cx="120" cy="126" rx="92" ry="26" transform="rotate(-18 120 126)" stroke="#86efac" strokeWidth="2.5" strokeDasharray="8 6" />
      {/* Planet sphere */}
      <circle cx="120" cy="120" r="70" fill="url(#oceanGrad)" />
      {/* Continents */}
      <path d="M84 82C96 74 114 78 122 88C130 98 118 110 108 112C98 114 96 128 84 126C72 124 68 94 84 82Z" fill="url(#landGrad)" />
      <path d="M132 104C148 96 168 106 172 124C176 142 162 158 148 156C136 154 134 138 126 128C118 118 120 110 132 104Z" fill="url(#landGrad)" />
      <path d="M96 144C108 140 120 148 122 160C124 170 112 178 102 174C92 170 86 150 96 144Z" fill="url(#landGrad)" />
      {/* Specular highlight */}
      <path d="M76 92C86 72 108 60 130 62" stroke="#ffffff" strokeWidth="4" strokeOpacity="0.45" strokeLinecap="round" />
      {/* Accent leaves */}
      <path d="M40 142C36 120 52 104 68 108C66 126 56 140 40 142Z" fill="#22c55e" />
      <path d="M180 86C184 68 202 62 212 72C204 86 194 90 180 86Z" fill="#4ade80" />
      <path d="M158 182C176 178 192 188 188 202C174 202 162 194 158 182Z" fill="#16a34a" />
      <circle cx="56" cy="70" r="5" fill="#fde047" />
      <circle cx="192" cy="144" r="4" fill="#bbf7d0" />
    </svg>
  );
}
