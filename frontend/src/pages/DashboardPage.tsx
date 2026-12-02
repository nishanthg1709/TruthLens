import React, { useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowUpRight,
  AudioWaveform,
  Columns2,
  Film,
  Image as ImageIcon,
  MoveHorizontal,
  Network,
  Type,
} from 'lucide-react';
import { VISUAL_ASSETS } from '../constants/assets';
import { useForensic } from '../context/ForensicContext';
import { SafeMediaImage, StatusLabel } from '../components/ui/ForensicPrimitives';

interface LabDirectoryEntry {
  index: string;
  id: string;
  title: string;
  to: string;
  summary: string;
  status: 'Operational' | 'Engine Unavailable' | 'Under Development' | 'Not Yet Available' | 'Local Tool';
  operational: boolean;
  icon: React.ComponentType<{ className?: string }>;
}

export const DashboardPage: React.FC = () => {
  const { backendHealth } = useForensic();

  const navigate = useNavigate();
  const stageRef = useRef<HTMLDivElement | null>(null);

  // Interactive Optical Split-Curtain state
  const [splitPct, setSplitPct] = useState(54);
  const [draggingSplit, setDraggingSplit] = useState(false);
  const [cursorCoords, setCursorCoords] = useState<{ x: number; y: number; cell: string }>({
    x: 648,
    y: 412,
    cell: 'r1_c2',
  });

  const labs: LabDirectoryEntry[] = useMemo(
    () => [
      {
        index: '01',
        id: 'image',
        title: 'Image Forensics',
        to: '/image-forensics',
        summary:
          backendHealth.status === 'connected'
            ? 'Operational FastAPI backend engine for EXIF metadata, ELA compression residuals, noise variance, and 2D FFT analysis.'
            : 'Interface operational with local SHA-256 custody; FastAPI backend analysis engine currently standby or unreachable.',
        status: backendHealth.status === 'connected' ? 'Operational' : 'Engine Unavailable',
        operational: true,
        icon: ImageIcon,
      },
      {
        index: '02',
        id: 'video',
        title: 'Video Forensics',
        to: '/video-forensics',
        summary:
          backendHealth.status === 'connected'
            ? 'Operational FastAPI backend engine for video container validation, deterministic frame sampling, and temporal continuity analysis.'
            : 'Interface operational with local SHA-256 custody; FastAPI backend video engine currently standby or unreachable.',
        status: backendHealth.status === 'connected' ? 'Operational' : 'Engine Unavailable',
        operational: true,
        icon: Film,
      },
      {
        index: '03',
        id: 'audio',
        title: 'Audio Forensics',
        to: '/audio-forensics',
        summary:
          backendHealth.status === 'connected'
            ? 'Operational FastAPI backend engine for 32-bit floating-point waveform dynamics, 2D spectral FFT distribution, and temporal continuity analysis.'
            : 'Interface operational with local SHA-256 custody; FastAPI backend audio engine currently standby or unreachable.',
        status: backendHealth.status === 'connected' ? 'Operational' : 'Engine Unavailable',
        operational: true,
        icon: AudioWaveform,
      },
      {
        index: '04',
        id: 'cross-modal',
        title: 'Cross-Modal Analysis',
        to: '/cross-modal',
        summary:
          backendHealth.status === 'connected'
            ? 'Operational FastAPI correlation engine synthesizing image-video perceptual frame matching, authenticated audio-visual sync, and incident chronology.'
            : 'Cross-modal correlation interface ready; FastAPI backend engine currently standby or unreachable.',
        status: backendHealth.status === 'connected' ? 'Operational' : 'Engine Unavailable',
        operational: true,
        icon: Network,
      },
      {
        index: '05',
        id: 'text',
        title: 'Text & Context Notes',
        to: '/text-analysis',
        summary:
          backendHealth.status === 'connected'
            ? 'Operational FastAPI UTF-8 forensic inspector (hashes, Unicode/BiDi anomalies, timestamps, passive URLs) plus local side-by-side claim diffing.'
            : 'Local side-by-side comparison available; FastAPI backend text forensic engine currently standby or unreachable.',
        status: backendHealth.status === 'connected' ? 'Operational' : 'Engine Unavailable',
        operational: true,
        icon: Type,
      },
      {
        index: '06',
        id: 'comparison',
        title: 'Evidence Comparison',
        to: '/comparison',
        summary:
          backendHealth.status === 'connected'
            ? 'Operational same-modality and cross-modal comparison engine alongside synchronized visual overlay, diff, and playback tools.'
            : 'Local visual overlay and hash tools active; FastAPI structured comparison engine currently standby or unreachable.',
        status: backendHealth.status === 'connected' ? 'Operational' : 'Engine Unavailable',
        operational: true,
        icon: Columns2,
      },
    ],
    [backendHealth.status]
  );

  const updateSplitFromPointer = (clientX: number) => {
    const rect = stageRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return;
    const pct = ((clientX - rect.left) / rect.width) * 100;
    setSplitPct(Math.max(8, Math.min(92, pct)));
  };

  const handleStageMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = stageRef.current?.getBoundingClientRect();
    if (!rect) return;
    const relX = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const relY = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    const col = Math.min(3, Math.floor(relX * 4));
    const row = Math.min(3, Math.floor(relY * 4));
    setCursorCoords({
      x: Math.round(relX * 1200),
      y: Math.round(relY * 896),
      cell: `r${row}_c${col}`,
    });
    if (draggingSplit) {
      updateSplitFromPointer(e.clientX);
    }
  };

  return (
    <div className="w-full">
      {/* ACT 1: Editorial Hero & Interactive Optical Curtain Workbench */}
      <section className="relative min-h-[100svh] min-h-[calc(100svh-4rem)] py-6 sm:py-8 lg:py-10 flex flex-col justify-center overflow-hidden">
        {/* Subtle Ambient Forensic Workbench Grid Texture */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(var(--tl-border-strong)_1px,transparent_1px)] [background-size:28px_28px] opacity-[0.18] [mask-image:radial-gradient(ellipse_75%_60%_at_50%_50%,#000_30%,transparent_100%)]"
        />

        {/* Multi-layered Specular Lighting Blooms */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 right-[12%] -translate-y-1/2 w-[620px] h-[620px] rounded-full bg-tl-cyan/[0.07] blur-[150px]"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-24 -left-12 w-[520px] h-[520px] rounded-full bg-tl-ice/[0.05] blur-[130px]"
        />

        <div className="relative z-10 grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 xl:gap-16 items-center w-full my-auto">
          {/* Left Column: Editorial Headline & Narrative */}
          <div className="lg:col-span-5 flex flex-col justify-center space-y-6 lg:space-y-7">
            <h1
              className="font-display font-semibold tracking-[-0.035em] text-tl-text leading-[1.06] text-balance"
              style={{ fontSize: 'clamp(2.5rem, 3.6vw, 3.85rem)' }}
            >
              <span>See beyond the image.</span>
              <span className="block mt-1 sm:mt-1.5 text-transparent bg-clip-text bg-gradient-to-r from-tl-text via-tl-text to-tl-cyan/85">
                Verify what is real.
              </span>
            </h1>

            <p className="text-base sm:text-lg lg:text-[1.125rem] text-tl-muted leading-relaxed max-w-xl font-normal">
              An explainable digital forensics workstation with an operational{' '}
              <span className="text-tl-text font-medium">Image Forensics</span> engine for EXIF
              provenance, compression residuals, noise variance, and 2D FFT—with Video, Audio, and
              Cross-Modal modules in active development.
            </p>
          </div>

          {/* Right Column: Interactive Optical Split-Curtain Comparator (Centerpiece) */}
          <div className="lg:col-span-7 flex flex-col justify-center gap-3">
            {/* Precision Optical Chassis Enclosure */}
            <div className="p-2 sm:p-2.5 rounded-3xl bg-gradient-to-b from-tl-panel/80 via-tl-panel/40 to-tl-border/30 border border-tl-border/80 shadow-[0_20px_50px_-15px_rgba(0,0,0,0.5),0_0_0_1px_rgba(255,255,255,0.05)] backdrop-blur-md">
              <div
                ref={stageRef}
                onMouseMove={handleStageMouseMove}
                onMouseUp={() => setDraggingSplit(false)}
                onMouseLeave={() => setDraggingSplit(false)}
                onPointerDown={(e) => {
                  setDraggingSplit(true);
                  updateSplitFromPointer(e.clientX);
                }}
                onPointerMove={(e) => {
                  if (draggingSplit) updateSplitFromPointer(e.clientX);
                }}
                onPointerUp={() => setDraggingSplit(false)}
                className="relative w-full h-[320px] sm:h-[380px] lg:h-[440px] xl:h-[480px] max-h-[500px] rounded-2xl bg-[#060709] overflow-hidden select-none cursor-crosshair ring-1 ring-white/10 shadow-inner"
              >
                {/* Base Layer (Right Side Revealed): High-Pass Luminance / Residual Inspection View */}
                <div className="absolute inset-0">
                  <SafeMediaImage
                    src={VISUAL_ASSETS.demoEvidenceScene}
                    alt="High-pass luminance residual inspection preview of transit plaza scene"
                    className="w-full h-full object-cover grayscale contrast-[1.85] brightness-[0.72]"
                    fallbackLabel="Optical Residual Stage"
                  />
                  {/* Calibrated 4x4 Forensic Grid */}
                  <div
                    aria-hidden="true"
                    className="absolute inset-0 grid grid-cols-4 grid-rows-4 pointer-events-none"
                  >
                    {Array.from({ length: 16 }).map((_, idx) => {
                      const r = Math.floor(idx / 4);
                      const c = idx % 4;
                      const cellId = `r${r}_c${c}`;
                      const isHighlighted = cursorCoords.cell === cellId;
                      const isFlaggedSample = cellId === 'r1_c2';
                      return (
                        <div
                          key={cellId}
                          className={`border-r border-b border-white/15 relative transition-colors duration-150 ${
                            isFlaggedSample
                              ? 'bg-[#E5AA46]/16 shadow-[inset_0_0_12px_rgba(229,170,70,0.25)]'
                              : isHighlighted
                                ? 'bg-white/8'
                                : ''
                          }`}
                        >
                          <span
                            className={`absolute top-1.5 left-2 font-mono text-[10px] ${
                              isFlaggedSample
                                ? 'text-[#E5AA46] font-semibold'
                                : isHighlighted
                                  ? 'text-white/95'
                                  : 'text-white/40'
                            }`}
                          >
                            {cellId}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* Clipped Layer (Left Side): Original Optical Capture */}
                <div
                  className="absolute inset-0 overflow-hidden"
                  style={{ clipPath: `inset(0 ${100 - splitPct}% 0 0)` }}
                >
                  <SafeMediaImage
                    src={VISUAL_ASSETS.demoEvidenceScene}
                    alt="Original photographic capture of dusk transit plaza"
                    className="w-full h-full object-cover"
                    fallbackLabel="Original Capture"
                  />
                </div>

                {/* Subtle top/bottom contrast scrims */}
                <div className="pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-black/75 to-transparent" />
                <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-black/85 to-transparent" />

                {/* Top Corner HUD Badges */}
                <div className="pointer-events-none absolute top-3.5 left-4 right-4 flex items-center justify-between">
                  <div className="px-2.5 py-1 rounded-md bg-[#0B0C0E]/85 border border-white/15 backdrop-blur-md flex items-center gap-1.5 font-mono text-[11px] text-white/90 shadow-sm">
                    <span className="w-1.5 h-1.5 rounded-full bg-white/70" />
                    <span>ORIGINAL CAPTURE</span>
                  </div>
                  <div className="px-2.5 py-1 rounded-md bg-[#0B0C0E]/85 border border-white/15 backdrop-blur-md flex items-center gap-1.5 font-mono text-[11px] text-white/90 shadow-sm">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#E5AA46] shadow-[0_0_6px_rgba(229,170,70,0.9)]" />
                    <span>4×4 LUMINANCE GRID</span>
                  </div>
                </div>

                {/* Precision Vertical Split Hairline & Drag Handle */}
                <div
                  style={{ left: `${splitPct}%` }}
                  className="pointer-events-none absolute inset-y-0 -translate-x-1/2 flex items-center justify-center"
                >
                  <div className="w-[1.5px] h-full bg-white shadow-[0_0_10px_rgba(20,119,133,0.8),0_0_4px_rgba(255,255,255,1)]" />
                  <div className="absolute w-10 h-10 rounded-full bg-[#0B0C0E]/95 border border-tl-cyan/70 text-white flex items-center justify-center shadow-[0_0_16px_rgba(20,119,133,0.4)] backdrop-blur-md ring-2 ring-white/20">
                    <MoveHorizontal className="w-4 h-4 text-tl-cyan" />
                  </div>
                </div>

                {/* Bottom Live Optical Coordinate HUD */}
                <div className="pointer-events-none absolute bottom-3.5 left-4 right-4 flex items-center justify-between gap-2">
                  <div className="px-2.5 py-1 rounded-md bg-[#0B0C0E]/85 border border-white/15 backdrop-blur-md font-mono text-[11px] text-white/90 tabular-nums flex items-center gap-2 shadow-sm">
                    <span className="w-1.5 h-1.5 rounded-full bg-tl-cyan" />
                    <span>
                      X:{String(cursorCoords.x).padStart(4, '0')} · Y:
                      {String(cursorCoords.y).padStart(4, '0')} · {cursorCoords.cell}
                    </span>
                  </div>
                  <div className="hidden sm:flex px-2.5 py-1 rounded-md bg-[#0B0C0E]/85 border border-white/15 backdrop-blur-md font-mono text-[11px] text-tl-cyan tabular-nums shadow-sm">
                    SPLIT {Math.round(splitPct)}%
                  </div>
                </div>
              </div>

              {/* Bottom External Calibration Bar */}
              <div className="flex items-center justify-between text-xs sm:text-sm text-tl-muted px-2 pt-2">
                <span className="font-mono text-xs text-tl-muted flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-tl-cyan animate-pulse" />
                  Optical Comparator Stage
                </span>
                <div className="flex items-center gap-3">
                  <span className="font-mono text-xs text-tl-muted tabular-nums">
                    Split {Math.round(splitPct)}%
                  </span>
                  <input
                    type="range"
                    min={8}
                    max={92}
                    value={Math.round(splitPct)}
                    onChange={(e) => setSplitPct(Number(e.target.value))}
                    aria-label="Adjust optical inspection split divider"
                    className="w-28 sm:w-36 accent-tl-cyan cursor-pointer"
                  />
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ACT 2: Forensic Engine Readiness & Module Capabilities */}
      <section className="min-h-[100svh] min-h-[calc(100svh-4rem)] py-6 sm:py-8 lg:py-10 flex flex-col justify-center border-t border-tl-border/70">
        <div className="w-full space-y-6 lg:space-y-8 my-auto">
          <div className="space-y-2 sm:space-y-2.5">
            <div className="text-xs font-mono uppercase tracking-wider text-tl-muted">
              Forensic Engine Readiness
            </div>
            <h2 className="font-display text-2xl sm:text-3xl lg:text-4xl font-semibold tracking-tight text-tl-text leading-tight">
              Multimodal forensic readiness across all six modules.
            </h2>
            <p className="text-sm sm:text-base text-tl-muted leading-relaxed max-w-4xl">
              TruthLens distinguishes operational backend analysis engines from client-side browser tools and modules in active development. Transparent statuses reflect true technical readiness without simulated results.
            </p>
          </div>

          {/* Compact 6-Option Grid (3×2 Desktop, 2 cols Tablet/Mobile) */}
          <div className="grid grid-cols-2 md:grid-cols-2 lg:grid-cols-3 gap-3.5 sm:gap-4.5 lg:gap-5 xl:gap-6">
            {labs.map((lab) => {
              const Icon = lab.icon;
              return (
                <button
                  key={lab.id}
                  type="button"
                  onClick={() => navigate(lab.to)}
                  className="group text-left p-4 sm:p-5 lg:p-5 xl:p-6 rounded-xl border border-tl-border bg-tl-panel/60 hover:bg-tl-panel hover:border-tl-border-strong hover:shadow-xs transition-all flex flex-col justify-between h-full min-h-[160px] sm:min-h-[175px] lg:min-h-[188px] xl:min-h-[200px]"
                >
                  <div className="space-y-2.5 sm:space-y-3 w-full">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="w-7 h-7 sm:w-8 sm:h-8 lg:w-9 lg:h-9 rounded-lg bg-tl-bg-secondary border border-tl-border flex items-center justify-center text-tl-cyan shrink-0">
                          <Icon className="w-4 h-4 sm:w-4.5 sm:h-4.5 lg:w-5 lg:h-5" />
                        </span>
                        <span className="font-mono text-xs sm:text-sm text-tl-muted tabular-nums">
                          {lab.index}
                        </span>
                      </div>
                      <ArrowUpRight className="w-4 h-4 sm:w-4.5 sm:h-4.5 text-tl-muted group-hover:text-tl-cyan group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all shrink-0" />
                    </div>

                    <div className="space-y-1">
                      <div className="font-display text-sm sm:text-base lg:text-lg font-medium text-tl-text group-hover:text-tl-cyan transition-colors truncate">
                        {lab.title}
                      </div>
                      <p className="text-xs sm:text-sm text-tl-muted leading-relaxed line-clamp-2 sm:line-clamp-3">
                        {lab.summary}
                      </p>
                    </div>
                  </div>

                  <div className="pt-3 mt-3 sm:pt-3.5 sm:mt-3.5 border-t border-tl-border/60 flex items-center justify-between gap-2 w-full">
                    <StatusLabel status={lab.status} className="text-xs sm:text-sm truncate" />
                    <span className="text-xs sm:text-sm font-medium text-tl-muted group-hover:text-tl-text transition-colors shrink-0 hidden sm:inline">
                      {lab.operational ? 'Open Lab' : lab.status === 'Local Tool' ? 'Open Tool' : 'View Status'}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
};
