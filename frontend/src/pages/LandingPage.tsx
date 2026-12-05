import React from 'react';
import { useNavigate } from 'react-router-dom';
import {
  motion,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from 'motion/react';
import { ArrowRight } from 'lucide-react';
import { FORENSIC_EASE } from '../components/ui/MotionPrimitives';

const FILM_GRAIN_SVG =
  "data:image/svg+xml,%3Csvg viewBox='0 0 200 200' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E";

const EDGE_SCALE_TICKS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10] as const;

const HERO_KEYFRAMES = `
@keyframes tlHeroBgReveal {
  0% { opacity: 0.42; filter: grayscale(100%) contrast(1.22) brightness(0.74); }
  100% { opacity: 1; filter: grayscale(100%) contrast(1.26) brightness(1.18); }
}
@keyframes tlHeroBgRevealMobile {
  0% { opacity: 0.45; filter: grayscale(100%) contrast(1.16) brightness(0.72); }
  100% { opacity: 1; filter: grayscale(100%) contrast(1.20) brightness(1.08); }
}
@keyframes tlHeroKenBurns {
  0%, 100% { transform: scale(1.02); }
  50% { transform: scale(1.055); }
}
@keyframes tlHeroKenBurnsMobile {
  0%, 100% { transform: scale(1); }
  50% { transform: scale(1.028); }
}
@keyframes tlHeroFadeIn {
  0% { opacity: 0; }
  100% { opacity: 1; }
}
@keyframes tlHeroFadeUp {
  0% { opacity: 0; transform: translateY(14px); }
  100% { opacity: 1; transform: translateY(0); }
}
@keyframes tlHeroFadeDown {
  0% { opacity: 0; transform: translateY(-6px); }
  100% { opacity: 1; transform: translateY(0); }
}
@keyframes tlHeroScaleX {
  0% { opacity: 0; transform: scaleX(0.28); }
  100% { opacity: 1; transform: scaleX(1); }
}
@keyframes tlHeroScaleY {
  0% { opacity: 0; transform: scaleY(0); }
  100% { opacity: 1; transform: scaleY(1); }
}
@keyframes tlHeroHalo {
  0%, 100% { opacity: 0.36; }
  50% { opacity: 0.72; }
}
@keyframes tlHeroLightDrift {
  0%, 100% { transform: translateX(-10%); opacity: 0.06; }
  50% { transform: translateX(10%); opacity: 0.16; }
}
@keyframes tlHeroNotchDrift {
  0%, 100% { transform: translateY(-18px) rotate(45deg); }
  50% { transform: translateY(18px) rotate(45deg); }
}
@keyframes tlHeroRingPulse {
  0%, 100% { opacity: 0.38; transform: translate(-50%, -50%) scale(0.92); }
  50% { opacity: 0.85; transform: translate(-50%, -50%) scale(1.15); }
}
.tl-anim-bg {
  animation: tlHeroBgReveal 1.35s cubic-bezier(0.16, 1, 0.3, 1) both, tlHeroKenBurns 18s ease-in-out infinite;
}
@media (max-width: 639px) {
  .tl-anim-bg {
    animation: tlHeroBgRevealMobile 1.35s cubic-bezier(0.16, 1, 0.3, 1) both, tlHeroKenBurnsMobile 18s ease-in-out infinite;
  }
}
@media (prefers-reduced-motion: reduce) {
  .tl-anim { animation: none !important; opacity: 1 !important; transform: none !important; }
  .tl-anim-bg { animation: none !important; opacity: 1 !important; filter: grayscale(100%) contrast(1.26) brightness(1.18) !important; transform: scale(1) !important; }
}
@media (prefers-reduced-motion: reduce) and (max-width: 639px) {
  .tl-anim-bg { filter: grayscale(100%) contrast(1.20) brightness(1.08) !important; }
}
`;

