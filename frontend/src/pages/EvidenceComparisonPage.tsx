import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  AudioWaveform,
  CheckCircle2,
  Columns2,
  FileText,
  Film,
  Hash,
  HelpCircle,
  Image as ImageIcon,
  Layers,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Type,
  Upload,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { VISUAL_ASSETS } from '../constants/assets';
import { useAuth } from '../context/AuthContext';
import { useForensic } from '../context/ForensicContext';
import {
  buildEvidencePayloadItem,
  hasAttachedAnalysis,
  submitEvidenceComparison,
} from '../services/comparisonService';
import { EvidenceCompareResponse, EvidenceItem } from '../types/forensics';
import {
  calculateSha256,
  formatFileSize,
  readImageDimensions,
} from '../utils/cryptoAndValidation';
import { AnimatePresence, motion } from 'motion/react';
import { NoticeCallout, SafeMediaImage, StatusLabel } from '../components/ui/ForensicPrimitives';
import { FORENSIC_EASE } from '../components/ui/MotionPrimitives';

interface LocalCompareImage {
  name: string;
  url: string;
  size: number;
  mime: string;
  width: number;
  height: number;
  sha256: string | null;
}

export const EvidenceComparisonPage: React.FC = () => {
  const {
    demoMode,
    evidence,
    activeInvestigationId,
    investigations,
    settings,
    pushToast,
    backendHealth,
  } = useForensic();
  const { getIdToken } = useAuth();

  const [mode, setMode] = useState<'forensic' | 'image' | 'text' | 'video' | 'audio'>('forensic');

  // Phase 6 Forensic Backend Comparison State
  const [selectedIdA, setSelectedIdA] = useState<string>('');
  const [selectedIdB, setSelectedIdB] = useState<string>('');
  const [toleranceMs, setToleranceMs] = useState<number>(150);
  const [isComparing, setIsComparing] = useState<boolean>(false);
  const [compareError, setCompareError] = useState<string | null>(null);
  const [compareResult, setCompareResult] = useState<EvidenceCompareResponse | null>(null);

  const currentInvestigation = useMemo(
    () => investigations.find((i) => i.id === activeInvestigationId) || null,
    [investigations, activeInvestigationId]
  );

  const workspaceEvidence = useMemo(() => {
    if (!activeInvestigationId) return evidence;
    return evidence.filter(
      (e) => !e.investigationId || e.investigationId === activeInvestigationId
    );
  }, [evidence, activeInvestigationId]);

  const analyzedEvidence = useMemo(
    () => workspaceEvidence.filter(hasAttachedAnalysis),
    [workspaceEvidence]
  );

  const itemA = useMemo(
    () => workspaceEvidence.find((e) => e.id === selectedIdA) || null,
    [workspaceEvidence, selectedIdA]
  );
  const itemB = useMemo(
    () => workspaceEvidence.find((e) => e.id === selectedIdB) || null,
    [workspaceEvidence, selectedIdB]
  );

  const comparisonModeLabel = useMemo(() => {
    if (!itemA || !itemB) return null;
    if (itemA.mediaType === itemB.mediaType) {
      return `${itemA.mediaType.toUpperCase()} ↔ ${itemB.mediaType.toUpperCase()}`;
    }
    return `CROSS-MODAL (${itemA.mediaType.toUpperCase()} ↔ ${itemB.mediaType.toUpperCase()})`;
  }, [itemA, itemB]);

  const audioEvidenceList = useMemo(
    () => analyzedEvidence.filter((e) => e.mediaType === 'audio'),
    [analyzedEvidence]
  );

  const renderModalityIcon = (type: EvidenceItem['mediaType']) => {
    switch (type) {
      case 'image':
        return <ImageIcon className="w-3.5 h-3.5 text-tl-cyan shrink-0" />;
      case 'video':
        return <Film className="w-3.5 h-3.5 text-tl-cyan shrink-0" />;
      case 'audio':
        return <AudioWaveform className="w-3.5 h-3.5 text-tl-cyan shrink-0" />;
      case 'text':
        return <FileText className="w-3.5 h-3.5 text-tl-cyan shrink-0" />;
      default:
        return <Layers className="w-3.5 h-3.5 text-tl-muted shrink-0" />;
    }
  };

  const handleRunForensicComparison = async () => {
    setCompareError(null);

    if (!itemA || !itemB) {
      setCompareError('Select both Evidence A and Evidence B to run a comparison.');
      return;
    }
    if (itemA.id === itemB.id) {
      setCompareError('Evidence A and Evidence B must be two distinct evidence items.');
      return;
    }
    if (!hasAttachedAnalysis(itemA) || !hasAttachedAnalysis(itemB)) {
      setCompareError(
        'Both selected evidence items must have completed backend forensic analysis attached before running structured comparison.'
      );
      return;
    }

    setIsComparing(true);
    try {
      const payloadA = buildEvidencePayloadItem(itemA);
      const payloadB = buildEvidencePayloadItem(itemB);

      const result = await submitEvidenceComparison(
        {
          investigation_id: activeInvestigationId,
          evidence_a: payloadA,
          evidence_b: payloadB,
          text_content_a: itemA.mediaType === 'text' ? itemA.textContent ?? null : null,
          text_content_b: itemB.mediaType === 'text' ? itemB.textContent ?? null : null,
          time_sync_tolerance_ms: toleranceMs,
        },
        settings.apiBaseUrl,
        getIdToken
      );

      setCompareResult(result);
      pushToast({
        title: 'Evidence Comparison Complete',
        description: `${result.comparison_kind}: ${result.status.replace(/_/g, ' ')}`,
        tone: result.status === 'INCONCLUSIVE' ? 'caution' : 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Evidence comparison failed.';
      setCompareError(msg);
      pushToast({ title: 'Comparison Failed', description: msg, tone: 'alert' });
    } finally {
      setIsComparing(false);
    }
  };

  // Preserved Local Visual Image comparison state
  const [imageMode, setImageMode] = useState<'side-by-side' | 'overlay' | 'difference'>(
    'side-by-side'
  );
  const [syncZoom, setSyncZoom] = useState(1);
  const [overlayOpacity, setOverlayOpacity] = useState(50);

  const DEMO_IMG_A: LocalCompareImage = {
    name: 'transit_plaza_dusk_press_copy.jpg (DEMO A)',
    url: VISUAL_ASSETS.demoEvidenceScene,
    size: 1_482_910,
    mime: 'image/jpeg',
    width: 1200,
    height: 896,
    sha256: '4f8d2c9a71b30e5d9a1c4b22e8071f6a3c9e54b1d2089a7f3e6c1d4b8a2f9e01',
  };
  const DEMO_IMG_B: LocalCompareImage = {
    name: 'transit_plaza_recompressed_variant.jpg (DEMO B)',
    url: VISUAL_ASSETS.demoEvidenceScene,
    size: 842_310,
    mime: 'image/jpeg',
    width: 1200,
    height: 896,
    sha256: '7c2e9b4a10f58d31e6a2c4b8f9031d5e7a1c8b4d2e9f6a3c0b5d1e8f4a2c7b19',
  };

  const [imgA, setImgA] = useState<LocalCompareImage | null>(demoMode ? DEMO_IMG_A : null);
  const [imgB, setImgB] = useState<LocalCompareImage | null>(demoMode ? DEMO_IMG_B : null);

  const inputARef = useRef<HTMLInputElement | null>(null);
  const inputBRef = useRef<HTMLInputElement | null>(null);
  const blobUrlsRef = useRef<Set<string>>(new Set());

  // Preserved local text quick diff state
  const [compareTextA, setCompareTextA] = useState(
    demoMode
      ? 'Platform 7 evacuated at 17:48 following total power failure at North Transit Plaza.'
      : ''
  );
  const [compareTextB, setCompareTextB] = useState(
    demoMode
      ? 'Platform 7 experienced a 9-minute signal delay at 17:46 at Central Transit Plaza with normal boarding.'
      : ''
  );

  // Preserved local video sync state
  const [vidAUrl, setVidAUrl] = useState<string | null>(null);
  const [vidBUrl, setVidBUrl] = useState<string | null>(null);
  const vidARef = useRef<HTMLVideoElement | null>(null);
  const vidBRef = useRef<HTMLVideoElement | null>(null);
  const [vidPlaying, setVidPlaying] = useState(false);

  const trackBlobUrl = (url: string) => {
    blobUrlsRef.current.add(url);
    return url;
  };

  const revokeIfBlob = (url: string | null | undefined) => {
    if (url && url.startsWith('blob:')) {
      URL.revokeObjectURL(url);
      blobUrlsRef.current.delete(url);
    }
  };

  useEffect(() => {
    if (demoMode) {
      setImgA((prev) => {
        revokeIfBlob(prev?.url);
        return DEMO_IMG_A;
      });
      setImgB((prev) => {
        revokeIfBlob(prev?.url);
        return DEMO_IMG_B;
      });
      setCompareTextA(
        'Platform 7 evacuated at 17:48 following total power failure at North Transit Plaza.'
      );
      setCompareTextB(
        'Platform 7 experienced a 9-minute signal delay at 17:46 at Central Transit Plaza with normal boarding.'
      );
    } else {
      setImgA((prev) => (prev?.name.includes('(DEMO A)') ? null : prev));
      setImgB((prev) => (prev?.name.includes('(DEMO B)') ? null : prev));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [demoMode]);

  useEffect(() => {
    const tracked = blobUrlsRef.current;
    return () => {
      tracked.forEach((u) => URL.revokeObjectURL(u));
      tracked.clear();
    };
  }, []);

  const handleLoadCompareImage = async (slot: 'A' | 'B', file: File) => {
    const url = trackBlobUrl(URL.createObjectURL(file));
    const sha256 = await calculateSha256(file);
    let dims = { width: 0, height: 0 };
    try {
      dims = await readImageDimensions(file);
    } catch {
      // Ignore
    }
    const obj: LocalCompareImage = {
      name: file.name,
      url,
      size: file.size,
      mime: file.type || 'image/unknown',
      width: dims.width,
      height: dims.height,
      sha256,
    };
    if (slot === 'A') {
      setImgA((prev) => {
        revokeIfBlob(prev?.url);
        return obj;
      });
    } else {
      setImgB((prev) => {
        revokeIfBlob(prev?.url);
        return obj;
      });
    }
  };

  const handleClearImages = () => {
    setImgA((prev) => {
      revokeIfBlob(prev?.url);
      return null;
    });
    setImgB((prev) => {
      revokeIfBlob(prev?.url);
      return null;
    });
    setSyncZoom(1);
  };

  const toggleSyncVideos = () => {
    const a = vidARef.current;
    const b = vidBRef.current;
    if (!a || !b) return;
    if (vidPlaying) {
      a.pause();
      b.pause();
      setVidPlaying(false);
    } else {
      b.currentTime = a.currentTime;
      void a.play();
      void b.play();
      setVidPlaying(true);
    }
  };

  const hashMatch =
    imgA?.sha256 && imgB?.sha256 ? imgA.sha256 === imgB.sha256 : null;

  const isBackendConnected = backendHealth.status === 'connected';

  const statusBadgeClass = (status: EvidenceCompareResponse['status']) => {
    switch (status) {
      case 'MATCH_OBSERVED':
        return 'bg-tl-success/15 text-tl-success border-tl-success/30';
      case 'SIMILARITY_OBSERVED':
        return 'bg-tl-cyan/15 text-tl-cyan border-tl-cyan/30';
      case 'DIFFERENCES_OBSERVED':
        return 'bg-tl-caution/15 text-tl-caution border-tl-caution/30';
      case 'INCONCLUSIVE':
      default:
        return 'bg-tl-panel text-tl-muted border-tl-border';
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-3 border-b border-tl-border pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-display text-2xl font-bold tracking-tight text-tl-text">
              Evidence Comparison Lab
            </h1>
            <span className="inline-flex items-center px-2 py-0.5 rounded border border-tl-border bg-tl-panel">
              <StatusLabel status={isBackendConnected ? 'Operational' : 'Local Tool'} />
            </span>
            {currentInvestigation && (
              <span className="text-xs font-mono text-tl-muted">
                Case: {currentInvestigation.caseReference}
              </span>
            )}
          </div>
          <p className="text-sm text-tl-muted">
            Compare analyzed Image, Video, Audio, Text, or defensible Cross-Modal pairs using existing forensic outputs, plus visual overlay and synchronized playback inspection.
          </p>
        </div>

        {/* Mode selector */}
        <div className="flex flex-wrap items-center gap-1 p-1 rounded-md border border-tl-border bg-tl-panel shrink-0">
          {(
            [
              ['forensic', 'Forensic Engine', Scale],
              ['image', 'Image Lab', ImageIcon],
              ['text', 'Text Diff', Type],
              ['video', 'Video Sync', Film],
              ['audio', 'Audio Pair', AudioWaveform],
            ] as const
          ).map(([key, label, Icon]) => {
            const active = mode === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setMode(key)}
                className={`relative inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium transition-colors ${
                  active ? 'text-tl-cyan' : 'text-tl-muted hover:text-tl-text'
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="comparison-mode-tab"
                    transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                    className="absolute inset-0 rounded bg-tl-elevated border border-tl-cyan/40"
                    aria-hidden="true"
                  />
                )}
                <span className="relative z-10 inline-flex items-center gap-1.5">
                  <Icon className="w-3.5 h-3.5" />
                  <span>{label}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <AnimatePresence mode="wait">
      {/* PHASE 6 FORENSIC ENGINE COMPARISON */}
      {mode === 'forensic' && (
        <motion.div
          key="compare-forensic"
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.2, ease: FORENSIC_EASE }}
          className="space-y-5"
        >
          <NoticeCallout tone="info" title="Explainable Evidence Comparison — Limitations Enforced">
            Comparisons reuse existing analyzed forensic payloads without reprocessing media or inventing speculative confidence scores. Matching hashes do not establish common authorship, differences do not prove manipulation, and unsupported cross-modal text pairings remain explicitly INCONCLUSIVE.
          </NoticeCallout>

          {/* Selection & Configuration Card */}
          <div className="rounded-lg border border-tl-border bg-tl-panel p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-tl-border pb-3">
              <div>
                <h2 className="font-display text-sm font-semibold text-tl-text">
                  1. Select Workspace Evidence Pair
                </h2>
                <p className="text-xs text-tl-muted">
                  Analyzed items in workspace: {analyzedEvidence.length} of {workspaceEvidence.length} total
                </p>
              </div>
              {comparisonModeLabel && (
                <span className="px-2.5 py-1 rounded border border-tl-cyan/30 bg-tl-cyan/10 font-mono text-xs text-tl-cyan">
                  Mode: {comparisonModeLabel}
                </span>
              )}
            </div>

            {workspaceEvidence.length < 2 ? (
              <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-6 text-center text-xs text-tl-muted space-y-2">
                <Scale className="w-7 h-7 text-tl-muted mx-auto" />
                <p>
                  At least two analyzed evidence items in your active workspace are required for structured comparison. Run Image, Video, Audio, or Text &amp; Context analysis first.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {[
                  {
                    slot: 'A',
                    value: selectedIdA,
                    setter: setSelectedIdA,
                    item: itemA,
                    accent: 'text-tl-cyan',
                  },
                  {
                    slot: 'B',
                    value: selectedIdB,
                    setter: setSelectedIdB,
                    item: itemB,
                    accent: 'text-tl-ice',
                  },
                ].map((cfg) => (
                  <div
                    key={cfg.slot}
                    className="rounded-md border border-tl-border bg-tl-bg-secondary/50 p-3.5 space-y-2"
                  >
                    <label
                      htmlFor={`compare-select-${cfg.slot}`}
                      className={`text-xs font-semibold block ${cfg.accent}`}
                    >
                      Evidence {cfg.slot}
                    </label>
                    <select
                      id={`compare-select-${cfg.slot}`}
                      value={cfg.value}
                      onChange={(e) => {
                        cfg.setter(e.target.value);
                        setCompareError(null);
                      }}
                      className="w-full rounded border border-tl-border bg-tl-panel px-2.5 py-2 text-xs text-tl-text outline-none focus:border-tl-cyan"
                    >
                      <option value="">-- Select Evidence {cfg.slot} --</option>
                      {workspaceEvidence.map((ev) => {
                        const ready = hasAttachedAnalysis(ev);
                        return (
                          <option key={ev.id} value={ev.id} disabled={!ready}>
                            [{ev.mediaType.toUpperCase()}] {ev.fileName} {ready ? `(${ev.analysisStatus})` : '(No analysis attached)'}
                          </option>
                        );
                      })}
                    </select>
                    {cfg.item && (
                      <div className="flex items-center justify-between text-[11px] font-mono text-tl-muted pt-1">
                        <span className="inline-flex items-center gap-1.5 text-tl-text">
                          {renderModalityIcon(cfg.item.mediaType)}
                          <span>{cfg.item.id}</span>
                        </span>
                        <span className="truncate max-w-[180px]" title={cfg.item.sha256 || 'No hash'}>
                          SHA: {cfg.item.sha256 ? `${cfg.item.sha256.slice(0, 12)}...` : 'Unavailable'}
                        </span>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="flex items-center gap-2 text-xs text-tl-muted">
                <Sliders className="w-3.5 h-3.5 text-tl-cyan" />
                <span>Cross-modal sync tolerance:</span>
                <select
                  aria-label="Comparison sync tolerance"
                  value={toleranceMs}
                  onChange={(e) => setToleranceMs(Number(e.target.value))}
                  className="rounded border border-tl-border bg-tl-bg-secondary px-2 py-1 text-xs font-mono text-tl-text outline-none"
                >
                  <option value={50}>50 ms</option>
                  <option value={150}>150 ms (Default)</option>
                  <option value={250}>250 ms</option>
                  <option value={500}>500 ms</option>
                </select>
              </div>

              <div className="flex items-center gap-2">
                {compareResult && (
                  <button
                    type="button"
                    onClick={() => {
                      setCompareResult(null);
                      setCompareError(null);
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded border border-tl-border bg-tl-bg-secondary text-xs text-tl-muted hover:text-tl-text"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    <span>Clear Result</span>
                  </button>
                )}
                <button
                  type="button"
                  disabled={isComparing || workspaceEvidence.length < 2}
                  onClick={() => void handleRunForensicComparison()}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-tl-cyan text-[#07080A] text-xs font-semibold hover:bg-tl-cyan/90 disabled:opacity-50 transition-colors"
                >
                  {isComparing ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      <span>Comparing...</span>
                    </>
                  ) : (
                    <>
                      <Scale className="w-3.5 h-3.5" />
                      <span>Run Evidence Comparison</span>
                    </>
                  )}
                </button>
              </div>
            </div>

            {compareError && (
              <NoticeCallout tone="alert" title="Comparison Validation / Request Error">
                {compareError}
              </NoticeCallout>
            )}
          </div>

          {/* Comparison Output */}
          {compareResult && (
            <div className="space-y-4">
              {/* Summary Header */}
              <div className="rounded-lg border border-tl-border bg-tl-panel p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    {compareResult.status === 'INCONCLUSIVE' ? (
                      <HelpCircle className="w-5 h-5 text-tl-muted" />
                    ) : compareResult.status === 'DIFFERENCES_OBSERVED' ? (
                      <ShieldAlert className="w-5 h-5 text-tl-caution" />
                    ) : (
                      <ShieldCheck className="w-5 h-5 text-tl-success" />
                    )}
                    <h3 className="font-display text-base font-semibold text-tl-text">
                      {compareResult.evidence_a_filename} vs. {compareResult.evidence_b_filename}
                    </h3>
                    <span
                      className={`px-2 py-0.5 rounded border text-[11px] font-mono ${statusBadgeClass(compareResult.status)}`}
                    >
                      {compareResult.status}
                    </span>
                    <span className="px-2 py-0.5 rounded border border-tl-border bg-tl-bg-secondary text-[11px] font-mono text-tl-cyan">
                      {compareResult.comparison_kind}
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-tl-muted">
                    {compareResult.comparison_id} · {compareResult.processing_duration_ms} ms
                  </span>
                </div>
                <p className="text-xs text-tl-text leading-relaxed">{compareResult.summary}</p>
              </div>

              {/* Integrity Comparison */}
              <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-tl-text flex items-center gap-1.5">
                    <Hash className="w-3.5 h-3.5 text-tl-cyan" />
                    <span>Ingest SHA-256 Digest Comparison</span>
                  </span>
                  <span
                    className={`font-mono text-[11px] font-semibold ${
                      compareResult.integrity.sha256_equal ? 'text-tl-success' : 'text-tl-caution'
                    }`}
                  >
                    {compareResult.integrity.sha256_equal ? 'IDENTICAL BYTES' : 'DIFFERENT BYTES'}
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 font-mono text-[11px]">
                  <div className="rounded border border-tl-border bg-[#07080A] p-2.5">
                    <span className="text-tl-cyan block">Evidence A ({compareResult.evidence_a_id}):</span>
                    <span className="text-tl-text break-all">{compareResult.integrity.sha256_a}</span>
                  </div>
                  <div className="rounded border border-tl-border bg-[#07080A] p-2.5">
                    <span className="text-tl-ice block">Evidence B ({compareResult.evidence_b_id}):</span>
                    <span className="text-tl-text break-all">{compareResult.integrity.sha256_b}</span>
                  </div>
                </div>
                <p className="text-tl-muted">{compareResult.integrity.integrity_note}</p>
              </div>

              {/* Side-by-Side Attribute Table */}
              {compareResult.attribute_rows.length > 0 && (
                <div className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden">
                  <div className="px-4 py-3 border-b border-tl-border">
                    <h3 className="font-display text-sm font-semibold text-tl-text">
                      Side-by-Side Forensic Properties &amp; Measurements
                    </h3>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-tl-bg-secondary/60 border-b border-tl-border text-tl-muted">
                        <tr>
                          <th className="py-2.5 px-4">Attribute</th>
                          <th className="py-2.5 px-4 text-tl-cyan">Evidence A</th>
                          <th className="py-2.5 px-4 text-tl-ice">Evidence B</th>
                          <th className="py-2.5 px-4">Relation</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-tl-border/70 font-mono text-[11px]">
                        {compareResult.attribute_rows.map((row, idx) => (
                          <tr key={idx}>
                            <td className="py-2.5 px-4 font-sans text-tl-muted">{row.attribute}</td>
                            <td className="py-2.5 px-4 text-tl-text break-all">{row.value_a}</td>
                            <td className="py-2.5 px-4 text-tl-text break-all">{row.value_b}</td>
                            <td className="py-2.5 px-4">
                              <span
                                className={`px-2 py-0.5 rounded font-sans text-[10px] border ${
                                  row.relation === 'MATCH'
                                    ? 'bg-tl-success/15 text-tl-success border-tl-success/30'
                                    : row.relation === 'DIFFERENT'
                                      ? 'bg-tl-caution/15 text-tl-caution border-tl-caution/30'
                                      : 'bg-tl-bg-secondary text-tl-muted border-tl-border'
                                }`}
                              >
                                {row.relation}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Difference Observations & Text Line Diff Hunks */}
              <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-3 text-xs">
                <h3 className="font-display text-sm font-semibold text-tl-text">
                  Difference &amp; Consistency Observations
                </h3>
                {compareResult.observations.length === 0 ? (
                  <p className="text-tl-muted">No additional observations recorded.</p>
                ) : (
                  <ul className="space-y-1.5 list-disc pl-4 text-tl-text">
                    {compareResult.observations.map((obs, idx) => (
                      <li key={idx}>{obs}</li>
                    ))}
                  </ul>
                )}

                {Array.isArray(compareResult.metrics.diff_hunks) &&
                  (compareResult.metrics.diff_hunks as string[]).length > 0 && (
                    <div className="pt-2 border-t border-tl-border space-y-1.5">
                      <div className="font-semibold text-tl-text">
                        NFC-Normalized Line Diff Excerpt
                      </div>
                      <pre className="rounded border border-tl-border bg-[#07080A] p-3 font-mono text-[11px] text-tl-text overflow-x-auto max-h-56 whitespace-pre-wrap">
                        {(compareResult.metrics.diff_hunks as string[]).join('\n')}
                      </pre>
                    </div>
                  )}
              </div>

              {/* Trust Boundaries, Methodology & Limitations */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-2">
                  <div className="font-semibold text-tl-success flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4" />
                    <span>What This Comparison Establishes</span>
                  </div>
                  <ul className="list-disc pl-4 space-y-1 text-tl-text">
                    {compareResult.what_it_establishes.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                  <div className="pt-2 border-t border-tl-border">
                    <div className="font-semibold text-tl-cyan mb-1">Methods Applied</div>
                    <ul className="list-disc pl-4 space-y-1 text-tl-muted">
                      {compareResult.methodology.map((m, idx) => (
                        <li key={idx}>{m}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="rounded-lg border border-tl-caution/30 bg-tl-panel p-4 space-y-2">
                  <div className="font-semibold text-tl-caution flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4" />
                    <span>What This Cannot Establish &amp; Limitations</span>
                  </div>
                  <ul className="list-disc pl-4 space-y-1 text-tl-muted">
                    {compareResult.what_it_cannot_establish.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                    {compareResult.limitations.map((lim, idx) => (
                      <li key={`lim-${idx}`}>{lim}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          )}
        </motion.div>
      )}

      {/* PRESERVED LOCAL IMAGE COMPARISON LAB */}
      {mode === 'image' && (
        <motion.div
          key="compare-image"
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.2, ease: FORENSIC_EASE }}
          className="space-y-4"
        >
          <div className="rounded-lg border border-tl-border bg-tl-panel p-3.5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={inputARef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleLoadCompareImage('A', f);
                  e.target.value = '';
                }}
              />
              <input
                ref={inputBRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleLoadCompareImage('B', f);
                  e.target.value = '';
                }}
              />
              <button
                type="button"
                onClick={() => inputARef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-tl-border bg-tl-elevated text-xs font-medium text-tl-text hover:border-tl-cyan"
              >
                <Upload className="w-3.5 h-3.5 text-tl-cyan" />
                <span>Load Image A</span>
              </button>
              <button
                type="button"
                onClick={() => inputBRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-tl-border bg-tl-elevated text-xs font-medium text-tl-text hover:border-tl-ice"
              >
                <Upload className="w-3.5 h-3.5 text-tl-ice" />
                <span>Load Image B</span>
              </button>
              {(imgA || imgB) && (
                <button
                  type="button"
                  onClick={handleClearImages}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-tl-border bg-tl-bg-secondary text-xs text-tl-muted hover:text-tl-text"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Clear</span>
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {(
                [
                  ['side-by-side', 'Side-by-Side'],
                  ['overlay', 'Opacity Overlay'],
                  ['difference', 'Difference View'],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setImageMode(k)}
                  className={`px-2.5 py-1.5 rounded text-xs font-medium border transition-colors ${
                    imageMode === k
                      ? 'border-tl-cyan bg-tl-cyan/15 text-tl-cyan'
                      : 'border-tl-border bg-tl-bg-secondary text-tl-muted hover:text-tl-text'
                  }`}
                >
                  {lbl}
                </button>
              ))}

              <div className="flex items-center gap-1 ml-1">
                <button
                  type="button"
                  onClick={() => setSyncZoom((z) => Math.max(1, Number((z - 0.25).toFixed(2))))}
                  aria-label="Zoom out synchronized view"
                  className="p-1.5 rounded border border-tl-border bg-tl-bg-secondary text-tl-muted hover:text-tl-text"
                >
                  <ZoomOut className="w-3.5 h-3.5" />
                </button>
                <span className="font-mono text-xs text-tl-text w-12 text-center tabular-nums">
                  {Math.round(syncZoom * 100)}%
                </span>
                <button
                  type="button"
                  onClick={() => setSyncZoom((z) => Math.min(3, Number((z + 0.25).toFixed(2))))}
                  aria-label="Zoom in synchronized view"
                  className="p-1.5 rounded border border-tl-border bg-tl-bg-secondary text-tl-muted hover:text-tl-text"
                >
                  <ZoomIn className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>

          {!imgA || !imgB ? (
            <div className="rounded-lg border border-tl-border bg-tl-panel p-10 text-center text-xs text-tl-muted">
              <Columns2 className="w-7 h-7 text-tl-cyan mx-auto mb-2.5" />
              Load both Image A and Image B to perform side-by-side, opacity overlay, difference, and SHA-256 hash comparison.
            </div>
          ) : (
            <>
              {imageMode === 'side-by-side' && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {[
                    { label: 'Image A', data: imgA, accent: 'text-tl-cyan' },
                    { label: 'Image B', data: imgB, accent: 'text-tl-ice' },
                  ].map((panel) => (
                    <div
                      key={panel.label}
                      className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden"
                    >
                      <div className="px-3.5 py-2 border-b border-tl-border flex items-center justify-between text-xs bg-tl-bg-secondary/60">
                        <span className={`font-semibold ${panel.accent}`}>{panel.label}</span>
                        <span className="font-mono text-[11px] text-tl-muted truncate max-w-[240px]">
                          {panel.data.name}
                        </span>
                      </div>
                      <div className="h-[340px] bg-[#06090F] overflow-hidden flex items-center justify-center">
                        <div style={{ transform: `scale(${syncZoom})` }} className="transition-transform">
                          <SafeMediaImage
                            src={panel.data.url}
                            alt={panel.data.name}
                            className="max-h-[320px] w-auto object-contain"
                          />
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {(imageMode === 'overlay' || imageMode === 'difference') && (
                <div className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden">
                  <div className="px-4 py-2.5 border-b border-tl-border bg-tl-bg-secondary/60 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <span className="font-semibold text-tl-text">
                      {imageMode === 'overlay'
                        ? `Opacity Overlay (Image B opacity: ${overlayOpacity}%)`
                        : 'Visual Difference Blend (Dark = Identical Pixels, Bright = Delta)'}
                    </span>
                    {imageMode === 'overlay' && (
                      <div className="flex items-center gap-2">
                        <span className="text-tl-muted">A</span>
                        <input
                          type="range"
                          min={0}
                          max={100}
                          value={overlayOpacity}
                          onChange={(e) => setOverlayOpacity(Number(e.target.value))}
                          className="w-40 accent-[#37C8F5]"
                        />
                        <span className="text-tl-ice">B</span>
                      </div>
                    )}
                  </div>
                  <div className="h-[420px] bg-[#06090F] overflow-hidden flex items-center justify-center relative">
                    <div
                      className="relative inline-block transition-transform"
                      style={{ transform: `scale(${syncZoom})` }}
                    >
                      <SafeMediaImage
                        src={imgA.url}
                        alt={imgA.name}
                        className="max-h-[390px] w-auto object-contain block"
                      />
                      <img
                        src={imgB.url}
                        alt={imgB.name}
                        referrerPolicy="no-referrer"
                        style={{
                          opacity: imageMode === 'overlay' ? overlayOpacity / 100 : 1,
                          mixBlendMode: imageMode === 'difference' ? 'difference' : 'normal',
                        }}
                        className="absolute inset-0 w-full h-full object-contain pointer-events-none"
                      />
                    </div>
                  </div>
                </div>
              )}

              <div className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden">
                <div className="px-4 py-3 border-b border-tl-border flex items-center justify-between">
                  <h2 className="font-display text-sm font-semibold text-tl-text">
                    Metadata, Dimensions &amp; Integrity Comparison
                  </h2>
                  {hashMatch !== null && (
                    <span
                      className={`font-mono text-xs font-semibold ${
                        hashMatch ? 'text-tl-success' : 'text-tl-caution'
                      }`}
                    >
                      {hashMatch
                        ? '● Identical SHA-256 Digest (Bit-for-Bit Match)'
                        : '▲ Different SHA-256 Digests'}
                    </span>
                  )}
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-tl-border bg-tl-bg-secondary/60 text-tl-muted">
                        <th className="py-2.5 px-4">Attribute</th>
                        <th className="py-2.5 px-4 text-tl-cyan">Image A</th>
                        <th className="py-2.5 px-4 text-tl-ice">Image B</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-tl-border/70 font-mono">
                      <tr>
                        <td className="py-2.5 px-4 text-tl-muted font-sans">Filename</td>
                        <td className="py-2.5 px-4 text-tl-text">{imgA.name}</td>
                        <td className="py-2.5 px-4 text-tl-text">{imgB.name}</td>
                      </tr>
                      <tr>
                        <td className="py-2.5 px-4 text-tl-muted font-sans">Dimensions</td>
                        <td className="py-2.5 px-4 text-tl-text tabular-nums">
                          {imgA.width} × {imgA.height} px
                        </td>
                        <td className="py-2.5 px-4 text-tl-text tabular-nums">
                          {imgB.width} × {imgB.height} px
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2.5 px-4 text-tl-muted font-sans">File Size &amp; MIME</td>
                        <td className="py-2.5 px-4 text-tl-text tabular-nums">
                          {formatFileSize(imgA.size)} · {imgA.mime}
                        </td>
                        <td className="py-2.5 px-4 text-tl-text tabular-nums">
                          {formatFileSize(imgB.size)} · {imgB.mime}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2.5 px-4 text-tl-muted font-sans">SHA-256</td>
                        <td className="py-2.5 px-4 text-tl-text break-all">
                          {imgA.sha256 || 'Unavailable'}
                        </td>
                        <td className="py-2.5 px-4 text-tl-text break-all">
                          {imgB.sha256 || 'Unavailable'}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </motion.div>
      )}

      {/* LOCAL TEXT QUICK DIFF */}
      {mode === 'text' && (
        <motion.div
          key="compare-text"
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.2, ease: FORENSIC_EASE }}
          className="grid grid-cols-1 md:grid-cols-2 gap-4"
        >
          <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-2">
            <label className="text-xs font-semibold text-tl-cyan">Text Evidence A</label>
            <textarea
              rows={8}
              value={compareTextA}
              onChange={(e) => setCompareTextA(e.target.value)}
              placeholder="Paste first text evidence..."
              className="w-full rounded border border-tl-border bg-tl-bg-secondary p-3 text-xs text-tl-text outline-none focus:border-tl-cyan"
            />
          </div>
          <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-2">
            <label className="text-xs font-semibold text-tl-ice">Text Evidence B</label>
            <textarea
              rows={8}
              value={compareTextB}
              onChange={(e) => setCompareTextB(e.target.value)}
              placeholder="Paste second text evidence..."
              className="w-full rounded border border-tl-border bg-tl-bg-secondary p-3 text-xs text-tl-text outline-none focus:border-tl-cyan"
            />
          </div>
          <div className="md:col-span-2 rounded-lg border border-tl-border bg-tl-panel p-4 text-xs flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1">
              <div className="font-semibold text-tl-text">Local Surface Summary</div>
              <div className="font-mono text-tl-muted">
                Word count A: {compareTextA.trim() ? compareTextA.trim().split(/\s+/).length : 0} · Word count B:{' '}
                {compareTextB.trim() ? compareTextB.trim().split(/\s+/).length : 0} · Exact Match:{' '}
                {compareTextA.trim() === compareTextB.trim() ? 'Yes' : 'No'}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setMode('forensic')}
              className="px-3 py-1.5 rounded border border-tl-cyan/40 bg-tl-cyan/10 text-tl-cyan font-medium hover:bg-tl-cyan/20"
            >
              Open Full Forensic Text ↔ Text Comparison
            </button>
          </div>
        </motion.div>
      )}

      {/* LOCAL VIDEO SYNC PLAYBACK */}
      {mode === 'video' && (
        <motion.div
          key="compare-video"
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.2, ease: FORENSIC_EASE }}
          className="space-y-4"
        >
          <NoticeCallout tone="info" title="Client-Side Synchronized Playback + Forensic Video ↔ Video">
            Use this view for synchronized HTML5 browser playback, or switch to Forensic Engine to run server-assisted Video ↔ Video codec, resolution, sampled-frame dHash, and temporal cut comparisons.
          </NoticeCallout>
          <div className="rounded-lg border border-tl-border bg-tl-panel p-3.5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <label className="cursor-pointer inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-tl-border bg-tl-elevated hover:border-tl-cyan">
                <Upload className="w-3.5 h-3.5 text-tl-cyan" />
                <span>Load Video A</span>
                <input
                  type="file"
                  accept="video/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) {
                      const nextUrl = trackBlobUrl(URL.createObjectURL(f));
                      setVidAUrl((prev) => {
                        revokeIfBlob(prev);
                        return nextUrl;
                      });
                      setVidPlaying(false);
                    }
                    e.target.value = '';
                  }}
                />
              </label>
              <label className="cursor-pointer inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-tl-border bg-tl-elevated hover:border-tl-ice">
                <Upload className="w-3.5 h-3.5 text-tl-ice" />
                <span>Load Video B</span>
                <input
                  type="file"
                  accept="video/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) {
                      const nextUrl = trackBlobUrl(URL.createObjectURL(f));
                      setVidBUrl((prev) => {
                        revokeIfBlob(prev);
                        return nextUrl;
                      });
                      setVidPlaying(false);
                    }
                    e.target.value = '';
                  }}
                />
              </label>
              {(vidAUrl || vidBUrl) && (
                <button
                  type="button"
                  onClick={() => {
                    setVidAUrl((prev) => {
                      revokeIfBlob(prev);
                      return null;
                    });
                    setVidBUrl((prev) => {
                      revokeIfBlob(prev);
                      return null;
                    });
                    setVidPlaying(false);
                  }}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-tl-border bg-tl-bg-secondary text-xs text-tl-muted hover:text-tl-text"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Clear</span>
                </button>
              )}
            </div>
            <button
              type="button"
              disabled={!vidAUrl || !vidBUrl}
              onClick={toggleSyncVideos}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded bg-tl-text text-tl-bg text-xs font-semibold disabled:opacity-40"
            >
              {vidPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
              <span>{vidPlaying ? 'Pause Synchronized' : 'Play Synchronized'}</span>
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="rounded-lg border border-tl-border bg-tl-panel p-3">
              <div className="text-xs font-semibold text-tl-cyan mb-2">Video Panel A</div>
              {vidAUrl ? (
                <video
                  ref={vidARef}
                  src={vidAUrl}
                  controls
                  onEnded={() => setVidPlaying(false)}
                  onPause={() => setVidPlaying(false)}
                  className="w-full rounded bg-black max-h-72"
                />
              ) : (
                <div className="h-52 rounded border border-tl-border bg-tl-bg-secondary flex items-center justify-center text-xs text-tl-muted">
                  Load Video A to align playback
                </div>
              )}
            </div>
            <div className="rounded-lg border border-tl-border bg-tl-panel p-3">
              <div className="text-xs font-semibold text-tl-ice mb-2">Video Panel B</div>
              {vidBUrl ? (
                <video
                  ref={vidBRef}
                  src={vidBUrl}
                  controls
                  onEnded={() => setVidPlaying(false)}
                  onPause={() => setVidPlaying(false)}
                  className="w-full rounded bg-black max-h-72"
                />
              ) : (
                <div className="h-52 rounded border border-tl-border bg-tl-bg-secondary flex items-center justify-center text-xs text-tl-muted">
                  Load Video B to align playback
                </div>
              )}
            </div>
          </div>
        </motion.div>
      )}

      {/* AUDIO COMPARISON LAUNCHER */}
      {mode === 'audio' && (
        <motion.div
          key="compare-audio"
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.2, ease: FORENSIC_EASE }}
          className="space-y-4"
        >
          <NoticeCallout tone="info" title="Audio ↔ Audio Forensic Comparison">
            Compare two analyzed audio files across SHA-256 digests, duration, sample rate, channels, codec, waveform RMS/peak levels, FFT spectral centroid, noise floor, and amplitude spike counts.
          </NoticeCallout>
          <div className="rounded-lg border border-tl-border bg-tl-panel p-6 flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="text-sm font-semibold text-tl-text">
                Audio Forensic Pair Comparison ({audioEvidenceList.length} analyzed audio item(s) available)
              </div>
              <p className="text-xs text-tl-muted">
                {audioEvidenceList.length >= 2
                  ? 'Select your two analyzed audio recordings in the Forensic Engine tab to evaluate acoustic and stream deltas.'
                  : 'Analyze at least two audio recordings in Audio Forensics to compare their measurements here.'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                if (audioEvidenceList.length >= 2) {
                  setSelectedIdA(audioEvidenceList[0].id);
                  setSelectedIdB(audioEvidenceList[1].id);
                }
                setMode('forensic');
              }}
              className="px-4 py-2 rounded-md bg-tl-cyan text-[#07080A] text-xs font-semibold hover:bg-tl-cyan/90"
            >
              {audioEvidenceList.length >= 2
                ? 'Load Audio Pair into Forensic Engine'
                : 'Open Forensic Engine'}
            </button>
          </div>
        </motion.div>
      )}
      </AnimatePresence>
    </div>
  );
};
