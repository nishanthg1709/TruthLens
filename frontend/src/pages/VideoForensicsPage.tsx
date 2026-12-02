import React, { useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronRight,
  Clock,
  FileText,
  Film,
  Hash,
  Info,
  Layers,
  Pause,
  Play,
  RefreshCw,
  ScanSearch,
  ShieldCheck,
  Sliders,
  Upload,
} from 'lucide-react';
import { NoticeCallout, StatusLabel } from '../components/ui/ForensicPrimitives';
import { useAuth } from '../context/AuthContext';
import { useForensic } from '../context/ForensicContext';
import { submitVideoForForensicAnalysis } from '../services/videoAnalysisService';
import {
  VideoForensicResult,
  VideoFrameAnalysis,
} from '../types/forensics';
import { calculateSha256, formatFileSize } from '../utils/cryptoAndValidation';

interface CustomFrame {
  id: string;
  timestamp: number;
  timestampFormatted: string;
  thumbnailUrl: string;
  blob: Blob;
}

export const VideoForensicsPage: React.FC = () => {
  const {
    settings,
    pushToast,
    backendHealth,
    evidence,
    selectedEvidenceId,
    attachVideoResult,
    addEvidenceItem,
    activeInvestigationId,
  } = useForensic();
  const { getIdToken } = useAuth();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const [videoFile, setVideoFile] = useState<File | null>(null);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const [clientSha256, setClientSha256] = useState<string | null>(null);

  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [videoDuration, setVideoDuration] = useState(0);
  const [sampleCount, setSampleCount] = useState(8);

  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<VideoForensicResult | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [selectedFrameIndex, setSelectedFrameIndex] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<'frames' | 'temporal' | 'integrity' | 'limitations'>('frames');

  // Custom user-grabbed frames from scrubbing
  const [customFrames, setCustomFrames] = useState<CustomFrame[]>([]);
  const [isExtractingCustom, setIsExtractingCustom] = useState(false);

  const isOperational = backendHealth.status === 'connected';

  const formatTimestamp = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = (seconds % 60).toFixed(2);
    return `${mins.toString().padStart(2, '0')}:${Number(secs) < 10 ? '0' : ''}${secs}`;
  };

  const handleVideoSelect = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (!file.type.startsWith('video/') && !file.name.match(/\.(mp4|webm|mov|mkv|avi)$/i)) {
      pushToast({
        title: 'Unsupported Video Format',
        description: 'Please select an MP4, WebM, MOV, MKV, or AVI container.',
        tone: 'alert',
      });
      return;
    }

    if (videoUrl) URL.revokeObjectURL(videoUrl);
    customFrames.forEach((f) => URL.revokeObjectURL(f.thumbnailUrl));
    setCustomFrames([]);
    setAnalysisResult(null);
    setAnalysisError(null);
    setSelectedFrameIndex(null);

    const url = URL.createObjectURL(file);
    setVideoFile(file);
    setVideoUrl(url);

    // Compute pre-upload client SHA-256 for bilateral integrity verification
    calculateSha256(file).then((digest) => {
      setClientSha256(digest ?? null);
    });

    pushToast({
      title: 'Video Loaded',
      description: `${file.name} (${formatFileSize(file.size)}) staged for forensic analysis.`,
      tone: 'info',
    });
  };

  const handleLoadedMetadata = () => {
    const v = videoRef.current;
    if (!v) return;
    setVideoDuration(v.duration);
  };

  const togglePlay = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) {
      v.play();
      setIsPlaying(true);
    } else {
      v.pause();
      setIsPlaying(false);
    }
  };

  const handleRunAnalysis = async () => {
    if (!videoFile) return;

    setIsAnalyzing(true);
    setAnalysisError(null);

    try {
      const result = await submitVideoForForensicAnalysis(
        videoFile,
        settings.apiBaseUrl,
        getIdToken,
        {
          clientSha256: clientSha256 ?? undefined,
          sampleCount,
        }
      );

      setAnalysisResult(result);
      if (result.sampled_frames.length > 0) {
        setSelectedFrameIndex(0);
      }

      // Associate with shared investigation evidence
      let targetEv = evidence.find((e) => e.id === selectedEvidenceId && e.mediaType === 'video');
      if (!targetEv && videoFile) {
        targetEv = evidence.find(
          (e) => e.mediaType === 'video' && (e.fileName === videoFile.name || e.sha256 === result.integrity.sha256)
        );
      }
      if (targetEv) {
        attachVideoResult(targetEv.id, result);
      } else if (videoFile) {
        const evId = `EV-VID-${Date.now().toString(36)}`;
        addEvidenceItem(
          {
            id: evId,
            investigationId: activeInvestigationId,
            fileName: videoFile.name,
            mediaType: 'video',
            mimeType: videoFile.type || 'video/mp4',
            fileSizeBytes: videoFile.size,
            uploadedAt: new Date().toISOString(),
            sha256: result.integrity.sha256,
            hashOrigin: 'server_sha256',
            durationSeconds: result.video_properties.duration_seconds,
            analysisStatus: result.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed',
            videoAnalysis: result,
            notes: [],
            custodyLog: [
              {
                id: `COC-${Date.now().toString(36)}`,
                timestamp: new Date().toISOString(),
                action: 'Uploaded and analyzed via Video Forensics',
                actor: 'investigator',
                origin: 'forensic_backend',
                details: `Resolution ${result.video_properties.resolution}, duration ${result.video_properties.duration_formatted}.`,
              },
            ],
          },
          videoFile
        );
        attachVideoResult(evId, result);
      }
      pushToast({
        title: 'Video Analysis Complete',
        description: `Analyzed ${result.video_properties.resolution} stream with ${result.sampled_frames.length} sampled frames.`,
        tone: 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Video forensic analysis failed.';
      setAnalysisError(msg);
      pushToast({
        title: 'Analysis Failed',
        description: msg,
        tone: 'alert',
      });
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleCaptureCurrentFrame = async () => {
    if (!videoRef.current || !videoUrl) return;
    const time = videoRef.current.currentTime;
    setIsExtractingCustom(true);

    try {
      const v = document.createElement('video');
      v.src = videoUrl;
      v.crossOrigin = 'anonymous';
      v.currentTime = time;

      await new Promise<void>((resolve) => {
        v.onseeked = () => resolve();
        v.onerror = () => resolve();
      });

      const canvas = document.createElement('canvas');
      canvas.width = v.videoWidth || 640;
      canvas.height = v.videoHeight || 360;
      const ctx = canvas.getContext('2d');
      if (ctx) {
        ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(
          (blob) => {
            if (blob) {
              const frameId = `custom_${Date.now()}`;
              const frameUrl = URL.createObjectURL(blob);
              setCustomFrames((prev) => [
                {
                  id: frameId,
                  timestamp: time,
                  timestampFormatted: formatTimestamp(time),
                  thumbnailUrl: frameUrl,
                  blob,
                },
                ...prev,
              ]);
              pushToast({
                title: 'Frame Captured',
                description: `Captured manual reference frame at ${formatTimestamp(time)}.`,
                tone: 'info',
              });
            }
          },
          'image/jpeg',
          0.9
        );
      }
    } finally {
      setIsExtractingCustom(false);
    }
  };

  const selectedFrame: VideoFrameAnalysis | null =
    analysisResult && selectedFrameIndex !== null
      ? analysisResult.sampled_frames[selectedFrameIndex] || null
      : null;

  return (
    <div className="space-y-6">
      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        accept="video/mp4,video/webm,video/quicktime,video/x-matroska,video/x-msvideo"
        onChange={handleVideoSelect}
        className="hidden"
      />

      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 border-b border-tl-border pb-5">
        <div className="space-y-1.5 max-w-2xl">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-2xl font-bold tracking-tight text-tl-text">
              Video Forensics
            </h1>
            <span className="inline-flex items-center px-2 py-0.5 rounded border border-tl-border bg-tl-panel">
              <StatusLabel status={isOperational ? 'Operational' : 'Engine Unavailable'} />
            </span>
          </div>
          <p className="text-sm text-tl-muted leading-relaxed">
            FastAPI-integrated video container verification, cryptographic bitstream integrity,
            deterministic frame sampling, and explainable temporal continuity analysis.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-tl-border bg-tl-panel text-tl-text text-xs font-medium hover:border-tl-cyan hover:text-tl-cyan transition-colors"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>{videoFile ? 'Change Video' : 'Upload Video'}</span>
          </button>
          {videoFile && (
            <button
              type="button"
              disabled={isAnalyzing}
              onClick={handleRunAnalysis}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-tl-text text-tl-bg text-xs font-semibold hover:opacity-90 disabled:opacity-50 transition-colors"
            >
              {isAnalyzing ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  <span>Analyzing Video...</span>
                </>
              ) : (
                <>
                  <ScanSearch className="w-3.5 h-3.5" />
                  <span>Submit to Forensic Engine</span>
                </>
              )}
            </button>
          )}
        </div>
      </div>

      {/* Methodology Disclaimer */}
      <NoticeCallout title="Video Forensic Scope & Methodology" tone="info">
        Video forensics examines container box structures, codec tags, cryptographic SHA-256 custody,
        and deterministic frame-to-frame pixel differences (MAD and MSE). TruthLens reports explainable
        computational signals and does not invent speculative deepfake probability scores or automated authenticity verdicts.
      </NoticeCallout>

      {/* Backend Error Callout */}
      {analysisError && (
        <NoticeCallout title="Video Analysis Engine Error" tone="alert">
          {analysisError}
        </NoticeCallout>
      )}

      {/* Video Preview & Workspace */}
      {videoUrl ? (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          {/* Left Column (Video Player + Media Properties + Custody) */}
          <div className="xl:col-span-7 space-y-5">
            {/* Player Card */}
            <section className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden">
              <div className="px-4 py-2.5 border-b border-tl-border bg-tl-bg-secondary/60 flex items-center justify-between text-xs">
                <div className="flex items-center gap-2 font-medium text-tl-text truncate">
                  <Film className="w-4 h-4 text-tl-cyan shrink-0" />
                  <span className="truncate">{videoFile?.name}</span>
                </div>
                <span className="font-mono text-[11px] text-tl-muted shrink-0">
                  {videoFile ? formatFileSize(videoFile.size) : ''}
                </span>
              </div>

              <div className="relative bg-black flex items-center justify-center max-h-[440px]">
                <video
                  ref={videoRef}
                  src={videoUrl}
                  controls={false}
                  onLoadedMetadata={handleLoadedMetadata}
                  onTimeUpdate={() => {
                    if (videoRef.current) setCurrentTime(videoRef.current.currentTime);
                  }}
                  className="w-full h-auto max-h-[440px] object-contain"
                />
              </div>

              {/* Player Transport Controls */}
              <div className="p-3 border-t border-tl-border bg-tl-bg-secondary/60 flex flex-wrap items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    onClick={togglePlay}
                    className="p-1.5 rounded border border-tl-border bg-tl-panel text-tl-text hover:text-tl-cyan"
                    aria-label={isPlaying ? 'Pause' : 'Play'}
                  >
                    {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                  </button>
                  <span className="font-mono text-xs text-tl-text">
                    {formatTimestamp(currentTime)} / {formatTimestamp(videoDuration)}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={isExtractingCustom}
                    onClick={handleCaptureCurrentFrame}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-tl-border bg-tl-panel text-xs text-tl-text hover:border-tl-cyan hover:text-tl-cyan transition-colors disabled:opacity-50"
                  >
                    <Clock className="w-3.5 h-3.5 text-tl-cyan" />
                    <span>Capture Timestamp Frame</span>
                  </button>
                </div>
              </div>
            </section>

            {/* Video Properties & Container Metadata */}
            <section className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-3">
              <h3 className="text-xs font-semibold text-tl-text uppercase tracking-wider flex items-center gap-2">
                <Info className="w-4 h-4 text-tl-cyan" />
                <span>Video Container &amp; Stream Characteristics</span>
              </h3>

              {analysisResult ? (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs font-mono">
                  <div className="rounded border border-tl-border bg-tl-bg-secondary/50 p-2.5">
                    <span className="text-[10px] text-tl-muted block font-sans">Resolution</span>
                    <strong className="text-tl-text">{analysisResult.video_properties.resolution}</strong>
                    <span className="text-[10px] text-tl-muted block mt-0.5">({analysisResult.video_properties.aspect_ratio})</span>
                  </div>
                  <div className="rounded border border-tl-border bg-tl-bg-secondary/50 p-2.5">
                    <span className="text-[10px] text-tl-muted block font-sans">Video Codec</span>
                    <strong className="text-tl-text uppercase">{analysisResult.video_properties.video_codec}</strong>
                    <span className="text-[10px] text-tl-muted block mt-0.5 truncate">{analysisResult.video_properties.video_codec_long_name || 'Standard'}</span>
                  </div>
                  <div className="rounded border border-tl-border bg-tl-bg-secondary/50 p-2.5">
                    <span className="text-[10px] text-tl-muted block font-sans">Frame Rate</span>
                    <strong className="text-tl-text">{analysisResult.video_properties.fps.toFixed(1)} fps</strong>
                    <span className="text-[10px] text-tl-muted block mt-0.5">{analysisResult.video_properties.frame_count} frames</span>
                  </div>
                  <div className="rounded border border-tl-border bg-tl-bg-secondary/50 p-2.5">
                    <span className="text-[10px] text-tl-muted block font-sans">Duration</span>
                    <strong className="text-tl-text">{analysisResult.video_properties.duration_formatted}</strong>
                    <span className="text-[10px] text-tl-muted block mt-0.5">{analysisResult.video_properties.duration_seconds.toFixed(2)}s</span>
                  </div>
                  <div className="rounded border border-tl-border bg-tl-bg-secondary/50 p-2.5">
                    <span className="text-[10px] text-tl-muted block font-sans">Container Format</span>
                    <strong className="text-tl-text truncate block">{analysisResult.video_properties.container_format}</strong>
                    <span className="text-[10px] text-tl-muted block mt-0.5">{analysisResult.video_properties.size_readable}</span>
                  </div>
                  <div className="rounded border border-tl-border bg-tl-bg-secondary/50 p-2.5">
                    <span className="text-[10px] text-tl-muted block font-sans">Audio Stream</span>
                    <strong className="text-tl-text">
                      {analysisResult.video_properties.has_audio
                        ? `${analysisResult.video_properties.audio_codec?.toUpperCase()} (${analysisResult.video_properties.audio_channels}ch)`
                        : 'No Audio'}
                    </strong>
                    <span className="text-[10px] text-tl-muted block mt-0.5">
                      {analysisResult.video_properties.audio_sample_rate
                        ? `${analysisResult.video_properties.audio_sample_rate} Hz`
                        : 'Muted'}
                    </span>
                  </div>
                </div>
              ) : (
                <div className="text-xs text-tl-muted py-3">
                  Submit video to forensic engine to inspect deep container headers and stream parameters.
                </div>
              )}
            </section>

            {/* Cryptographic File Custody Card */}
            <section className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold text-tl-text uppercase tracking-wider flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-tl-cyan" />
                  <span>Cryptographic Ingest Custody (SHA-256)</span>
                </h3>
                {analysisResult && (
                  <span
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono font-medium ${
                      analysisResult.integrity.integrity_status === 'VERIFIED'
                        ? 'bg-tl-success/10 text-tl-success border border-tl-success/30'
                        : analysisResult.integrity.integrity_status === 'MISMATCH'
                          ? 'bg-tl-alert/10 text-tl-alert border border-tl-alert/30'
                          : 'bg-tl-muted/10 text-tl-muted border border-tl-border'
                    }`}
                  >
                    {analysisResult.integrity.integrity_status === 'VERIFIED' && <CheckCircle2 className="w-3 h-3" />}
                    {analysisResult.integrity.integrity_status === 'MISMATCH' && <AlertTriangle className="w-3 h-3" />}
                    <span>{analysisResult.integrity.integrity_status}</span>
                  </span>
                )}
              </div>

              <div className="space-y-2 text-xs">
                <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5 font-mono text-[11px] break-all">
                  <span className="text-[10px] text-tl-muted font-sans block mb-1">Original Video Digest (SHA-256):</span>
                  <span className="text-tl-text select-all">
                    {analysisResult?.integrity.sha256 || clientSha256 || 'Calculating...'}
                  </span>
                </div>
                <p className="text-[11px] text-tl-muted leading-relaxed">
                  {analysisResult?.integrity.statement ||
                    'Calculated on ingest via Web Crypto API to guarantee custody integrity.'}
                </p>
              </div>
            </section>

            {/* Custom User-Captured Still Frames (if any) */}
            {customFrames.length > 0 && (
              <section className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-3">
                <h3 className="text-xs font-semibold text-tl-text uppercase tracking-wider flex items-center gap-2">
                  <Clock className="w-4 h-4 text-tl-muted" />
                  <span>Manual Reference Captures ({customFrames.length})</span>
                </h3>
                <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                  {customFrames.map((f) => (
                    <div key={f.id} className="rounded border border-tl-border bg-tl-bg-secondary p-1.5 space-y-1">
                      <img
                        src={f.thumbnailUrl}
                        alt={`Manual frame at ${f.timestampFormatted}`}
                        className="w-full aspect-video object-cover rounded"
                      />
                      <span className="font-mono text-[10px] text-tl-muted block text-center">
                        {f.timestampFormatted}
                      </span>
                    </div>
                  ))}
                </div>
              </section>
            )}
          </div>

          {/* Right Column (Analysis Findings & Timeline) */}
          <div className="xl:col-span-5 space-y-5">
            {isAnalyzing && (
              <section className="rounded-lg border border-tl-border bg-tl-panel p-12 text-center space-y-3">
                <RefreshCw className="w-6 h-6 animate-spin text-tl-cyan mx-auto" />
                <h3 className="text-sm font-semibold text-tl-text">Executing Video Forensics</h3>
                <p className="text-xs text-tl-muted max-w-sm mx-auto leading-relaxed">
                  FastAPI backend is probing container structure, extracting deterministic frames,
                  and computing temporal continuity metrics...
                </p>
              </section>
            )}

            {!isAnalyzing && analysisResult && (
              <section className="rounded-lg border border-tl-border bg-tl-panel p-5 space-y-5">
                {/* Forensic Assessment Card */}
                <div className="border-b border-tl-border pb-4 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-tl-text uppercase tracking-wider">
                      Forensic Assessment
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono font-semibold ${
                        analysisResult.assessment.status === 'COMPLETE'
                          ? 'bg-tl-success/15 text-tl-success border border-tl-success/30'
                          : 'bg-tl-caution/15 text-tl-caution border border-tl-caution/30'
                      }`}
                    >
                      {analysisResult.assessment.status === 'COMPLETE' ? '●' : '▲'} {analysisResult.assessment.status}
                    </span>
                  </div>
                  <p className="text-xs text-tl-text/90 leading-relaxed">
                    {analysisResult.assessment.summary}
                  </p>
                </div>

                {/* Tabs */}
                <div className="flex items-center gap-1 border-b border-tl-border pb-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setActiveTab('frames')}
                    className={`px-3 py-1.5 rounded transition-colors font-medium ${
                      activeTab === 'frames'
                        ? 'bg-tl-bg-secondary text-tl-cyan border border-tl-cyan/40'
                        : 'text-tl-muted hover:text-tl-text'
                    }`}
                  >
                    Sampled Frames ({analysisResult.sampled_frames.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab('temporal')}
                    className={`px-3 py-1.5 rounded transition-colors font-medium ${
                      activeTab === 'temporal'
                        ? 'bg-tl-bg-secondary text-tl-cyan border border-tl-cyan/40'
                        : 'text-tl-muted hover:text-tl-text'
                    }`}
                  >
                    Temporal Continuity
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab('limitations')}
                    className={`px-3 py-1.5 rounded transition-colors font-medium ${
                      activeTab === 'limitations'
                        ? 'bg-tl-bg-secondary text-tl-cyan border border-tl-cyan/40'
                        : 'text-tl-muted hover:text-tl-text'
                    }`}
                  >
                    Disclosures
                  </button>
                </div>

                {/* TAB 1: Sampled Frames Gallery & Inspector */}
                {activeTab === 'frames' && (
                  <div className="space-y-4">
                    {/* Frame Gallery Grid */}
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                      {analysisResult.sampled_frames.map((frame, idx) => {
                        const isSelected = idx === selectedFrameIndex;
                        return (
                          <div
                            key={frame.frame_index}
                            onClick={() => setSelectedFrameIndex(idx)}
                            className={`cursor-pointer rounded border p-1.5 space-y-1 transition-all ${
                              isSelected
                                ? 'border-tl-cyan bg-tl-cyan/15 ring-1 ring-tl-cyan'
                                : 'border-tl-border bg-tl-bg-secondary/40 hover:border-tl-border-hover'
                            }`}
                          >
                            <div className="aspect-video relative rounded overflow-hidden bg-black">
                              <img
                                src={frame.thumbnail_data_url}
                                alt={`Frame at ${frame.timestamp_formatted}`}
                                className="w-full h-full object-cover"
                              />
                              <span className="absolute bottom-1 right-1 px-1 py-0.5 rounded bg-black/80 font-mono text-[9px] text-white">
                                {frame.timestamp_formatted}
                              </span>
                            </div>
                            <div className="flex items-center justify-between text-[10px] font-mono text-tl-muted px-0.5">
                              <span>#{frame.frame_index + 1}</span>
                              {typeof frame.is_duplicate_of_index === 'number' ? (
                                <span className="text-tl-caution" title="Near-duplicate frame">
                                  Dup #{frame.is_duplicate_of_index + 1}
                                </span>
                              ) : (
                                <span>Lum {Math.round(frame.mean_luminance)}</span>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {/* Selected Frame Detail Inspector */}
                    {selectedFrame && (
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/50 p-4 space-y-3.5">
                        <div className="flex items-center justify-between border-b border-tl-border pb-2.5">
                          <h4 className="font-display text-xs font-semibold text-tl-text">
                            Frame #{selectedFrame.frame_index + 1} at {selectedFrame.timestamp_formatted}
                          </h4>
                          <span className="font-mono text-[10px] text-tl-muted">
                            t = {selectedFrame.timestamp_seconds.toFixed(3)}s
                          </span>
                        </div>

                        <div className="rounded border border-tl-border overflow-hidden bg-black max-h-[220px] flex items-center justify-center">
                          <img
                            src={selectedFrame.thumbnail_data_url}
                            alt={`Frame #{selectedFrame.frame_index}`}
                            className="w-full h-auto max-h-[220px] object-contain"
                          />
                        </div>

                        {/* Metric Grid */}
                        <div className="grid grid-cols-2 gap-2 text-xs font-mono">
                          <div className="rounded border border-tl-border bg-tl-panel p-2">
                            <span className="text-[10px] text-tl-muted block font-sans">Mean Luminance</span>
                            <strong className="text-tl-text">{selectedFrame.mean_luminance} / 255</strong>
                          </div>
                          <div className="rounded border border-tl-border bg-tl-panel p-2">
                            <span className="text-[10px] text-tl-muted block font-sans">RMS Contrast (Std)</span>
                            <strong className="text-tl-text">{selectedFrame.contrast_std}</strong>
                          </div>
                          <div className="rounded border border-tl-border bg-tl-panel p-2">
                            <span className="text-[10px] text-tl-muted block font-sans">Dynamic Range</span>
                            <strong className="text-tl-text">
                              [{selectedFrame.dynamic_range[0]}, {selectedFrame.dynamic_range[1]}]
                            </strong>
                          </div>
                          <div className="rounded border border-tl-border bg-tl-panel p-2">
                            <span className="text-[10px] text-tl-muted block font-sans">Perceptual Hash</span>
                            <strong className="text-tl-text text-[11px] select-all truncate block">
                              {selectedFrame.perceptual_hash}
                            </strong>
                          </div>
                        </div>

                        {/* Color Channel Balance */}
                        <div className="space-y-1 text-xs font-mono">
                          <span className="text-[10px] text-tl-muted font-sans block">RGB Color Balance:</span>
                          <div className="flex items-center gap-3">
                            <span className="text-red-400">R: {selectedFrame.color_balance.r}</span>
                            <span className="text-green-400">G: {selectedFrame.color_balance.g}</span>
                            <span className="text-blue-400">B: {selectedFrame.color_balance.b}</span>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* TAB 2: Temporal Continuity & Scene Cuts */}
                {activeTab === 'temporal' && (
                  <div className="space-y-4 text-xs">
                    {/* Aggregated Overview */}
                    <div className="grid grid-cols-2 gap-2 font-mono">
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5">
                        <span className="text-[10px] text-tl-muted block font-sans">Avg Frame Delta (MAD)</span>
                        <strong className="text-tl-text text-sm">
                          {analysisResult.temporal_analysis.average_frame_delta.toFixed(1)}%
                        </strong>
                      </div>
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5">
                        <span className="text-[10px] text-tl-muted block font-sans">Scene Cuts Detected</span>
                        <strong className="text-tl-text text-sm">
                          {analysisResult.temporal_analysis.scene_cuts_detected}
                        </strong>
                      </div>
                    </div>

                    <p className="text-[11px] text-tl-muted leading-relaxed">
                      {analysisResult.temporal_analysis.summary}
                    </p>

                    {/* Transition List */}
                    <div className="space-y-2">
                      <span className="text-[11px] font-semibold text-tl-text uppercase tracking-wider block">
                        Frame-to-Frame Transitions ({analysisResult.temporal_analysis.transitions.length})
                      </span>
                      <div className="space-y-2 max-h-[320px] overflow-y-auto pr-1">
                        {analysisResult.temporal_analysis.transitions.map((tr, i) => (
                          <div
                            key={i}
                            className="rounded border border-tl-border bg-tl-bg-secondary/40 p-2.5 space-y-1.5"
                          >
                            <div className="flex items-center justify-between text-xs font-mono">
                              <span className="font-semibold text-tl-text">
                                {tr.from_timestamp} → {tr.to_timestamp}
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                                  tr.transition_type === 'SCENE_CUT'
                                    ? 'bg-tl-alert/15 text-tl-alert border border-tl-alert/30'
                                    : tr.transition_type === 'FROZEN'
                                      ? 'bg-tl-caution/15 text-tl-caution border border-tl-caution/30'
                                      : tr.transition_type === 'ELEVATED_CHANGE'
                                        ? 'bg-tl-cyan/15 text-tl-cyan border border-tl-cyan/30'
                                        : 'bg-tl-panel text-tl-muted border border-tl-border'
                                }`}
                              >
                                {tr.transition_type.replace('_', ' ')}
                              </span>
                            </div>

                            {/* Progress bar visual for MAD % */}
                            <div className="w-full bg-tl-panel rounded-full h-1.5 overflow-hidden border border-tl-border">
                              <div
                                className={`h-full ${
                                  tr.transition_type === 'SCENE_CUT'
                                    ? 'bg-tl-alert'
                                    : tr.transition_type === 'ELEVATED_CHANGE'
                                      ? 'bg-tl-cyan'
                                      : 'bg-tl-muted'
                                }`}
                                style={{ width: `${Math.min(100, tr.mean_absolute_difference * 2)}%` }}
                              />
                            </div>

                            <div className="flex items-center justify-between text-[10px] font-mono text-tl-muted">
                              <span>MAD: {tr.mean_absolute_difference.toFixed(1)}%</span>
                              <span>MSE: {tr.mean_squared_error.toFixed(0)}</span>
                              <span>Lum Delta: {tr.luminance_delta.toFixed(1)}</span>
                            </div>
                            <p className="text-[11px] text-tl-muted leading-tight font-sans">
                              {tr.description}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                )}

                {/* TAB 3: Disclosures & Limitations */}
                {activeTab === 'limitations' && (
                  <div className="space-y-4 text-xs">
                    <div className="space-y-2">
                      <span className="text-[11px] font-semibold text-tl-text uppercase tracking-wider block">
                        Methodological Limitations
                      </span>
                      <ul className="space-y-1.5 text-tl-text/90 pl-3.5 list-disc leading-relaxed">
                        {analysisResult.assessment.limitations.map((lim, i) => (
                          <li key={i}>{lim}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="space-y-2 pt-3 border-t border-tl-border">
                      <span className="text-[11px] font-semibold text-tl-text uppercase tracking-wider block">
                        Forensic Disclosures
                      </span>
                      <ul className="space-y-1.5 text-tl-muted pl-3.5 list-disc leading-relaxed">
                        {analysisResult.disclosures.map((disc, i) => (
                          <li key={i}>{disc}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}
              </section>
            )}

            {!isAnalyzing && !analysisResult && (
              <section className="rounded-lg border border-tl-border bg-tl-panel p-8 text-center space-y-3">
                <div className="w-10 h-10 rounded-lg border border-tl-border bg-tl-bg-secondary mx-auto flex items-center justify-center text-tl-cyan">
                  <ScanSearch className="w-5 h-5" />
                </div>
                <h3 className="text-sm font-semibold text-tl-text">Ready for Video Analysis</h3>
                <p className="text-xs text-tl-muted max-w-sm mx-auto leading-relaxed">
                  Click &ldquo;Submit to Forensic Engine&rdquo; above to extract representative keyframes,
                  verify cryptographic custody, and evaluate temporal transitions.
                </p>
              </section>
            )}
          </div>
        </div>
      ) : (
        /* Empty State */
        <section className="rounded-lg border border-tl-border bg-tl-panel p-12 text-center space-y-4">
          <div className="w-12 h-12 rounded-lg border border-tl-border bg-tl-bg-secondary mx-auto flex items-center justify-center text-tl-muted">
            <Film className="w-6 h-6" />
          </div>
          <div className="max-w-md mx-auto space-y-1.5">
            <h2 className="font-display text-base font-semibold text-tl-text">
              No Video Staged for Analysis
            </h2>
            <p className="text-xs text-tl-muted leading-relaxed">
              Upload an MP4, WebM, MOV, MKV, or AVI video file to perform server-side container verification,
              frame extraction, and temporal continuity analysis.
            </p>
          </div>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-tl-cyan text-xs font-semibold text-black hover:bg-tl-cyan/90 transition-colors"
          >
            <Upload className="w-4 h-4" />
            <span>Select Video File</span>
          </button>
        </section>
      )}
    </div>
  );
};

export default VideoForensicsPage;