/** Abstract geometric spatial-calibration grid & optical arc flanking the outer composition. */
const SideInspectionMotif: React.FC<{
  side: 'left' | 'right';
}> = ({ side }) => {
  const isLeft = side === 'left';

  return (
    <div
      style={{
        animation: 'tlHeroFadeIn 1s cubic-bezier(0.16, 1, 0.3, 1) 0.35s both',
      }}
      className={`tl-anim hidden xl:flex flex-col items-center justify-center gap-6 absolute top-1/2 -translate-y-1/2 ${
        isLeft ? 'left-12 2xl:left-20' : 'right-12 2xl:right-20'
      }`}
    >
      <div className="flex flex-col items-center gap-1.5 opacity-45">
        <span className="w-px h-10 bg-gradient-to-b from-transparent to-white/40" />
        <span className="w-2.5 h-px bg-white/40" />
      </div>

      <div className="relative w-24 h-24 xl:w-28 xl:h-28">
        <svg
          viewBox="0 0 96 96"
          fill="none"
          aria-hidden="true"
          className="w-full h-full text-white"
        >
          <g stroke="currentColor" strokeOpacity="0.14" strokeWidth="0.75">
            <line x1="24" y1="4" x2="24" y2="92" />
            <line x1="48" y1="4" x2="48" y2="92" />
            <line x1="72" y1="4" x2="72" y2="92" />
            <line x1="4" y1="24" x2="92" y2="24" />
            <line x1="4" y1="48" x2="92" y2="48" />
            <line x1="4" y1="72" x2="92" y2="72" />
            <rect x="4" y="4" width="88" height="88" strokeOpacity="0.18" />
          </g>
          <circle
            cx="48"
            cy="48"
            r="26"
            stroke="currentColor"
            strokeOpacity="0.2"
            strokeWidth="0.75"
            strokeDasharray="3 4"
          />
          <circle
            cx="48"
            cy="48"
            r="5.5"
            stroke="currentColor"
            strokeOpacity="0.4"
            strokeWidth="0.85"
          />
          <path
            d="M4 14V4H14 M82 4H92V14 M4 82V92H14 M82 92H92V82"
            stroke="currentColor"
            strokeOpacity="0.45"
            strokeWidth="1"
          />
          <rect
            x={isLeft ? '48' : '24'}
            y="24"
            width="24"
            height="24"
            fill="currentColor"
            fillOpacity="0.045"
            stroke="currentColor"
            strokeOpacity="0.3"
            strokeWidth="0.75"
          />
        </svg>

        <span
          style={{
            animation: `tlHeroRingPulse 5.5s ease-in-out ${isLeft ? '0s' : '1.4s'} infinite`,
          }}
          className="tl-anim absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-1.5 h-1.5 rounded-full bg-white/70"
        />
      </div>

      <div className="flex flex-col items-center gap-1.5 opacity-45">
        <span className="w-2.5 h-px bg-white/40" />
        <span className="w-px h-10 bg-gradient-to-t from-transparent to-white/40" />
      </div>
    </div>
  );
};

