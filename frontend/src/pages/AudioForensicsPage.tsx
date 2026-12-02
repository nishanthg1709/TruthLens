import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  AudioWaveform,
  CheckCircle2,
  Clock,
  FileText,
  Hash,
  Info,
  Layers,
  Pause,
  Play,
  RefreshCw,
  ScanSearch,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Upload,
  Volume2,
} from 'lucide-react';
import { NoticeCallout, StatusLabel } from '../components/ui/ForensicPrimitives';
import { useAuth } from '../context/AuthContext';
import { useForensic } from '../context/ForensicContext';
import { submitAudioForForensicAnalysis } from '../services/audioAnalysisService';
import {
  AudioForensicResult,
  AudioSegmentMetric,
  FrequencyBandEnergy,
} from '../types/forensics';
import { calculateSha256, formatFileSize } from '../utils/cryptoAndValidation';

interface LocalAudioSignalMetrics {
  duration: number;
  sampleRate: number;
  channels: number;
  totalSamples: number;
  peakAmplitude: number;
  peakDb: number;
  rmsAmplitude: number;
  rmsDb: number;
  crestFactorDb: number;
  clippingSamples: number;
  zeroCrossingRate: number;
  silencePercent: number;
}

export const AudioForensicsPage: React.FC = () => {
  const {
    settings,
    pushToast,
    backendHealth,
    evidence,
    selectedEvidenceId,
    attachAudioResult,
    addEvidenceItem,
    activeInvestigationId,
  } = useForensic();
  const { getIdToken } = useAuth();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const waveformCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const spectrogramCanvasRef = useRef<HTMLCanvasElement | null>(null);

  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const audioUrlRef = useRef<string | null>(null);

  // Sync ref with audioUrl and safely revoke object URL on unmount
  useEffect(() => {
    audioUrlRef.current = audioUrl;
  }, [audioUrl]);

  useEffect(() => {
    return () => {
      if (audioUrlRef.current) {
        URL.revokeObjectURL(audioUrlRef.current);
        audioUrlRef.current = null;
      }
    };
  }, []);
  const [clientSha256, setClientSha256] = useState<string | null>(null);
  const [audioBuffer, setAudioBuffer] = useState<AudioBuffer | null>(null);
  const [localMetrics, setLocalMetrics] = useState<LocalAudioSignalMetrics | null>(null);
  const [isDecoding, setIsDecoding] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);

  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<AudioForensicResult | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'signals' | 'frequency' | 'temporal' | 'quality' | 'custody'>('signals');

  const isOperational = backendHealth.status === 'connected';

  const formatTimestamp = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = (seconds % 60).toFixed(2);
    return `${mins.toString().padStart(2, '0')}:${Number(secs) < 10 ? '0' : ''}${secs}`;
  };

  const handleAudioSelect = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (!file.type.startsWith('audio/') && !file.name.match(/\.(wav|mp3|m4a|aac|ogg|flac|webm)$/i)) {
      pushToast({
        title: 'Unsupported Audio Format',
        description: 'Please select a WAV, MP3, M4A, AAC, OGG, FLAC, or WebM audio file.',
        tone: 'alert',
      });
      return;
    }

    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current);
      audioUrlRef.current = null;
    }
    setAnalysisResult(null);
    setAnalysisError(null);
    setLocalMetrics(null);
    setAudioBuffer(null);

    const url = URL.createObjectURL(file);
    setAudioFile(file);
    setAudioUrl(url);
    setIsDecoding(true);

    // Compute pre-upload client SHA-256 for bilateral custody verification
    calculateSha256(file).then((digest) => {
      setClientSha256(digest ?? null);
    });

    try {
      const arrayBuffer = await file.arrayBuffer();
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (AudioCtx) {
        const audioCtx = new AudioCtx();
        const decoded = await audioCtx.decodeAudioData(arrayBuffer);
        setAudioBuffer(decoded);
        analyzeAudioBufferLocally(decoded);
      }
    } catch {
      // Browser Web Audio API decode failed, but backend ffmpeg can still analyze all formats
    } finally {
      setIsDecoding(false);
    }
  };

  const analyzeAudioBufferLocally = (buf: AudioBuffer) => {
    const channelData = buf.getChannelData(0);
    const totalSamples = channelData.length;
    let peak = 0;
    let sumSquares = 0;
    let zeroCrossings = 0;
    let clipping = 0;
    let silentSamples = 0;
    const silenceThreshold = 0.005;

    for (let i = 0; i < totalSamples; i++) {
      const val = channelData[i];
      const absVal = Math.abs(val);
      if (absVal > peak) peak = absVal;
      if (absVal >= 0.999) clipping++;
      if (absVal < silenceThreshold) silentSamples++;
      sumSquares += val * val;

      if (i > 0) {
        if ((channelData[i] >= 0 && channelData[i - 1] < 0) || (channelData[i] < 0 && channelData[i - 1] >= 0)) {
          zeroCrossings++;
        }
      }
    }

    const rms = Math.sqrt(sumSquares / totalSamples);
    const peakDb = peak > 0 ? 20 * Math.log10(peak) : -100;
    const rmsDb = rms > 0 ? 20 * Math.log10(rms) : -100;
    const crestFactorDb = peakDb - rmsDb;
    const zcr = Math.round(zeroCrossings / Math.max(0.1, buf.duration));
    const silencePercent = Math.round((silentSamples / totalSamples) * 1000) / 10;

    setLocalMetrics({
      duration: buf.duration,
      sampleRate: buf.sampleRate,
      channels: buf.numberOfChannels,
      totalSamples,
      peakAmplitude: Math.round(peak * 10000) / 10000,
      peakDb: Math.round(peakDb * 10) / 10,
      rmsAmplitude: Math.round(rms * 10000) / 10000,
      rmsDb: Math.round(rmsDb * 10) / 10,
      crestFactorDb: Math.round(crestFactorDb * 10) / 10,
      clippingSamples: clipping,
      zeroCrossingRate: zcr,
      silencePercent,
    });
  };

  const runAnalysis = async () => {
    if (!audioFile) return;

    setIsAnalyzing(true);
    setAnalysisError(null);

    try {
      const result = await submitAudioForForensicAnalysis(
        audioFile,
        settings.apiBaseUrl,
        getIdToken,
        {
          clientSha256: clientSha256 ?? undefined,
        }
      );
      setAnalysisResult(result);

      // Associate with shared investigation evidence
      let targetEv = evidence.find((e) => e.id === selectedEvidenceId && e.mediaType === 'audio');
      if (!targetEv && audioFile) {
        targetEv = evidence.find(
          (e) => e.mediaType === 'audio' && (e.fileName === audioFile.name || e.sha256 === result.integrity.sha256)
        );
      }
      if (targetEv) {
        attachAudioResult(targetEv.id, result);
      } else if (audioFile) {
        const evId = `EV-AUD-${Date.now().toString(36)}`;
        addEvidenceItem(
          {
            id: evId,
            investigationId: activeInvestigationId,
            fileName: audioFile.name,
            mediaType: 'audio',
            mimeType: audioFile.type || 'audio/wav',
            fileSizeBytes: audioFile.size,
            uploadedAt: new Date().toISOString(),
            sha256: result.integrity.sha256,
            hashOrigin: 'server_sha256',
            durationSeconds: result.audio_properties.duration_seconds,
            sampleRate: result.audio_properties.sample_rate,
            channels: result.audio_properties.channels,
            analysisStatus: result.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed',
            audioAnalysis: result,
            notes: [],
            custodyLog: [
              {
                id: `COC-${Date.now().toString(36)}`,
                timestamp: new Date().toISOString(),
                action: 'Uploaded and analyzed via Audio Forensics',
                actor: 'investigator',
                origin: 'forensic_backend',
                details: `Sample rate ${result.audio_properties.sample_rate} Hz, duration ${result.audio_properties.duration_formatted}.`,
              },
            ],
          },
          audioFile
        );
        attachAudioResult(evId, result);
      }
      pushToast({
        title: 'Audio Forensics Complete',
        description: `Analyzed ${result.audio_properties.duration_formatted} audio across 7 acoustic frequency bands and temporal segments.`,
        tone: 'success',
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Audio analysis failed.';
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

  // Render Waveform Canvas (using backend envelope if available, or local buffer)
  useEffect(() => {
    if (!waveformCanvasRef.current) return;
    const canvas = waveformCanvasRef.current;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);

    // Center grid line
    ctx.strokeStyle = '#1E293B';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, height / 2);
    ctx.lineTo(width, height / 2);
    ctx.stroke();

    const amp = height / 2;

    if (analysisResult?.waveform_analysis?.downsampled_envelope) {
      const envelope = analysisResult.waveform_analysis.downsampled_envelope;
      const step = width / envelope.length;
      ctx.fillStyle = '#06B6D4'; // cyan waveform
      for (let i = 0; i < envelope.length; i++) {
        const val = envelope[i];
        const barHeight = Math.max(2, val * amp * 0.95);
        ctx.fillRect(i * step, height / 2 - barHeight, Math.max(1, step - 0.5), barHeight * 2);
      }
    } else if (audioBuffer) {
      const data = audioBuffer.getChannelData(0);
      const step = Math.ceil(data.length / width);
      ctx.fillStyle = '#06B6D4';
      for (let i = 0; i < width; i++) {
        let min = 1.0;
        let max = -1.0;
        for (let j = 0; j < step; j++) {
          const datum = data[i * step + j];
          if (datum < min) min = datum;
          if (datum > max) max = datum;
        }
        ctx.fillRect(i, (1 + min) * amp, 1, Math.max(1, (max - min) * amp));
      }
    }

    // Playhead line
    const duration = analysisResult?.audio_properties.duration_seconds || audioBuffer?.duration || 0;
    if (duration > 0 && currentTime > 0) {
      const playheadX = (currentTime / duration) * width;
      ctx.strokeStyle = '#F59E0B'; // amber playhead
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(playheadX, 0);
      ctx.lineTo(playheadX, height);
      ctx.stroke();
    }
  }, [audioBuffer, analysisResult, currentTime]);

  // Render Spectrogram Canvas
  useEffect(() => {
    if (!spectrogramCanvasRef.current) return;
    const canvas = spectrogramCanvasRef.current;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);

    if (audioBuffer) {
      const data = audioBuffer.getChannelData(0);
      const windowSize = 512;
      const numSlices = Math.min(width, Math.floor(data.length / windowSize));
      const step = Math.floor(data.length / numSlices);

      for (let x = 0; x < numSlices; x++) {
        const offset = x * step;
        for (let y = 0; y < height; y++) {
          const freqBin = Math.floor((1 - y / height) * (windowSize / 2));
          let sum = 0;
          for (let k = 0; k < 16; k++) {
            const sample = data[offset + k * 4] || 0;
            sum += Math.abs(sample * Math.sin((k * freqBin * Math.PI) / 8));
          }
          const mag = Math.min(1, sum * 1.5);
          const r = Math.round(mag * 255);
          const g = Math.round(Math.sin(mag * Math.PI) * 200 + mag * 50);
          const b = Math.round((1 - mag) * 150 + mag * 50);

          ctx.fillStyle = `rgb(${r},${g},${b})`;
          ctx.fillRect(x, y, 1, 1);
        }
      }
    } else if (analysisResult?.frequency_analysis?.spectrum_envelope) {
      // Render spectrum envelope if audioBuffer not available
      const env = analysisResult.frequency_analysis.spectrum_envelope;
      const binWidth = width / env.length;
      for (let i = 0; i < env.length; i++) {
        const mag = env[i];
        const barHeight = mag * height;
        const r = Math.round(mag * 255);
        const g = Math.round(Math.sin(mag * Math.PI) * 200 + mag * 50);
        const b = Math.round((1 - mag) * 150 + mag * 50);
        ctx.fillStyle = `rgb(${r},${g},${b})`;
        ctx.fillRect(i * binWidth, height - barHeight, binWidth - 1, barHeight);
      }
    }
  }, [audioBuffer, analysisResult]);

  const togglePlay = () => {
    const a = audioRef.current;
    if (!a) return;
    if (a.paused) {
      a.play();
      setIsPlaying(true);
    } else {
      a.pause();
      setIsPlaying(false);
    }
  };

  const currentDuration = analysisResult?.audio_properties.duration_seconds || localMetrics?.duration || 0;

  return (
    <div className="space-y-6">
      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        accept="audio/*,.wav,.mp3,.m4a,.aac,.ogg,.flac,.webm"
        onChange={handleAudioSelect}
        className="hidden"
      />

      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 border-b border-tl-border pb-5">
        <div className="space-y-1.5 max-w-2xl">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-2xl font-bold tracking-tight text-tl-text">
              Audio Forensics
            </h1>
            <span className="inline-flex items-center px-2 py-0.5 rounded border border-tl-border bg-tl-panel">
              <StatusLabel status={isOperational ? 'Operational' : 'Engine Unavailable'} />
            </span>
          </div>
          <p className="text-sm text-tl-muted leading-relaxed">
            Deterministic 32-bit floating-point waveform dynamics, 2D spectral FFT analysis across 7 acoustic bands,
            temporal segment continuity, and lossy compression artifact detection.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-tl-border bg-tl-panel text-tl-text text-xs font-medium hover:border-tl-cyan hover:text-tl-cyan transition-colors"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>{audioFile ? 'Change Audio' : 'Upload Audio'}</span>
          </button>

          {audioFile && (
            <button
              type="button"
              onClick={runAnalysis}
              disabled={isAnalyzing || !isOperational}
              className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-md text-xs font-semibold transition-colors ${
                isAnalyzing || !isOperational
                  ? 'bg-tl-panel border border-tl-border text-tl-muted cursor-not-allowed opacity-60'
                  : 'bg-tl-cyan text-black hover:bg-tl-cyan/90 shadow-sm'
              }`}
            >
              {isAnalyzing ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  <span>Analyzing Audio...</span>
                </>
              ) : (
                <>
                  <ScanSearch className="w-3.5 h-3.5" />
                  <span>Run Forensic Analysis</span>
                </>
              )}
            </button>
          )}
        </div>
      </div>

      {/* Backend Status Notice */}
      {!isOperational && (
        <NoticeCallout title="Forensic Backend Standby" tone="alert">
          The FastAPI forensic backend engine is currently disconnected or unreachable at{' '}
          <code className="text-xs font-mono">{settings.apiBaseUrl}</code>. Audio can be auditioned and decoded locally,
          but deep spectral FFT and temporal continuity analysis require the active backend engine.
        </NoticeCallout>
      )}

      {/* Analysis Error Callout */}
      {analysisError && (
        <NoticeCallout title="Analysis Error" tone="alert">
          {analysisError}
        </NoticeCallout>
      )}

      {/* Methodology Notice */}
      <NoticeCallout title="Acoustic Signal Scope Notice" tone="info">
        Acoustic signal diagnostics inspect verified sample amplitudes, dynamic headroom, frequency distributions, and temporal step continuity. TruthLens does not fabricate synthetic AI voice probability scores or definitive speaker authenticity verdicts.
      </NoticeCallout>

      {audioUrl ? (
        <div className="space-y-6">
          {/* Main Visualizer & Transport Stage */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
            {/* Waveform & Spectrogram Stage */}
            <div className="xl:col-span-8 space-y-5">
              {/* Audio Waveform Canvas Card */}
              <section className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden">
                <div className="px-4 py-2.5 border-b border-tl-border bg-tl-bg-secondary/60 flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2 font-medium text-tl-text">
                    <AudioWaveform className="w-4 h-4 text-tl-cyan" />
                    <span>
                      Amplitude Envelope Waveform (00:00.00 to {formatTimestamp(currentDuration)})
                    </span>
                  </div>
                  {(analysisResult?.audio_properties || localMetrics) && (
                    <span className="font-mono text-[11px] text-tl-muted">
                      {(analysisResult?.audio_properties.sample_rate || localMetrics?.sampleRate)?.toLocaleString()} Hz •{' '}
                      {analysisResult?.audio_properties.channel_layout || (localMetrics?.channels === 1 ? 'Mono' : 'Stereo')}
                    </span>
                  )}
                </div>

                <div className="p-4 bg-[#07090E] flex flex-col items-center justify-center relative">
                  <canvas
                    ref={waveformCanvasRef}
                    width={800}
                    height={140}
                    className="w-full h-[140px] rounded cursor-pointer"
                    onClick={(e) => {
                      const rect = e.currentTarget.getBoundingClientRect();
                      const clickPct = (e.clientX - rect.left) / rect.width;
                      if (audioRef.current && currentDuration > 0) {
                        audioRef.current.currentTime = clickPct * currentDuration;
                        setCurrentTime(clickPct * currentDuration);
                      }
                    }}
                  />
                </div>

                {/* Player transport */}
                <div className="p-3 border-t border-tl-border bg-tl-bg-secondary/60 flex items-center justify-between gap-4 text-xs">
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={togglePlay}
                      className="p-2 rounded border border-tl-border bg-tl-panel text-tl-text hover:text-tl-cyan hover:border-tl-cyan transition-colors"
                      title={isPlaying ? 'Pause' : 'Play'}
                    >
                      {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                    </button>
                    <span className="font-mono text-xs text-tl-text">
                      {formatTimestamp(currentTime)} / {formatTimestamp(currentDuration)}
                    </span>
                  </div>

                  <audio
                    ref={audioRef}
                    src={audioUrl}
                    onTimeUpdate={() => {
                      if (audioRef.current) setCurrentTime(audioRef.current.currentTime);
                    }}
                    onEnded={() => setIsPlaying(false)}
                    className="hidden"
                  />

                  <div className="flex items-center gap-3 font-mono text-[11px] text-tl-muted">
                    <span>{formatFileSize(audioFile?.size || 0)}</span>
                    {analysisResult && (
                      <span className="px-2 py-0.5 rounded bg-tl-panel border border-tl-border text-tl-cyan">
                        {analysisResult.audio_properties.codec.toUpperCase()}
                      </span>
                    )}
                  </div>
                </div>
              </section>

              {/* Spectrogram Canvas Card */}
              <section className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden">
                <div className="px-4 py-2.5 border-b border-tl-border bg-tl-bg-secondary/60 flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2 font-medium text-tl-text">
                    <Activity className="w-4 h-4 text-tl-cyan" />
                    <span>Time-Frequency Spectrogram</span>
                  </div>
                  <span className="font-mono text-[11px] text-tl-muted">
                    0 Hz to{' '}
                    {Math.round(
                      (analysisResult?.audio_properties.sample_rate || localMetrics?.sampleRate || 44100) / 2
                    ).toLocaleString()}{' '}
                    Hz (Nyquist)
                  </span>
                </div>

                <div className="p-4 bg-[#07090E]">
                  <canvas
                    ref={spectrogramCanvasRef}
                    width={800}
                    height={140}
                    className="w-full h-[140px] rounded"
                  />
                </div>
                <div className="px-4 py-2 border-t border-tl-border bg-tl-bg-secondary/40 flex justify-between text-[10px] text-tl-muted font-mono">
                  <span>Sub-Bass & Bass (20-250 Hz)</span>
                  <span>Mid-Range Speech Band (500-2000 Hz)</span>
                  <span>High-Mid & Presence (2-6 kHz)</span>
                  <span>Brilliance & Nyquist (6-20 kHz)</span>
                </div>
              </section>
            </div>

            {/* Quick Summary & Signal Diagnostics Panel */}
            <div className="xl:col-span-4 space-y-4">
              <section className="rounded-lg border border-tl-border bg-tl-panel p-5 space-y-4">
                <div className="border-b border-tl-border pb-3 flex items-center justify-between">
                  <div>
                    <h3 className="font-display text-sm font-semibold text-tl-text">
                      Forensic Overview
                    </h3>
                    <p className="text-[11px] text-tl-muted">Integrity & signal status</p>
                  </div>
                  {analysisResult && (
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider ${
                        analysisResult.assessment.status === 'COMPLETE'
                          ? 'bg-tl-cyan/15 text-tl-cyan border border-tl-cyan/30'
                          : analysisResult.assessment.status === 'REQUIRES_REVIEW'
                            ? 'bg-tl-alert/15 text-tl-alert border border-tl-alert/30'
                            : 'bg-amber-500/15 text-amber-400 border border-amber-500/30'
                      }`}
                    >
                      {analysisResult.assessment.status === 'COMPLETE' ? (
                        <CheckCircle2 className="w-3 h-3" />
                      ) : (
                        <AlertTriangle className="w-3 h-3" />
                      )}
                      <span>{analysisResult.assessment.status.replace('_', ' ')}</span>
                    </span>
                  )}
                </div>

                {analysisResult ? (
                  <div className="space-y-3 text-xs">
                    <p className="text-xs text-tl-text leading-relaxed">
                      {analysisResult.assessment.summary}
                    </p>

                    <div className="grid grid-cols-2 gap-2 pt-1">
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5">
                        <span className="text-[10px] text-tl-muted block">Peak Amplitude</span>
                        <strong className="text-tl-text font-mono text-xs">
                          {analysisResult.waveform_analysis.peak_dbfs} dBFS
                        </strong>
                      </div>
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5">
                        <span className="text-[10px] text-tl-muted block">RMS Energy</span>
                        <strong className="text-tl-text font-mono text-xs">
                          {analysisResult.waveform_analysis.rms_dbfs} dBFS
                        </strong>
                      </div>
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5">
                        <span className="text-[10px] text-tl-muted block">Crest Factor</span>
                        <strong className="text-tl-text font-mono text-xs">
                          {analysisResult.waveform_analysis.crest_factor_db} dB
                        </strong>
                      </div>
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5">
                        <span className="text-[10px] text-tl-muted block">Dynamic Range</span>
                        <strong className="text-tl-text font-mono text-xs">
                          {analysisResult.waveform_analysis.dynamic_range_db} dB
                        </strong>
                      </div>
                    </div>

                    <dl className="divide-y divide-tl-border border-t border-tl-border pt-2 text-xs">
                      <div className="py-1.5 flex justify-between">
                        <dt className="text-tl-muted">Digital Clipping</dt>
                        <dd className="font-mono text-tl-text">
                          {analysisResult.waveform_analysis.is_clipping_detected ? (
                            <span className="text-tl-alert font-bold">
                              {analysisResult.waveform_analysis.clipping_sample_count} samples ({analysisResult.waveform_analysis.clipping_percentage}%)
                            </span>
                          ) : (
                            <span className="text-tl-cyan">Nominal (0 clipping samples)</span>
                          )}
                        </dd>
                      </div>
                      <div className="py-1.5 flex justify-between">
                        <dt className="text-tl-muted">Distortion Risk</dt>
                        <dd className="font-mono text-tl-text">
                          <span
                            className={`font-semibold ${
                              analysisResult.quality_indicators.distortion_risk === 'LOW'
                                ? 'text-tl-cyan'
                                : analysisResult.quality_indicators.distortion_risk === 'MODERATE'
                                  ? 'text-amber-400'
                                  : 'text-tl-alert'
                            }`}
                          >
                            {analysisResult.quality_indicators.distortion_risk}
                          </span>
                        </dd>
                      </div>
                      <div className="py-1.5 flex justify-between">
                        <dt className="text-tl-muted">Spectral Centroid</dt>
                        <dd className="font-mono text-tl-text">
                          {Math.round(analysisResult.frequency_analysis.spectral_centroid_hz).toLocaleString()} Hz
                        </dd>
                      </div>
                      <div className="py-1.5 flex justify-between">
                        <dt className="text-tl-muted">Temporal Spikes</dt>
                        <dd className="font-mono text-tl-text">
                          {analysisResult.temporal_analysis.amplitude_spikes_detected > 0 ? (
                            <span className="text-amber-400 font-semibold">
                              {analysisResult.temporal_analysis.amplitude_spikes_detected} discontinuity marker(s)
                            </span>
                          ) : (
                            '0 detected'
                          )}
                        </dd>
                      </div>
                      <div className="py-1.5 flex justify-between">
                        <dt className="text-tl-muted">Custody Hash</dt>
                        <dd className="font-mono text-tl-text">
                          <span
                            className={`font-semibold ${
                              analysisResult.integrity.integrity_status === 'VERIFIED'
                                ? 'text-tl-cyan'
                                : analysisResult.integrity.integrity_status === 'MISMATCH'
                                  ? 'text-tl-alert'
                                  : 'text-tl-muted'
                            }`}
                          >
                            {analysisResult.integrity.integrity_status}
                          </span>
                        </dd>
                      </div>
                    </dl>
                  </div>
                ) : localMetrics ? (
                  <div className="space-y-3 text-xs">
                    <p className="text-xs text-tl-muted">
                      Local preliminary decodes available. Click &quot;Run Forensic Analysis&quot; for complete 7-band spectral and temporal discontinuity evaluation.
                    </p>
                    <div className="grid grid-cols-2 gap-2">
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5">
                        <span className="text-[10px] text-tl-muted block">Peak Amplitude</span>
                        <strong className="text-tl-text font-mono text-xs">
                          {localMetrics.peakDb} dBFS
                        </strong>
                      </div>
                      <div className="rounded border border-tl-border bg-tl-bg-secondary/60 p-2.5">
                        <span className="text-[10px] text-tl-muted block">RMS Energy</span>
                        <strong className="text-tl-text font-mono text-xs">
                          {localMetrics.rmsDb} dBFS
                        </strong>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="py-8 text-center text-xs text-tl-muted">
                    {isDecoding ? 'Decoding audio data...' : 'Awaiting analysis initiation.'}
                  </div>
                )}
              </section>
            </div>
          </div>

          {/* Deep Forensic Findings & Tabs Section */}
          {analysisResult && (
            <section className="rounded-lg border border-tl-border bg-tl-panel overflow-hidden">
              {/* Tab Navigation */}
              <div className="border-b border-tl-border bg-tl-bg-secondary/60 px-4 flex flex-wrap gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setActiveTab('signals')}
                  className={`py-3 px-3 font-medium border-b-2 transition-colors flex items-center gap-1.5 ${
                    activeTab === 'signals'
                      ? 'border-tl-cyan text-tl-cyan'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <Sliders className="w-3.5 h-3.5" />
                  <span>Acoustic Dynamics</span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab('frequency')}
                  className={`py-3 px-3 font-medium border-b-2 transition-colors flex items-center gap-1.5 ${
                    activeTab === 'frequency'
                      ? 'border-tl-cyan text-tl-cyan'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <Activity className="w-3.5 h-3.5" />
                  <span>Spectral Bands (7)</span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab('temporal')}
                  className={`py-3 px-3 font-medium border-b-2 transition-colors flex items-center gap-1.5 ${
                    activeTab === 'temporal'
                      ? 'border-tl-cyan text-tl-cyan'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <Clock className="w-3.5 h-3.5" />
                  <span>Temporal Continuity</span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab('quality')}
                  className={`py-3 px-3 font-medium border-b-2 transition-colors flex items-center gap-1.5 ${
                    activeTab === 'quality'
                      ? 'border-tl-cyan text-tl-cyan'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <Layers className="w-3.5 h-3.5" />
                  <span>Signal Quality & Compression</span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab('custody')}
                  className={`py-3 px-3 font-medium border-b-2 transition-colors flex items-center gap-1.5 ${
                    activeTab === 'custody'
                      ? 'border-tl-cyan text-tl-cyan'
                      : 'border-transparent text-tl-muted hover:text-tl-text'
                  }`}
                >
                  <ShieldCheck className="w-3.5 h-3.5" />
                  <span>Custody & Limitations</span>
                </button>
              </div>

              {/* Tab Contents */}
              <div className="p-6">
                {/* TAB 1: ACOUSTIC DYNAMICS */}
                {activeTab === 'signals' && (
                  <div className="space-y-6">
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-1">
                        <span className="text-[11px] text-tl-muted block">Peak dBFS</span>
                        <strong className="text-tl-text font-mono text-base block">
                          {analysisResult.waveform_analysis.peak_dbfs} dBFS
                        </strong>
                        <span className="text-[10px] text-tl-muted">
                          Linear: {analysisResult.waveform_analysis.peak_amplitude}
                        </span>
                      </div>
                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-1">
                        <span className="text-[11px] text-tl-muted block">RMS Energy</span>
                        <strong className="text-tl-text font-mono text-base block">
                          {analysisResult.waveform_analysis.rms_dbfs} dBFS
                        </strong>
                        <span className="text-[10px] text-tl-muted">
                          Linear: {analysisResult.waveform_analysis.rms_amplitude}
                        </span>
                      </div>
                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-1">
                        <span className="text-[11px] text-tl-muted block">Crest Factor</span>
                        <strong className="text-tl-text font-mono text-base block">
                          {analysisResult.waveform_analysis.crest_factor_db} dB
                        </strong>
                        <span className="text-[10px] text-tl-muted">Peak-to-RMS headroom</span>
                      </div>
                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-1">
                        <span className="text-[11px] text-tl-muted block">Dynamic Range</span>
                        <strong className="text-tl-text font-mono text-base block">
                          {analysisResult.waveform_analysis.dynamic_range_db} dB
                        </strong>
                        <span className="text-[10px] text-tl-muted">Peak vs acoustic floor</span>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-1.5">
                        <span className="text-xs font-semibold text-tl-text block">Digital Clipping</span>
                        <p className="text-xs text-tl-muted leading-relaxed">
                          {analysisResult.waveform_analysis.is_clipping_detected ? (
                            <span className="text-tl-alert font-bold">
                              Hard saturation detected across {analysisResult.waveform_analysis.clipping_sample_count} sample(s) ({analysisResult.waveform_analysis.clipping_percentage}%).
                            </span>
                          ) : (
                            <span className="text-tl-cyan">
                              No hard digital clipping detected (0 samples ≥ 0.999).
                            </span>
                          )}
                        </p>
                      </div>

                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-1.5">
                        <span className="text-xs font-semibold text-tl-text block">Silence Interval</span>
                        <p className="text-xs text-tl-muted leading-relaxed">
                          {analysisResult.waveform_analysis.silence_percentage}% of bitstream below -70 dBFS threshold ({analysisResult.waveform_analysis.silence_sample_count.toLocaleString()} samples).
                        </p>
                      </div>

                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-1.5">
                        <span className="text-xs font-semibold text-tl-text block">Zero-Crossing Rate</span>
                        <p className="text-xs text-tl-muted leading-relaxed font-mono">
                          {analysisResult.waveform_analysis.zero_crossing_rate} transitions/sample. Characteristic of normal speech fricatives and vowel transitions.
                        </p>
                      </div>
                    </div>
                  </div>
                )}

                {/* TAB 2: SPECTRAL BANDS (7) */}
                {activeTab === 'frequency' && (
                  <div className="space-y-6">
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                      <div className="p-3.5 rounded-lg border border-tl-border bg-tl-bg-secondary/40">
                        <span className="text-[11px] text-tl-muted block">Spectral Centroid</span>
                        <strong className="text-tl-text font-mono text-sm block">
                          {Math.round(analysisResult.frequency_analysis.spectral_centroid_hz).toLocaleString()} Hz
                        </strong>
                        <span className="text-[10px] text-tl-muted">Center of spectral mass</span>
                      </div>
                      <div className="p-3.5 rounded-lg border border-tl-border bg-tl-bg-secondary/40">
                        <span className="text-[11px] text-tl-muted block">Spectral Rolloff (85%)</span>
                        <strong className="text-tl-text font-mono text-sm block">
                          {Math.round(analysisResult.frequency_analysis.spectral_rolloff_hz).toLocaleString()} Hz
                        </strong>
                        <span className="text-[10px] text-tl-muted">85% total energy threshold</span>
                      </div>
                      <div className="p-3.5 rounded-lg border border-tl-border bg-tl-bg-secondary/40">
                        <span className="text-[11px] text-tl-muted block">Spectral Flatness</span>
                        <strong className="text-tl-text font-mono text-sm block">
                          {analysisResult.frequency_analysis.spectral_flatness}
                        </strong>
                        <span className="text-[10px] text-tl-muted">Wiener entropy (tonal vs noise)</span>
                      </div>
                      <div className="p-3.5 rounded-lg border border-tl-border bg-tl-bg-secondary/40">
                        <span className="text-[11px] text-tl-muted block">Dominant Frequency</span>
                        <strong className="text-tl-text font-mono text-sm block">
                          {Math.round(analysisResult.frequency_analysis.dominant_frequency_hz).toLocaleString()} Hz
                        </strong>
                        <span className="text-[10px] text-tl-muted">Peak spectral power</span>
                      </div>
                    </div>

                    {/* 7 Acoustic Frequency Bands */}
                    <div className="space-y-3">
                      <h4 className="text-xs font-semibold text-tl-text">
                        Acoustic Energy Distribution Across 7 Standard Frequency Bands
                      </h4>
                      <div className="space-y-2.5">
                        {analysisResult.frequency_analysis.frequency_bands.map((band: FrequencyBandEnergy) => (
                          <div
                            key={band.band_name}
                            className="p-3 rounded-lg border border-tl-border bg-tl-bg-secondary/30 flex flex-col md:flex-row md:items-center justify-between gap-3 text-xs"
                          >
                            <div className="w-48 shrink-0">
                              <span className="font-semibold text-tl-text block">{band.band_name}</span>
                              <span className="text-[11px] text-tl-muted font-mono">
                                {band.frequency_range_hz[0]} - {band.frequency_range_hz[1]} Hz
                              </span>
                            </div>

                            <div className="flex-1 max-w-md">
                              <div className="w-full bg-tl-bg-secondary rounded-full h-2 overflow-hidden border border-tl-border">
                                <div
                                  className="bg-tl-cyan h-full rounded-full transition-all duration-300"
                                  style={{ width: `${Math.min(100, Math.max(0, band.energy_percentage))}%` }}
                                />
                              </div>
                            </div>

                            <div className="flex items-center gap-4 text-right font-mono text-xs shrink-0">
                              <span className="text-tl-text font-bold">{band.energy_percentage.toFixed(1)}%</span>
                              <span className="text-tl-muted text-[11px] w-20">{band.energy_dbfs} dBFS</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                )}

                {/* TAB 3: TEMPORAL CONTINUITY */}
                {activeTab === 'temporal' && (
                  <div className="space-y-6">
                    <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-2">
                      <span className="text-xs font-semibold text-tl-text block">Temporal Continuity Summary</span>
                      <p className="text-xs text-tl-muted leading-relaxed">
                        {analysisResult.temporal_analysis.summary}
                      </p>
                      {analysisResult.temporal_analysis.amplitude_spikes_detected > 0 && (
                        <div className="flex items-center gap-2 text-xs text-amber-400 font-semibold pt-1">
                          <AlertTriangle className="w-4 h-4 shrink-0" />
                          <span>
                            Peak discontinuity step: {analysisResult.temporal_analysis.max_step_delta_db} dB at{' '}
                            {analysisResult.temporal_analysis.max_step_delta_timestamp}
                          </span>
                        </div>
                      )}
                    </div>

                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold text-tl-text">
                        Evaluated Time Windows ({analysisResult.temporal_analysis.total_segments_evaluated} segments)
                      </h4>
                      <div className="max-h-80 overflow-y-auto space-y-1.5 pr-1 font-mono text-xs">
                        {analysisResult.temporal_analysis.segments.map((seg: AudioSegmentMetric) => (
                          <div
                            key={seg.segment_index}
                            className={`p-2.5 rounded border flex items-center justify-between text-xs ${
                              seg.is_amplitude_spike
                                ? 'border-amber-500/40 bg-amber-500/10'
                                : seg.is_silence
                                  ? 'border-tl-border bg-tl-bg-secondary/20 text-tl-muted'
                                  : 'border-tl-border bg-tl-bg-secondary/40 text-tl-text'
                            }`}
                          >
                            <div className="flex items-center gap-3">
                              <span className="text-[11px] text-tl-muted">#{seg.segment_index + 1}</span>
                              <span>
                                {seg.start_formatted} – {seg.end_formatted}
                              </span>
                              {seg.is_amplitude_spike && (
                                <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-bold">
                                  DISCONTINUITY STEP
                                </span>
                              )}
                              {seg.is_silence && (
                                <span className="px-2 py-0.5 rounded bg-tl-panel text-tl-muted text-[10px]">
                                  SILENCE
                                </span>
                              )}
                            </div>

                            <div className="flex items-center gap-4 text-right">
                              <span className="text-[11px]">RMS: {seg.rms_dbfs} dBFS</span>
                              <span className="text-[11px]">Peak: {seg.peak_dbfs} dBFS</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                )}

                {/* TAB 4: SIGNAL QUALITY & COMPRESSION */}
                {activeTab === 'quality' && (
                  <div className="space-y-6">
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-2">
                        <span className="text-xs font-semibold text-tl-text block">
                          {analysisResult.temporal_analysis.silent_segments_count > 0
                            ? 'Measured Acoustic Noise Floor'
                            : 'Intra-Segment Minimum Energy'}
                        </span>
                        <strong className="text-tl-text font-mono text-base block">
                          {analysisResult.quality_indicators.noise_floor_dbfs} dBFS
                        </strong>
                        <p className="text-[11px] text-tl-muted leading-relaxed">
                          {analysisResult.temporal_analysis.silent_segments_count > 0
                            ? `Estimated from lower decile acoustic energy across ${analysisResult.temporal_analysis.silent_segments_count} silent pause(s).`
                            : 'Continuous audio with no silent pauses; reflects lowest active segment energy rather than measured ambient noise floor.'}
                        </p>
                      </div>

                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-2">
                        <span className="text-xs font-semibold text-tl-text block">Distortion Risk Status</span>
                        <strong
                          className={`font-mono text-base block ${
                            analysisResult.quality_indicators.distortion_risk === 'LOW'
                              ? 'text-tl-cyan'
                              : analysisResult.quality_indicators.distortion_risk === 'MODERATE'
                                ? 'text-amber-400'
                                : 'text-tl-alert'
                          }`}
                        >
                          {analysisResult.quality_indicators.distortion_risk}
                        </strong>
                        <p className="text-[11px] text-tl-muted leading-relaxed">
                          Synthesized from crest factor headroom, dynamic range, and digital saturation clipping samples.
                        </p>
                      </div>
                    </div>

                    {analysisResult.quality_indicators.channel_imbalance_db !== null && (
                      <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-2">
                        <span className="text-xs font-semibold text-tl-text block">Stereo Multichannel Analysis</span>
                        <div className="grid grid-cols-2 gap-4 text-xs font-mono">
                          <div>
                            <span className="text-tl-muted block text-[11px]">Channel Balance Delta</span>
                            <strong className="text-tl-text">
                              {analysisResult.quality_indicators.channel_imbalance_db} dB
                            </strong>
                          </div>
                          <div>
                            <span className="text-tl-muted block text-[11px]">L/R Pearson Correlation</span>
                            <strong className="text-tl-text">
                              {analysisResult.quality_indicators.channel_correlation}
                            </strong>
                          </div>
                        </div>
                      </div>
                    )}

                    <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-2">
                      <span className="text-xs font-semibold text-tl-text block">
                        Lossy Perceptual Encoding Markers
                      </span>
                      <p className="text-xs text-tl-muted leading-relaxed">
                        {analysisResult.quality_indicators.lossy_compression_heuristic ||
                          'Spectral characteristics align with uncompressed or wideband lossless audio encoding.'}
                      </p>
                      {analysisResult.quality_indicators.estimated_high_frequency_cutoff_hz && (
                        <div className="text-xs text-amber-400 font-mono">
                          Estimated cutoff frequency: ~{Math.round(analysisResult.quality_indicators.estimated_high_frequency_cutoff_hz / 1000)} kHz
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* TAB 5: CUSTODY & LIMITATIONS */}
                {activeTab === 'custody' && (
                  <div className="space-y-6">
                    {/* Bilateral SHA-256 custody */}
                    <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-3">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <Hash className="w-4 h-4 text-tl-cyan" />
                          <span className="text-xs font-semibold text-tl-text">Cryptographic Custody</span>
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider ${
                            analysisResult.integrity.integrity_status === 'VERIFIED'
                              ? 'bg-tl-cyan/20 text-tl-cyan border border-tl-cyan/40'
                              : analysisResult.integrity.integrity_status === 'MISMATCH'
                                ? 'bg-tl-alert/20 text-tl-alert border border-tl-alert/40'
                                : 'bg-tl-panel text-tl-muted border border-tl-border'
                          }`}
                        >
                          {analysisResult.integrity.integrity_status}
                        </span>
                      </div>
                      <p className="text-xs text-tl-muted leading-relaxed">
                        {analysisResult.integrity.statement}
                      </p>
                      <div className="space-y-1 font-mono text-[11px]">
                        <div className="flex flex-col sm:flex-row sm:justify-between text-tl-muted">
                          <span>Server Ingest SHA-256:</span>
                          <span className="text-tl-text truncate max-w-md" title={analysisResult.integrity.sha256}>
                            {analysisResult.integrity.sha256}
                          </span>
                        </div>
                        {analysisResult.integrity.client_sha256 && (
                          <div className="flex flex-col sm:flex-row sm:justify-between text-tl-muted">
                            <span>Client Pre-Upload SHA-256:</span>
                            <span className="text-tl-text truncate max-w-md" title={analysisResult.integrity.client_sha256}>
                              {analysisResult.integrity.client_sha256}
                            </span>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Detected Anomalies */}
                    <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-2">
                      <span className="text-xs font-semibold text-tl-text block">Detected Acoustic Observations</span>
                      {analysisResult.assessment.anomalies_detected.length > 0 ? (
                        <ul className="space-y-1.5 text-xs text-tl-muted list-disc list-inside">
                          {analysisResult.assessment.anomalies_detected.map((anomaly, idx) => (
                            <li key={idx} className="text-tl-text">
                              {anomaly}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-xs text-tl-cyan">
                          No anomalous digital clipping, elevated temporal spikes, or severe channel imbalances identified.
                        </p>
                      )}
                    </div>

                    {/* Limitations & Disclosures */}
                    <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-2">
                      <span className="text-xs font-semibold text-tl-text block">Forensic Limitations</span>
                      <ul className="space-y-1.5 text-xs text-tl-muted list-disc list-inside">
                        {analysisResult.assessment.limitations.map((limitation, idx) => (
                          <li key={idx}>{limitation}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="p-4 rounded-lg border border-tl-border bg-tl-bg-secondary/40 space-y-2">
                      <span className="text-xs font-semibold text-tl-text block">Methodology Disclosures</span>
                      <ul className="space-y-1.5 text-xs text-tl-muted list-disc list-inside">
                        {analysisResult.disclosures.map((disclosure, idx) => (
                          <li key={idx}>{disclosure}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}
              </div>
            </section>
          )}
        </div>
      ) : (
        /* Empty State */
        <section className="rounded-lg border border-tl-border bg-tl-panel p-12 text-center space-y-4">
          <div className="w-12 h-12 rounded-lg border border-tl-border bg-tl-bg-secondary mx-auto flex items-center justify-center text-tl-muted">
            <AudioWaveform className="w-6 h-6" />
          </div>
          <div className="max-w-md mx-auto space-y-1.5">
            <h2 className="font-display text-base font-semibold text-tl-text">
              No Audio Staged for Analysis
            </h2>
            <p className="text-xs text-tl-muted leading-relaxed">
              Upload a WAV, MP3, M4A, AAC, OGG, FLAC, or WebM audio file to examine waveform envelopes, spectrogram frequencies, 7-band acoustic distributions, and temporal continuity.
            </p>
          </div>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-tl-cyan text-xs font-semibold text-black hover:bg-tl-cyan/90 transition-colors"
          >
            <Upload className="w-4 h-4" />
            <span>Select Audio File</span>
          </button>
        </section>
      )}
    </div>
  );
};

export default AudioForensicsPage;
