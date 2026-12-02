import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  AudioWaveform,
  CheckCircle2,
  Clock,
  ExternalLink,
  FileText,
  Film,
  HelpCircle,
  Image as ImageIcon,
  Layers,
  Network,
  RefreshCw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sliders,
} from 'lucide-react';
import { NoticeCallout, StatusLabel } from '../components/ui/ForensicPrimitives';
import { useAuth } from '../context/AuthContext';
import { useForensic } from '../context/ForensicContext';
import { submitCrossModalCorrelation } from '../services/crossModalService';
import {
  CrossModalCorrelateRequest,
  CrossModalCorrelateResponse,
  EvidenceItem,
  EvidencePayloadItem,
} from '../types/forensics';

export const CrossModalPage: React.FC = () => {
  const navigate = useNavigate();
  const { getIdToken } = useAuth();
  const {
    evidence,
    activeInvestigationId,
    investigations,
    settings,
    pushToast,
    backendHealth,
  } = useForensic();

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [toleranceMs, setToleranceMs] = useState<number>(150);
  const [isCorrelating, setIsCorrelating] = useState<boolean>(false);
  const [correlationResult, setCorrelationResult] = useState<CrossModalCorrelateResponse | null>(null);
  const [correlationError, setCorrelationError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'synthesis' | 'visual_video' | 'video_audio' | 'chronology' | 'integrity'>('synthesis');

  const currentInvestigation = useMemo(() => {
    return investigations.find((i) => i.id === activeInvestigationId) || null;
  }, [investigations, activeInvestigationId]);

  // Evidence relevant to the current workspace
  const workspaceEvidence = useMemo(() => {
    if (!activeInvestigationId) return evidence;
    return evidence.filter(
      (e) => !e.investigationId || e.investigationId === activeInvestigationId
    );
  }, [evidence, activeInvestigationId]);

  // Check if an evidence item has valid forensic analysis attached
  const hasAnalysis = (item: EvidenceItem): boolean => {
    if (item.mediaType === 'image') return Boolean(item.imageAnalysis || item.analysisResult);
    if (item.mediaType === 'video') return Boolean(item.videoAnalysis);
    if (item.mediaType === 'audio') return Boolean(item.audioAnalysis);
    if (item.mediaType === 'text') return Boolean(item.textAnalysis);
    return false;
  };

  const analyzedEvidence = useMemo(() => {
    return workspaceEvidence.filter(hasAnalysis);
  }, [workspaceEvidence]);

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      if (prev.includes(id)) {
        return prev.filter((item) => item !== id);
      }
      if (prev.length >= 10) {
        pushToast({
          title: 'Maximum Evidence Limit',
          description: 'A maximum of 10 evidence items can be correlated in a single pass.',
          tone: 'caution',
        });
        return prev;
      }
      return [...prev, id];
    });
  };

  const selectAllAnalyzed = () => {
    const ids = analyzedEvidence.slice(0, 10).map((e) => e.id);
    setSelectedIds(ids);
  };

  const clearSelection = () => {
    setSelectedIds([]);
  };

  const selectedEvidenceItems = useMemo(() => {
    return selectedIds
      .map((id) => workspaceEvidence.find((e) => e.id === id))
      .filter((e): e is EvidenceItem => Boolean(e));
  }, [selectedIds, workspaceEvidence]);

  // Selected modalities breakdown
  const selectedModalities = useMemo(() => {
    return Array.from(new Set(selectedEvidenceItems.map((e) => e.mediaType)));
  }, [selectedEvidenceItems]);

  const canRunCorrelation = selectedIds.length >= 2 && selectedModalities.length >= 2 && !isCorrelating;

  const handleRunCorrelation = async () => {
    if (selectedIds.length < 2) {
      pushToast({
        title: 'Insufficient Evidence',
        description: 'Select at least 2 analyzed evidence items for cross-modal correlation.',
        tone: 'caution',
      });
      return;
    }

    if (selectedModalities.length < 2) {
      pushToast({
        title: 'Cross-Modal Requirements',
        description: 'Cross-modal correlation requires at least 2 different media modalities (e.g. Image and Video).',
        tone: 'caution',
      });
      return;
    }

    setIsCorrelating(true);
    setCorrelationError(null);

    try {
      const payloadItems: EvidencePayloadItem[] = selectedEvidenceItems.map((item) => {
        let rawImage: Record<string, unknown> | null = null;
        if (item.mediaType === 'image') {
          const raw = item.imageAnalysis?.rawResponse || item.analysisResult?.rawResponse;
          if (raw && typeof raw === 'object') {
            rawImage = raw as Record<string, unknown>;
          } else {
            rawImage = {
              success: true,
              image_properties: {
                filename: item.fileName,
                format: 'JPEG',
                mime_type: item.mimeType,
                size_bytes: item.fileSizeBytes,
                size_readable: `${Math.round(item.fileSizeBytes / 1024)} KB`,
                width: item.dimensions?.width || 1920,
                height: item.dimensions?.height || 1080,
                aspect_ratio: item.dimensions ? item.dimensions.width / item.dimensions.height : 1.78,
                pixel_count: item.dimensions ? item.dimensions.width * item.dimensions.height : 2073600,
                mode: 'RGB',
                has_transparency: false,
                perceptual_hash: null,
              },
              sha256: item.sha256 || '0'.repeat(64),
              analyses: [],
              assessment: { status: 'COMPLETE', summary: 'Image analysis', limitations: [] },
            };
          }
        }

        return {
          evidence_id: item.id,
          media_type: item.mediaType as 'image' | 'video' | 'audio' | 'text',
          file_name: item.fileName,
          sha256: item.sha256 || '0'.repeat(64),
          analysis_id:
            item.mediaType === 'audio'
              ? item.audioAnalysis?.analysis_id
              : item.mediaType === 'text'
                ? item.textAnalysis?.analysis_id
                : undefined,
          image_analysis: rawImage,
          video_analysis: item.mediaType === 'video' ? item.videoAnalysis : undefined,
          audio_analysis: item.mediaType === 'audio' ? item.audioAnalysis : undefined,
          text_analysis: item.mediaType === 'text' ? item.textAnalysis : undefined,
        };
      });

      const request: CrossModalCorrelateRequest = {
        investigation_id: activeInvestigationId,
        evidence_items: payloadItems,
        time_sync_tolerance_ms: toleranceMs,
      };

      const result = await submitCrossModalCorrelation(
        request,
        settings.apiBaseUrl,
        getIdToken
      );

      setCorrelationResult(result);
      setActiveTab('synthesis');
      pushToast({
        title: 'Correlation Complete',
        description: `Evaluated ${result.evidence_count} evidence items across ${selectedModalities.join(', ')}.`,
        tone: 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Cross-modal correlation failed.';
      setCorrelationError(msg);
      pushToast({
        title: 'Correlation Failed',
        description: msg,
        tone: 'alert',
      });
    } finally {
      setIsCorrelating(false);
    }
  };

  const renderModalityIcon = (type: string) => {
    switch (type) {
      case 'image':
        return <ImageIcon className="w-3.5 h-3.5 text-tl-cyan" />;
      case 'video':
        return <Film className="w-3.5 h-3.5 text-tl-cyan" />;
      case 'audio':
        return <AudioWaveform className="w-3.5 h-3.5 text-tl-cyan" />;
      case 'text':
        return <FileText className="w-3.5 h-3.5 text-tl-cyan" />;
      default:
        return <Layers className="w-3.5 h-3.5 text-tl-muted" />;
    }
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 border-b border-tl-border pb-5">
        <div className="space-y-1.5 max-w-2xl">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-2xl font-bold tracking-tight text-tl-text">
              Cross-Modal Analysis
            </h1>
            <span className="inline-flex items-center px-2 py-0.5 rounded border border-tl-border bg-tl-panel">
              <StatusLabel status="Operational" />
            </span>
            {currentInvestigation && (
              <span className="text-xs font-mono text-tl-muted">
                Case: {currentInvestigation.caseReference}
              </span>
            )}
          </div>
          <p className="text-sm text-tl-muted leading-relaxed">
            Multi-evidence consistency synthesis correlating visual frame matching, audio-visual timeline synchronization, and container provenance metadata.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 shrink-0">
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-tl-border bg-tl-bg-secondary text-xs">
            <Sliders className="w-3.5 h-3.5 text-tl-muted" />
            <span className="text-tl-muted">Tolerance:</span>
            <input
              type="number"
              min={50}
              max={1000}
              step={25}
              value={toleranceMs}
              onChange={(e) => setToleranceMs(Math.max(50, Math.min(1000, Number(e.target.value))))}
              className="w-16 bg-transparent text-right font-mono text-xs text-tl-text outline-none border-b border-tl-border focus:border-tl-cyan"
            />
            <span className="text-tl-muted">ms</span>
          </div>

          <button
            type="button"
            onClick={handleRunCorrelation}
            disabled={!canRunCorrelation}
            aria-busy={isCorrelating}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-md text-xs font-medium transition-colors ${
              canRunCorrelation
                ? 'bg-tl-cyan text-[#07080A] hover:bg-tl-cyan/90 cursor-pointer shadow-sm'
                : 'border border-tl-border bg-tl-panel text-tl-muted cursor-not-allowed opacity-60'
            }`}
          >
            {isCorrelating ? (
              <>
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                <span>Correlating Evidence...</span>
              </>
            ) : (
              <>
                <Network className="w-3.5 h-3.5" />
                <span>Run Cross-Modal Correlation ({selectedIds.length})</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Main Grid: Evidence Selector (4 cols) & Results Workspace (8 cols) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Left 4 cols: Evidence Selector */}
        <div className="xl:col-span-4 space-y-4">
          <section className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden">
            <div className="px-4 py-3 border-b border-tl-border bg-tl-bg-secondary/60 flex items-center justify-between text-xs">
              <div className="flex items-center gap-2 font-medium text-tl-text">
                <Layers className="w-4 h-4 text-tl-muted" />
                <span>Investigation Evidence</span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={selectAllAnalyzed}
                  disabled={analyzedEvidence.length === 0}
                  className="text-[11px] text-tl-cyan hover:underline disabled:opacity-40 disabled:no-underline"
                >
                  Select All
                </button>
                <span className="text-tl-border">|</span>
                <button
                  type="button"
                  onClick={clearSelection}
                  disabled={selectedIds.length === 0}
                  className="text-[11px] text-tl-muted hover:text-tl-text disabled:opacity-40"
                >
                  Clear
                </button>
              </div>
            </div>

            <div className="p-3 space-y-2 max-h-[580px] overflow-y-auto">
              {workspaceEvidence.length === 0 ? (
                <div className="p-6 text-center space-y-2">
                  <p className="text-xs text-tl-muted">No evidence staged in this workspace.</p>
                  <button
                    type="button"
                    onClick={() => navigate('/workspace')}
                    className="inline-flex items-center gap-1.5 text-xs text-tl-cyan hover:underline"
                  >
                    <span>Open Evidence Workspace</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                </div>
              ) : (
                workspaceEvidence.map((item) => {
                  const isAnalyzed = hasAnalysis(item);
                  const isSelected = selectedIds.includes(item.id);

                  return (
                    <div
                      key={item.id}
                      onClick={() => isAnalyzed && toggleSelect(item.id)}
                      className={`p-3 rounded-md border transition-all text-xs ${
                        !isAnalyzed
                          ? 'border-tl-border/40 bg-tl-bg-secondary/20 opacity-55 cursor-not-allowed'
                          : isSelected
                            ? 'border-tl-cyan/60 bg-tl-cyan/5 cursor-pointer shadow-sm'
                            : 'border-tl-border bg-tl-bg-secondary/50 hover:border-tl-border-strong cursor-pointer'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2.5">
                        <div className="flex items-center gap-2 min-w-0">
                          <input
                            type="checkbox"
                            checked={isSelected}
                            disabled={!isAnalyzed}
                            onChange={() => {}}
                            className="rounded border-tl-border text-tl-cyan focus:ring-0 cursor-pointer"
                          />
                          {renderModalityIcon(item.mediaType)}
                          <span className="font-medium text-tl-text truncate max-w-[190px]" title={item.fileName}>
                            {item.fileName}
                          </span>
                        </div>
                        <span className="font-mono text-[10px] text-tl-muted shrink-0">
                          {item.id}
                        </span>
                      </div>

                      <div className="mt-2 flex items-center justify-between text-[11px] text-tl-muted">
                        <span className="capitalize">{item.mediaType}</span>
                        {isAnalyzed ? (
                          <span className="text-tl-cyan inline-flex items-center gap-1">
                            <CheckCircle2 className="w-3 h-3" />
                            Analyzed
                          </span>
                        ) : (
                          <span className="text-tl-alert inline-flex items-center gap-1">
                            <AlertCircle className="w-3 h-3" />
                            Unanalyzed
                          </span>
                        )}
                      </div>

                      {item.sha256 && (
                        <div className="mt-1 font-mono text-[10px] text-tl-muted/80 truncate" title={item.sha256}>
                          SHA: {item.sha256}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>

            <div className="p-3 border-t border-tl-border bg-tl-bg-secondary/40 text-[11px] text-tl-muted flex items-center justify-between">
              <span>Selected: {selectedIds.length} / 10 max</span>
              <span>Modalities: {selectedModalities.length}</span>
            </div>
          </section>

          {/* Guidance Callout */}
          <NoticeCallout tone="info" title="Correlation Prerequisites">
            Select at least 2 analyzed evidence items across different modalities (e.g. 1 photo and 1 video). If an item is unanalyzed, open its specialized forensic page first to generate baseline analysis data.
          </NoticeCallout>
        </div>

        {/* Right 8 cols: Analytical Workspace */}
        <div className="xl:col-span-8 space-y-5">
          {correlationError && (
            <NoticeCallout tone="alert" title="Correlation Error">
              {correlationError}
            </NoticeCallout>
          )}

          {correlationResult ? (
            <div className="space-y-5">
              {/* Workspace Navigation Tabs */}
              <div className="flex border-b border-tl-border bg-tl-panel rounded-t-lg overflow-x-auto text-xs">
                <button
                  type="button"
                  onClick={() => setActiveTab('synthesis')}
                  className={`flex items-center gap-2 px-4 py-3 font-medium border-b-2 transition-colors whitespace-nowrap ${
                    activeTab === 'synthesis'
                      ? 'border-tl-cyan text-tl-cyan bg-tl-bg-secondary/40'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <Scale className="w-3.5 h-3.5" />
                  <span>Executive Synthesis</span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab('visual_video')}
                  className={`flex items-center gap-2 px-4 py-3 font-medium border-b-2 transition-colors whitespace-nowrap ${
                    activeTab === 'visual_video'
                      ? 'border-tl-cyan text-tl-cyan bg-tl-bg-secondary/40'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <Film className="w-3.5 h-3.5" />
                  <span>Image ↔ Video ({correlationResult.image_video_correlations.length})</span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab('video_audio')}
                  className={`flex items-center gap-2 px-4 py-3 font-medium border-b-2 transition-colors whitespace-nowrap ${
                    activeTab === 'video_audio'
                      ? 'border-tl-cyan text-tl-cyan bg-tl-bg-secondary/40'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <AudioWaveform className="w-3.5 h-3.5" />
                  <span>Video ↔ Audio ({correlationResult.video_audio_correlations.length})</span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab('chronology')}
                  className={`flex items-center gap-2 px-4 py-3 font-medium border-b-2 transition-colors whitespace-nowrap ${
                    activeTab === 'chronology'
                      ? 'border-tl-cyan text-tl-cyan bg-tl-bg-secondary/40'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <Clock className="w-3.5 h-3.5" />
                  <span>Chronology ({correlationResult.chronological_timeline.length})</span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveTab('integrity')}
                  className={`flex items-center gap-2 px-4 py-3 font-medium border-b-2 transition-colors whitespace-nowrap ${
                    activeTab === 'integrity'
                      ? 'border-tl-cyan text-tl-cyan bg-tl-bg-secondary/40'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <ShieldCheck className="w-3.5 h-3.5" />
                  <span>Integrity Matrix</span>
                </button>
              </div>

              {/* Tab 1: Executive Synthesis */}
              {activeTab === 'synthesis' && (
                <div className="space-y-4">
                  {/* Assessment Summary Banner */}
                  <div className="p-5 rounded-lg border border-tl-border bg-tl-panel space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5">
                        <span
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-semibold uppercase tracking-wider ${
                            correlationResult.assessment.status === 'COMPLETE'
                              ? 'bg-tl-cyan/20 text-tl-cyan border border-tl-cyan/40'
                              : correlationResult.assessment.status === 'REQUIRES_REVIEW'
                                ? 'bg-tl-alert/20 text-tl-alert border border-tl-alert/40'
                                : 'bg-tl-panel text-tl-muted border border-tl-border'
                          }`}
                        >
                          {correlationResult.assessment.status === 'COMPLETE' && <CheckCircle2 className="w-3.5 h-3.5" />}
                          {correlationResult.assessment.status === 'REQUIRES_REVIEW' && <AlertTriangle className="w-3.5 h-3.5" />}
                          {correlationResult.assessment.status === 'INCONCLUSIVE' && <HelpCircle className="w-3.5 h-3.5" />}
                          <span>{correlationResult.assessment.status}</span>
                        </span>
                        <span className="text-xs text-tl-muted">
                          Evaluated {correlationResult.evidence_count} evidence items ({correlationResult.assessment.modalities_present.join(', ')})
                        </span>
                      </div>
                      <span className="font-mono text-[11px] text-tl-muted">
                        Processed in {correlationResult.processing_duration_ms} ms
                      </span>
                    </div>

                    <p className="text-xs text-tl-text leading-relaxed">
                      {correlationResult.assessment.executive_summary}
                    </p>
                  </div>

                  {/* Supporting vs Conflicting vs Inconclusive */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {/* Supporting Observations */}
                    <div className="p-4 rounded-lg border border-tl-border bg-tl-panel space-y-2.5">
                      <div className="flex items-center gap-2 text-xs font-semibold text-tl-cyan">
                        <CheckCircle2 className="w-4 h-4" />
                        <span>Supporting Corroborations ({correlationResult.assessment.supporting_observations.length})</span>
                      </div>
                      {correlationResult.assessment.supporting_observations.length > 0 ? (
                        <ul className="space-y-1.5 text-xs text-tl-muted list-disc list-inside">
                          {correlationResult.assessment.supporting_observations.map((obs, idx) => (
                            <li key={idx} className="text-tl-text">{obs}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-xs text-tl-muted">No cross-modal corroborating indicators identified.</p>
                      )}
                    </div>

                    {/* Conflicting Observations */}
                    <div className="p-4 rounded-lg border border-tl-border bg-tl-panel space-y-2.5">
                      <div className="flex items-center gap-2 text-xs font-semibold text-tl-alert">
                        <AlertTriangle className="w-4 h-4" />
                        <span>Conflicting / Divergent Indicators ({correlationResult.assessment.conflicting_observations.length})</span>
                      </div>
                      {correlationResult.assessment.conflicting_observations.length > 0 ? (
                        <ul className="space-y-1.5 text-xs text-tl-alert list-disc list-inside">
                          {correlationResult.assessment.conflicting_observations.map((obs, idx) => (
                            <li key={idx}>{obs}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-xs text-tl-cyan">No direct contradictions or temporal divergences observed.</p>
                      )}
                    </div>
                  </div>

                  {/* Disclosures and Limitations */}
                  <div className="p-4 rounded-lg border border-tl-border bg-tl-panel space-y-2">
                    <span className="text-xs font-semibold text-tl-text block">Methodology Disclosures</span>
                    <ul className="space-y-1.5 text-xs text-tl-muted list-disc list-inside">
                      {correlationResult.disclosures.map((disc, idx) => (
                        <li key={idx}>{disc}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}

              {/* Tab 2: Visual ↔ Video Frame Matcher */}
              {activeTab === 'visual_video' && (
                <div className="space-y-4">
                  {correlationResult.image_video_correlations.length === 0 ? (
                    <div className="p-8 rounded-lg border border-tl-border bg-tl-panel text-center text-xs text-tl-muted">
                      No Image ↔ Video pairs were evaluated in this correlation pass.
                    </div>
                  ) : (
                    correlationResult.image_video_correlations.map((corr, idx) => (
                      <div key={idx} className="p-5 rounded-lg border border-tl-border bg-tl-panel space-y-4">
                        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-tl-border pb-3">
                          <div className="space-y-0.5">
                            <span className="text-xs font-semibold text-tl-text">
                              {corr.image_filename} ↔ {corr.video_filename}
                            </span>
                            <div className="flex items-center gap-2 font-mono text-[11px] text-tl-muted">
                              <span>Image ID: {corr.image_evidence_id}</span>
                              <span>•</span>
                              <span>Video ID: {corr.video_evidence_id}</span>
                            </div>
                          </div>

                          <span
                            className={`px-2.5 py-1 rounded text-xs font-semibold uppercase ${
                              corr.match_classification === 'EXACT_HASH_MATCH'
                                ? 'bg-tl-cyan/20 text-tl-cyan border border-tl-cyan/40'
                                : corr.match_classification === 'SIMILARITY_CANDIDATE'
                                  ? 'bg-tl-cyan/10 text-tl-cyan border border-tl-cyan/30'
                                  : corr.match_classification === 'DISSIMILAR'
                                    ? 'bg-tl-panel text-tl-muted border border-tl-border'
                                    : 'bg-tl-alert/15 text-tl-alert border border-tl-alert/30'
                            }`}
                          >
                            {corr.match_classification}
                          </span>
                        </div>

                        {/* Metric Grid */}
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40">
                            <span className="text-tl-muted block text-[11px]">Hamming Distance</span>
                            <strong className="text-tl-text font-mono text-sm mt-0.5 block">
                              {corr.hamming_distance} / 64 bits
                            </strong>
                          </div>

                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40">
                            <span className="text-tl-muted block text-[11px]">dHash Bit Agreement</span>
                            <strong className="text-tl-cyan font-mono text-sm mt-0.5 block">
                              {(corr.visual_similarity_score * 100).toFixed(1)}%
                            </strong>
                            <span className="text-tl-muted text-[10px] font-mono block mt-0.5">
                              {64 - corr.hamming_distance}/64 matching bits
                            </span>
                          </div>

                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40">
                            <span className="text-tl-muted block text-[11px]">Best Match Frame</span>
                            <strong className="text-tl-text font-mono text-sm mt-0.5 block">
                              #{corr.closest_frame_index ?? 'None'} ({corr.closest_frame_timestamp ?? 'N/A'})
                            </strong>
                          </div>

                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40">
                            <span className="text-tl-muted block text-[11px]">Aspect Ratio Match</span>
                            <strong className="text-tl-text text-sm mt-0.5 block">
                              {corr.dimension_comparison.aspect_ratios_match ? 'Consistent' : 'Cropped / Divergent'}
                            </strong>
                          </div>
                        </div>

                        {/* Observations & Limitations */}
                        <div className="space-y-2">
                          <span className="text-xs font-semibold text-tl-text block">Analytical Observations</span>
                          <ul className="space-y-1 text-xs text-tl-muted list-disc list-inside">
                            {corr.observations.map((obs, oIdx) => (
                              <li key={oIdx} className="text-tl-text">{obs}</li>
                            ))}
                          </ul>
                        </div>

                        <NoticeCallout tone="info" title="Perceptual Hash Disclosure">
                          dHash bit agreement measures structural luminance gradient consistency between downsampled frames. It is an analytical indicator of visual correlation, NOT a mathematical probability of authenticity, nor proof of genuine common origin or unedited capture.
                        </NoticeCallout>
                      </div>
                    ))
                  )}
                </div>
              )}

              {/* Tab 3: Video ↔ Audio Timeline */}
              {activeTab === 'video_audio' && (
                <div className="space-y-4">
                  {correlationResult.video_audio_correlations.length === 0 ? (
                    <div className="p-8 rounded-lg border border-tl-border bg-tl-panel text-center text-xs text-tl-muted">
                      No Video ↔ Audio pairs were evaluated in this correlation pass.
                    </div>
                  ) : (
                    correlationResult.video_audio_correlations.map((corr, idx) => (
                      <div key={idx} className="p-5 rounded-lg border border-tl-border bg-tl-panel space-y-4">
                        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-tl-border pb-3">
                          <div className="space-y-0.5">
                            <span className="text-xs font-semibold text-tl-text">
                              {corr.video_filename} ↔ {corr.audio_filename}
                            </span>
                            <div className="flex items-center gap-2 font-mono text-[11px] text-tl-muted">
                              <span>Track Type: {corr.is_embedded_track ? 'Embedded Container Track' : 'Separate Recording'}</span>
                              <span>•</span>
                              <span>Tolerance: ±{corr.tolerance_ms} ms</span>
                            </div>
                          </div>

                          <span
                            className={`px-2.5 py-1 rounded text-xs font-semibold uppercase ${
                              corr.correlation_status === 'SYNCHRONIZED_CUTS_OBSERVED'
                                ? 'bg-tl-cyan/20 text-tl-cyan border border-tl-cyan/40'
                                : corr.correlation_status === 'ASYNCHRONOUS_AUDIO_TRACK'
                                  ? 'bg-tl-panel text-tl-muted border border-tl-border'
                                  : 'bg-tl-alert/15 text-tl-alert border border-tl-alert/30'
                            }`}
                          >
                            {corr.correlation_status}
                          </span>
                        </div>

                        {/* Metric Grid */}
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40">
                            <span className="text-tl-muted block text-[11px]">Video Scene Cuts</span>
                            <strong className="text-tl-text font-mono text-sm mt-0.5 block">
                              {corr.total_video_scene_cuts}
                            </strong>
                          </div>

                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40">
                            <span className="text-tl-muted block text-[11px]">Audio Spikes</span>
                            <strong className="text-tl-text font-mono text-sm mt-0.5 block">
                              {corr.total_audio_spikes}
                            </strong>
                          </div>

                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40">
                            <span className="text-tl-muted block text-[11px]">Matched Transitions</span>
                            <strong className="text-tl-cyan font-mono text-sm mt-0.5 block">
                              {corr.matched_events_count}
                            </strong>
                          </div>

                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40">
                            <span className="text-tl-muted block text-[11px]">Sync Ratio</span>
                            <strong className="text-tl-text font-mono text-sm mt-0.5 block">
                              {(corr.synchronization_ratio * 100).toFixed(1)}%
                            </strong>
                          </div>
                        </div>

                        {/* Matched Pairs Table */}
                        {corr.matched_pairs.length > 0 && (
                          <div className="space-y-2">
                            <span className="text-xs font-semibold text-tl-text block">Co-occurring Transitions</span>
                            <div className="rounded border border-tl-border overflow-hidden">
                              <table className="w-full text-left font-mono text-[11px]">
                                <thead className="bg-tl-bg-secondary border-b border-tl-border text-tl-muted">
                                  <tr>
                                    <th className="px-3 py-2">Video Cut Timestamp</th>
                                    <th className="px-3 py-2">Audio Spike Timestamp</th>
                                    <th className="px-3 py-2">Delta Offset</th>
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-tl-border bg-[#07080A]">
                                  {corr.matched_pairs.map((pair, pIdx) => (
                                    <tr key={pIdx}>
                                      <td className="px-3 py-2 text-tl-text">{pair.video_timestamp_formatted}</td>
                                      <td className="px-3 py-2 text-tl-text">{pair.audio_timestamp_formatted}</td>
                                      <td className="px-3 py-2 text-tl-cyan">±{pair.time_delta_ms} ms</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </div>
                        )}

                        {/* Stream Duration Comparison */}
                        {corr.duration_comparison &&
                          typeof corr.duration_comparison.video_duration_seconds === 'number' &&
                          typeof corr.duration_comparison.audio_duration_seconds === 'number' && (
                          <div className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40 flex flex-wrap items-center justify-between gap-2 text-xs">
                            <div>
                              <span className="text-tl-muted block text-[11px]">Container Stream Duration Difference</span>
                              <span className="text-tl-text font-mono text-xs">
                                Video: {corr.duration_comparison.video_duration_seconds.toFixed(2)}s | Audio: {corr.duration_comparison.audio_duration_seconds.toFixed(2)}s (Delta: {(corr.duration_comparison.delta_seconds ?? Math.abs(corr.duration_comparison.video_duration_seconds - corr.duration_comparison.audio_duration_seconds)).toFixed(2)}s)
                              </span>
                            </div>
                            <span className="text-[10px] text-tl-muted font-sans italic">
                              Evaluated independently from event synchronization
                            </span>
                          </div>
                        )}

                        {/* Observations */}
                        <div className="space-y-1 text-xs text-tl-muted">
                          {corr.observations.map((obs, oIdx) => (
                            <p key={oIdx} className="text-tl-text">{obs}</p>
                          ))}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              )}

              {/* Tab 4: Chronology */}
              {activeTab === 'chronology' && (
                <div className="p-5 rounded-lg border border-tl-border bg-tl-panel space-y-4">
                  <div className="border-b border-tl-border pb-3">
                    <h3 className="text-xs font-semibold text-tl-text">Incident Chronology</h3>
                    <p className="text-xs text-tl-muted mt-0.5">
                      Chronological ordering of validated evidence timestamps. Local and unknown timezones are preserved without fabricated offsets.
                    </p>
                  </div>

                  <div className="space-y-3">
                    {correlationResult.chronological_timeline.map((event, idx) => (
                      <div
                        key={idx}
                        className="p-3 rounded border border-tl-border bg-tl-bg-secondary/40 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
                      >
                        <div className="flex items-center gap-2.5">
                          {renderModalityIcon(event.media_type)}
                          <div>
                            <span className="font-semibold text-tl-text block">{event.filename}</span>
                            <span className="text-[11px] text-tl-muted block">{event.description}</span>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 text-right">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-mono font-medium ${
                              event.timezone_status === 'UTC_VERIFIED'
                                ? 'bg-tl-cyan/20 text-tl-cyan border border-tl-cyan/30'
                                : event.timezone_status === 'TIMEZONE_PRESERVED'
                                  ? 'bg-tl-cyan/10 text-tl-cyan border border-tl-border'
                                  : event.timezone_status === 'UNKNOWN_TIMEZONE'
                                    ? 'bg-tl-panel text-tl-muted border border-tl-border'
                                    : 'bg-tl-alert/15 text-tl-alert border border-tl-alert/30'
                            }`}
                          >
                            {event.timezone_status}
                          </span>

                          <span className="font-mono text-xs text-tl-text font-medium">
                            {event.timestamp_utc || 'No Timestamp Available'}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Tab 5: Integrity Matrix */}
              {activeTab === 'integrity' && (
                <div className="p-5 rounded-lg border border-tl-border bg-tl-panel space-y-4">
                  <div className="border-b border-tl-border pb-3">
                    <h3 className="text-xs font-semibold text-tl-text">Evidence Integrity & Custody Matrix</h3>
                    <p className="text-xs text-tl-muted mt-0.5">
                      Cryptographic digests, hash origin tracking, and local session custody records for evaluated items.
                    </p>
                  </div>

                  <div className="rounded border border-tl-border overflow-hidden">
                    <table className="w-full text-left font-mono text-[11px]">
                      <thead className="bg-tl-bg-secondary border-b border-tl-border text-tl-muted">
                        <tr>
                          <th className="px-3 py-2.5">Evidence ID</th>
                          <th className="px-3 py-2.5">Filename</th>
                          <th className="px-3 py-2.5">Modality</th>
                          <th className="px-3 py-2.5">SHA-256 Digest</th>
                          <th className="px-3 py-2.5">Hash Origin</th>
                          <th className="px-3 py-2.5">Custody Scope</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-tl-border bg-[#07080A]">
                        {selectedEvidenceItems.map((item) => {
                          const vInteg = item.videoAnalysis?.integrity;
                          const aInteg = item.audioAnalysis?.integrity;
                          const tProv = item.textAnalysis?.provenance;
                          const itemHash = item.sha256 ? item.sha256.toLowerCase() : null;

                          const isVideoVerified = Boolean(
                            vInteg?.integrity_status === 'VERIFIED' &&
                            vInteg.matches_client_hash === true &&
                            vInteg.client_sha256 &&
                            vInteg.sha256 &&
                            itemHash &&
                            vInteg.sha256.toLowerCase() === vInteg.client_sha256.toLowerCase() &&
                            itemHash === vInteg.sha256.toLowerCase()
                          );

                          const isAudioVerified = Boolean(
                            aInteg?.integrity_status === 'VERIFIED' &&
                            aInteg.matches_client_hash === true &&
                            aInteg.client_sha256 &&
                            aInteg.sha256 &&
                            itemHash &&
                            aInteg.sha256.toLowerCase() === aInteg.client_sha256.toLowerCase() &&
                            itemHash === aInteg.sha256.toLowerCase()
                          );

                          const isTextVerified = Boolean(
                            tProv?.hash_integrity_status === 'VERIFIED' &&
                            tProv.matches_client_hash === true &&
                            tProv.client_sha256 &&
                            tProv.original_bytes_sha256 &&
                            itemHash &&
                            tProv.original_bytes_sha256.toLowerCase() === tProv.client_sha256.toLowerCase() &&
                            itemHash === tProv.original_bytes_sha256.toLowerCase()
                          );

                          const isServerVerified = isVideoVerified || isAudioVerified || isTextVerified;
                          const isServerComputed =
                            item.hashOrigin === 'server_sha256' ||
                            Boolean(vInteg?.sha256) ||
                            Boolean(aInteg?.sha256) ||
                            Boolean(tProv?.original_bytes_sha256) ||
                            Boolean(item.imageAnalysis);

                          const hashOriginLabel = isServerVerified
                            ? 'Backend-Verified'
                            : isServerComputed
                              ? 'Backend-Computed'
                              : item.hashOrigin === 'local_sha256'
                                ? 'Client-Supplied'
                                : 'Unavailable';

                          const custodyCount = item.custodyLog?.length ?? 0;

                          return (
                            <tr key={item.id}>
                              <td className="px-3 py-2.5 text-tl-cyan font-bold">{item.id}</td>
                              <td className="px-3 py-2.5 text-tl-text font-sans">{item.fileName}</td>
                              <td className="px-3 py-2.5 text-tl-muted capitalize font-sans">{item.mediaType}</td>
                              <td className="px-3 py-2.5 text-tl-text truncate max-w-xs" title={item.sha256 || 'None'}>
                                {item.sha256 || 'N/A'}
                              </td>
                              <td className="px-3 py-2.5">
                                <span
                                  className={`px-2 py-0.5 rounded text-[10px] font-sans ${
                                    isServerVerified
                                      ? 'bg-tl-cyan/20 text-tl-cyan border border-tl-cyan/40'
                                      : isServerComputed
                                        ? 'bg-tl-cyan/10 text-tl-cyan border border-tl-cyan/25'
                                        : 'bg-tl-panel text-tl-muted border border-tl-border'
                                  }`}
                                >
                                  {hashOriginLabel}
                                </span>
                              </td>
                              <td className="px-3 py-2.5 text-tl-muted font-sans text-[11px]">
                                Locally recorded session log ({custodyCount} event{custodyCount === 1 ? '' : 's'})
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>

                  <NoticeCallout tone="caution" title="Audit & Hash Integrity Disclosure">
                    Cross-modal correlation operates on submitted analysis payloads. Hashes computed in local client sessions or passed via payloads are client-supplied unless generated directly by backend analysis ingest. Custody entries are locally recorded session events and do not constitute server-attested audit logs or formal ISO/IEC 27037 legal chain of custody.
                  </NoticeCallout>
                </div>
              )}
            </div>
          ) : (
            /* Empty State when no correlation has been executed */
            <div className="rounded-lg border border-tl-border bg-tl-panel p-10 flex flex-col items-center justify-center text-center space-y-4">
              <Network className="w-10 h-10 text-tl-muted/60" />
              <div className="max-w-md space-y-1.5">
                <h3 className="font-display text-base font-semibold text-tl-text">
                  Ready for Cross-Modal Analysis
                </h3>
                <p className="text-xs text-tl-muted leading-relaxed">
                  Select 2 or more analyzed evidence items from the left panel and click &ldquo;Run Cross-Modal Correlation&rdquo; to synthesize perceptual frame matches, timeline alignment, and incident chronology.
                </p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default CrossModalPage;