export const LandingPage: React.FC = () => {
  const navigate = useNavigate();
  const prefersReducedMotion = useReducedMotion();

  // GPU-composited pointer parallax values (zero React re-renders)
  const pointerX = useMotionValue(0);
  const pointerY = useMotionValue(0);
  const smoothX = useSpring(pointerX, { stiffness: 36, damping: 24, mass: 1.2 });
  const smoothY = useSpring(pointerY, { stiffness: 36, damping: 24, mass: 1.2 });
  const parallaxX = useTransform(smoothX, [-0.5, 0.5], [10, -10]);
  const parallaxY = useTransform(smoothY, [-0.5, 0.5], [8, -8]);

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (prefersReducedMotion || e.pointerType !== 'mouse') return;
    const rect = e.currentTarget.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    pointerX.set((e.clientX - rect.left) / rect.width - 0.5);
    pointerY.set((e.clientY - rect.top) / rect.height - 0.5);
  };

  const handlePointerLeave = () => {
    if (prefersReducedMotion) return;
    pointerX.set(0);
    pointerY.set(0);
  };

  return (
    <div
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      className="relative min-h-[100svh] flex flex-col bg-[#050506] text-[#F4F4F5] overflow-x-clip"
    >
      <style>{HERO_KEYFRAMES}</style>

      {/* Clipped Decorative Atmospheric & Framing Backdrop */}
      <div
        aria-hidden="true"
        className="pointer-events-none select-none absolute inset-0 overflow-hidden"
      >
        {/* Background Photograph: Balanced Grayscale Contrast, Slow Zoom & Parallax */}
        <motion.div
          style={prefersReducedMotion ? undefined : { x: parallaxX, y: parallaxY }}
          className="absolute inset-0 will-change-transform"
        >
          <picture>
            <source srcSet="/images/hero-monochrome-lens.webp" type="image/webp" />
            <img
              src="/images/hero-monochrome-lens.jpg"
              alt="High-contrast monochrome macro photograph of precision optical aperture blades"
              loading="eager"
              decoding="async"
              fetchPriority="high"
              className="tl-anim-bg w-full h-full object-cover object-[51%_46%] sm:object-center will-change-transform"
            />
          </picture>
        </motion.div>

        {/* Chiaroscuro Contrast, Rim Vignette & Soft Optical Rim Lighting */}
        {/* Portrait Mobile (< 640px) Gradients & Vignette */}
        <div className="sm:hidden absolute inset-0 bg-gradient-to-b from-[#050506]/72 via-[#050506]/32 to-[#050506]/76" />
        <div className="sm:hidden absolute inset-0 bg-[radial-gradient(ellipse_92%_48%_at_50%_49%,rgba(4,4,5,0.68)_0%,rgba(5,5,6,0.28)_60%,rgba(5,5,6,0.58)_86%,#050506_100%)]" />
        {/* Desktop & Tablet (>= 640px) Preserved Gradients & Vignette */}
        <div className="hidden sm:block absolute inset-0 bg-gradient-to-b from-[#050506]/78 via-[#050506]/16 to-[#050506]/86" />
        <div className="hidden sm:block absolute inset-0 bg-[radial-gradient(ellipse_62%_50%_at_50%_48%,rgba(4,4,5,0.62)_0%,rgba(5,5,6,0.18)_54%,rgba(5,5,6,0.74)_80%,#050506_100%)]" />
        <div
          style={{ animation: 'tlHeroHalo 14s ease-in-out infinite' }}
          className="tl-anim absolute inset-0 bg-[radial-gradient(ellipse_48%_34%_at_50%_42%,rgba(255,255,255,0.095),transparent_72%)]"
        />
        <div
          style={{ animation: 'tlHeroLightDrift 22s ease-in-out infinite' }}
          className="tl-anim absolute -inset-y-10 inset-x-0 bg-[radial-gradient(ellipse_28%_58%_at_50%_50%,rgba(255,255,255,0.12),transparent_72%)]"
        />
        {/* Subtle Film-Grain Texture */}
        <div
          style={{ backgroundImage: `url("${FILM_GRAIN_SVG}")` }}
          className="absolute inset-0 opacity-[0.048] mix-blend-overlay"
        />

        {/* Concentric Optical Halo Rings Harmonized With Background Lens */}
        <div
          style={{ animation: 'tlHeroFadeIn 1.3s cubic-bezier(0.16, 1, 0.3, 1) 0.15s both' }}
          className="tl-anim absolute inset-0 flex items-center justify-center"
        >
          <div className="relative w-[min(90vw,700px)] h-[min(90vw,700px)] rounded-full border border-white/[0.065] flex items-center justify-center">
            <div className="w-[74%] h-[74%] rounded-full border border-white/[0.045] flex items-center justify-center">
              <div className="w-[54%] h-[54%] rounded-full border border-white/[0.03]" />
            </div>
            <span className="absolute -top-1.5 left-1/2 -translate-x-1/2 w-px h-3 bg-white/25" />
            <span className="absolute -bottom-1.5 left-1/2 -translate-x-1/2 w-px h-3 bg-white/25" />
            <span className="hidden sm:block absolute top-1/2 -left-1.5 -translate-y-1/2 w-3 h-px bg-white/25" />
            <span className="hidden sm:block absolute top-1/2 -right-1.5 -translate-y-1/2 w-3 h-px bg-white/25" />
          </div>
        </div>

        {/* Outer Forensic Framing Plate, Animated Corner Brackets & Side Composition */}
        <div
          style={{ animation: 'tlHeroFadeIn 1.1s cubic-bezier(0.16, 1, 0.3, 1) 0.2s both' }}
          className="tl-anim absolute inset-3 sm:inset-5 lg:inset-7 z-10 border border-white/[0.075]"
        >
          {[
            'top-0 left-0 border-t border-l',
            'top-0 right-0 border-t border-r',
            'bottom-0 left-0 border-b border-l',
            'bottom-0 right-0 border-b border-r',
          ].map((posClass, idx) => (
            <span
              key={idx}
              style={{
                animation: `tlHeroFadeIn 0.7s cubic-bezier(0.16, 1, 0.3, 1) ${0.25 + idx * 0.05}s both`,
              }}
              className={`tl-anim absolute -m-px w-4 h-4 sm:w-5 sm:h-5 border-white/45 ${posClass}`}
            />
          ))}

          <div className="absolute top-0 left-1/2 -translate-x-1/2 w-12 h-px bg-white/30" />
          <div className="absolute bottom-0 left-1/2 -translate-x-1/2 w-12 h-px bg-white/30" />

          {/* Subtle Horizontal Framing Lines Extending Inward From Edges Without Touching Center Text */}
          <div
            style={{ animation: 'tlHeroScaleX 0.9s cubic-bezier(0.16, 1, 0.3, 1) 0.45s both' }}
            className="tl-anim hidden md:block origin-left absolute top-1/2 -translate-y-1/2 left-10 lg:left-14 w-16 xl:w-28 h-px bg-gradient-to-r from-white/25 to-transparent"
          />
          <div
            style={{ animation: 'tlHeroScaleX 0.9s cubic-bezier(0.16, 1, 0.3, 1) 0.45s both' }}
            className="tl-anim hidden md:block origin-right absolute top-1/2 -translate-y-1/2 right-10 lg:right-14 w-16 xl:w-28 h-px bg-gradient-to-l from-white/25 to-transparent"
          />

          {/* Outer Left & Right Vernier-Scale Rails */}
          {(['left', 'right'] as const).map((side) => (
            <div
              key={side}
              className={`hidden md:flex flex-col items-center justify-between absolute top-14 bottom-14 ${
                side === 'left' ? 'left-5 lg:left-8' : 'right-5 lg:right-8'
              }`}
            >
              <div className="relative h-full w-4 flex flex-col items-center justify-between py-2">
                <div className="absolute inset-y-0 left-1/2 -translate-x-1/2 w-px bg-gradient-to-b from-transparent via-white/[0.15] to-transparent" />
                {EDGE_SCALE_TICKS.map((idx) => {
                  const isCenter = idx === 5;
                  const isMajor = idx % 2 === 0;
                  return (
                    <span
                      key={idx}
                      className={`relative z-10 h-px ${
                        isCenter
                          ? 'w-4 bg-white/45'
                          : isMajor
                            ? 'w-2.5 bg-white/22'
                            : 'w-1.5 bg-white/12'
                      }`}
                    />
                  );
                })}
                <span
                  style={{ animation: 'tlHeroNotchDrift 14s ease-in-out infinite' }}
                  className="tl-anim absolute top-1/2 -translate-y-1/2 w-2 h-2 rotate-45 border border-white/40 bg-[#050506]"
                />
              </div>
            </div>
          ))}

          {/* Symmetrical Abstract Geometric Inspection Motifs Filling Outer Side Space */}
          <SideInspectionMotif side="left" />
          <SideInspectionMotif side="right" />
        </div>
      </div>

      {/* Preserved Monochrome Header */}
      <header
        style={{ animation: 'tlHeroFadeDown 0.65s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both' }}
        className="tl-anim relative z-30 w-full shrink-0 bg-gradient-to-b from-[#050506]/78 via-[#050506]/28 to-transparent"
      >
        <div className="max-w-[1440px] mx-auto h-14 sm:h-16 px-6 sm:px-10 lg:px-14 flex items-center justify-between gap-8">
          <a
            href="#top"
            className="inline-flex items-center gap-2.5 text-white whitespace-nowrap shrink-0"
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              aria-hidden="true"
              className="text-[#D4D4D8] shrink-0"
            >
              <circle cx="12" cy="12" r="8.5" stroke="currentColor" strokeWidth="1.5" />
              <circle cx="12" cy="12" r="2.75" stroke="currentColor" strokeWidth="1.5" />
              <path
                d="M12 1.5V5M12 19V22.5M1.5 12H5M19 12H22.5"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
            </svg>
            <span className="font-display text-lg font-semibold tracking-tight leading-none">
              TruthLens
            </span>
          </a>
        </div>
      </header>

      {/* Centered Suspenseful Monochrome Hero Content */}
      <main id="top" className="relative z-20 flex-1 flex items-center justify-center">
        <div className="w-full max-w-[1440px] mx-auto px-5 sm:px-12 lg:px-20 py-3 sm:py-4 lg:py-5 flex flex-col items-center justify-center text-center">
          <div className="relative w-full max-w-3xl lg:max-w-[60rem] mx-auto px-2 sm:px-8 py-2 sm:py-3 flex flex-col items-center text-center">
            {/* Vertical Alignment Stem Above Headline */}
            <div
              aria-hidden="true"
              style={{ animation: 'tlHeroScaleY 0.55s cubic-bezier(0.16, 1, 0.3, 1) 0.16s both' }}
              className="tl-anim origin-bottom w-px h-3.5 sm:h-4 bg-gradient-to-b from-transparent to-white/35 mb-2.5 sm:mb-3"
            />

            {/* Oversized Photographic-Integrated Two-Phrase Headline */}
            <h1
              className="font-display leading-[0.98] text-balance"
              style={{ fontSize: 'clamp(2.45rem, min(6vw, 8.2vh), 5.45rem)' }}
            >
              <span
                style={{ animation: 'tlHeroFadeUp 0.75s cubic-bezier(0.16, 1, 0.3, 1) 0.22s both' }}
                className="tl-anim block font-normal tracking-[-0.03em] bg-gradient-to-b from-white/92 via-[#D4D4D8]/85 to-[#A1A1AA]/72 bg-clip-text text-transparent drop-shadow-[0_6px_28px_rgba(0,0,0,0.9)]"
              >
                See beyond the image.
              </span>
              <span
                style={{ animation: 'tlHeroFadeUp 0.8s cubic-bezier(0.16, 1, 0.3, 1) 0.42s both' }}
                className="tl-anim block mt-1 sm:mt-2 font-semibold tracking-[-0.036em] bg-gradient-to-b from-white via-[#F4F4F5] to-[#D4D4D8] bg-clip-text text-transparent drop-shadow-[0_10px_38px_rgba(0,0,0,0.95)]"
              >
                Verify what is real.
              </span>
            </h1>

            {/* Optical Divider Connecting Headline & Description */}
            <div
              aria-hidden="true"
              style={{ animation: 'tlHeroScaleX 0.65s cubic-bezier(0.16, 1, 0.3, 1) 0.58s both' }}
              className="tl-anim my-3.5 sm:my-4.5 flex items-center justify-center gap-3 w-44 sm:w-56"
            >
              <span className="flex-1 h-px bg-gradient-to-r from-transparent to-white/50" />
              <span className="w-1.5 h-1.5 rotate-45 border border-white/60" />
              <span className="flex-1 h-px bg-gradient-to-l from-transparent to-white/50" />
            </div>

            {/* Supporting Description Fade-In */}
            <p
              style={{
                fontSize: 'clamp(1rem, min(1.38vw, 2.35vh), 1.24rem)',
                animation: 'tlHeroFadeUp 0.72s cubic-bezier(0.16, 1, 0.3, 1) 0.66s both',
              }}
              className="tl-anim text-[#E4E4E7] leading-[1.64] sm:leading-[1.7] max-w-xl sm:max-w-2xl lg:max-w-[44rem] mx-auto font-normal drop-shadow-[0_2px_16px_rgba(0,0,0,0.92)]"
            >
              TruthLens is an optical and contextual forensic workstation for journalists,
              researchers, and digital investigators. Inspect EXIF provenance, compression
              residuals, noise variance, frequency spectra, and cross-modal evidence inside a
              single verifiable chain of custody.
            </p>

            {/* Vertical Alignment Stem Connecting Description Directly to CTA */}
            <div
              aria-hidden="true"
              style={{ animation: 'tlHeroScaleY 0.55s cubic-bezier(0.16, 1, 0.3, 1) 0.76s both' }}
              className="tl-anim origin-top my-3 sm:my-4 w-px h-3.5 sm:h-4.5 bg-gradient-to-b from-white/35 via-white/18 to-transparent"
            />

            {/* Single Monochrome Hero CTA */}
            <div
              style={{ animation: 'tlHeroFadeUp 0.68s cubic-bezier(0.16, 1, 0.3, 1) 0.84s both' }}
              className="tl-anim w-full sm:w-auto flex items-center justify-center"
            >
              <motion.button
                type="button"
                whileHover={prefersReducedMotion ? undefined : { y: -2 }}
                whileTap={prefersReducedMotion ? undefined : { scale: 0.985 }}
                transition={{ duration: 0.22, ease: FORENSIC_EASE }}
                onClick={() => navigate('/auth')}
                className="group w-full sm:w-auto inline-flex items-center justify-center gap-2.5 px-7 sm:px-8 py-3 sm:py-3.5 rounded-md bg-[#F4F4F5] text-[#050506] text-sm font-semibold hover:bg-white shadow-[0_12px_36px_rgba(0,0,0,0.65)] hover:shadow-[0_16px_42px_rgba(255,255,255,0.14),0_14px_38px_rgba(0,0,0,0.75)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white transition-colors transition-shadow whitespace-nowrap"
              >
                <span>Discover What’s Real</span>
                <ArrowRight className="w-4 h-4 transition-transform duration-200 group-hover:translate-x-1" />
              </motion.button>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
};
