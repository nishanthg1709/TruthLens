import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Clock,
  FileText,
  Globe,
  Hash,
  Info,
  Layers,
  MapPin,
  Plus,
  RefreshCw,
  RotateCcw,
  ScanSearch,
  ShieldAlert,
  ShieldCheck,
  Type,
  Upload,
  User,
} from 'lucide-react';
import { NoticeCallout, StatusLabel } from '../components/ui/ForensicPrimitives';
import { useAuth } from '../context/AuthContext';
import { useForensic } from '../context/ForensicContext';
import {
  submitTextForForensicAnalysis,
  TEXT_LIMITS,
  validateTextFileClient,
} from '../services/textAnalysisService';
import { TextForensicResult } from '../types/forensics';
import {
  calculateSha256,
  calculateTextSha256,
  formatFileSize,
  generateId,
} from '../utils/cryptoAndValidation';

interface ContextStatement {
  id: string;
  bucket:
    | 'Observed Facts'
    | 'Claims'
    | 'Context Provided by User'
    | 'Possible Inconsistencies'
    | 'Unverified Statements';
  text: string;
  timestampRef?: string;
  sourceRef?: string;
}

const DEMO_TEXT_A =
  'On November 18, 2026 at 17:48, Tram Line 7 halted indefinitely at North Transit Plaza due to a structural power outage. Station officials evacuated all platforms and suspended commuter services until midnight.';

const DEMO_TEXT_B =
  'On November 18, 2026 between 17:46 and 17:55, Tram Line 7 experienced a 9-minute signal delay at Central Transit Plaza. Commuter boarding continued normally across all platforms with no evacuation ordered.';

const DEMO_STATEMENTS: ContextStatement[] = [
  {
    id: 'ST-1',
    bucket: 'Observed Facts',
    text: 'Photograph DEMO-EV-001 shows pedestrians walking normally across damp plaza paving with Tram 7 illuminated at the platform.',
    timestampRef: '17:48 local',
    sourceRef: 'DEMO-EV-001',
  },
  {
    id: 'ST-2',
    bucket: 'Claims',
    text: 'Social post claims an indefinite power outage and complete platform evacuation.',
    timestampRef: '18:05 UTC',
    sourceRef: 'Text A (Social Post)',
  },
  {
    id: 'ST-3',
    bucket: 'Possible Inconsistencies',
    text: 'Location name differs ("North Transit Plaza" vs "Central Transit Plaza") and evacuation claim conflicts with visible platform activity.',
    sourceRef: 'Text A vs Text B',
  },
  {
    id: 'ST-4',
    bucket: 'Unverified Statements',
    text: 'Duration of the reported 9-minute signal delay has not yet been independently corroborated by dispatch logs.',
    sourceRef: 'Text B (Bulletin)',
  },
];

interface DiffToken {
  word: string;
  status: 'same' | 'added' | 'removed';
}

function computeWordDiff(a: string, b: string): { left: DiffToken[]; right: DiffToken[] } {
  const wordsA = a.trim() ? a.trim().split(/\s+/) : [];
  const wordsB = b.trim() ? b.trim().split(/\s+/) : [];
  const setA = new Set(wordsA.map((w) => w.toLowerCase().replace(/[.,!?;:"]/g, '')));
  const setB = new Set(wordsB.map((w) => w.toLowerCase().replace(/[.,!?;:"]/g, '')));

  const left: DiffToken[] = wordsA.map((word) => {
    const clean = word.toLowerCase().replace(/[.,!?;:"]/g, '');
    return { word, status: setB.has(clean) ? 'same' : 'removed' };
  });

  const right: DiffToken[] = wordsB.map((word) => {
    const clean = word.toLowerCase().replace(/[.,!?;:"]/g, '');
    return { word, status: setA.has(clean) ? 'same' : 'added' };
  });

  return { left, right };
}

function extractEntities(text: string) {
  const dates = Array.from(
    new Set(
      text.match(
        /\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:,\s*\d{4})?|\b\d{1,2}:\d{2}\b|\b\d{4}-\d{2}-\d{2}\b/gi
      ) || []
    )
  );
  const capitalized = Array.from(
    new Set(text.match(/\b[A-Z][a-z]+(?:\s+[A-Z][a-z0-9]+)+\b/g) || [])
  );
  return { dates, capitalized };
}

export const TextAnalysisPage: React.FC = () => {
  const {
    demoMode,
    settings,
    pushToast,
    backendHealth,
    evidence,
    selectedEvidenceId,
    activeInvestigationId,
    addEvidenceItem,
    attachTextResult,
  } = useForensic();
  const { getIdToken } = useAuth();

  const txtFileInputRef = useRef<HTMLInputElement | null>(null);
  const compareFileInputRef = useRef<HTMLInputElement | null>(null);

  // Top-level section switcher: Forensic Analysis vs Side-by-Side Comparison
  const [workspaceView, setWorkspaceView] = useState<'forensic' | 'comparison'>('forensic');

  // Forensic input state
  const [inputMode, setInputMode] = useState<'paste' | 'upload'>('paste');
  const [pastedText, setPastedText] = useState('');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [filePreviewText, setFilePreviewText] = useState<string>('');
  const [sourceLabel, setSourceLabel] = useState('');
  const [claimedTimestamp, setClaimedTimestamp] = useState('');
  const [claimedContext, setClaimedContext] = useState('');
  const [clientSha256, setClientSha256] = useState<string | null>(null);

  // Forensic analysis execution & result state
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [analysisResult, setAnalysisResult] = useState<TextForensicResult | null>(null);
  const [attachedEvidenceId, setAttachedEvidenceId] = useState<string | null>(null);
  const [resultTab, setResultTab] = useState<
    'statistics' | 'unicode' | 'patterns' | 'provenance' | 'methodology'
  >('statistics');

  // Load selected text evidence from workspace if applicable
  useEffect(() => {
    if (!selectedEvidenceId) return;
    const target = evidence.find((e) => e.id === selectedEvidenceId && e.mediaType === 'text');
    if (!target) return;
    if (target.textContent && !pastedText && !selectedFile) {
      setInputMode('paste');
      setPastedText(target.textContent);
      setSourceLabel(target.fileName);
    }
    if (target.textAnalysis) {
      setAnalysisResult(target.textAnalysis);
      setAttachedEvidenceId(target.id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedEvidenceId]);

  // Compute client SHA-256 lazily when pasted text or selected file changes
  useEffect(() => {
    let cancelled = false;
    if (inputMode === 'upload' && selectedFile) {
      void calculateSha256(selectedFile).then((digest) => {
        if (!cancelled) setClientSha256(digest);
      });
    } else if (inputMode === 'paste' && pastedText) {
      void calculateTextSha256(pastedText).then((digest) => {
        if (!cancelled) setClientSha256(digest);
      });
    } else {
      setClientSha256(null);
    }
    return () => {
      cancelled = true;
    };
  }, [inputMode, selectedFile, pastedText]);

  const handleSelectTxtFile = async (file: File) => {
    setAnalysisError(null);
    const clientErr = validateTextFileClient(file);
    if (clientErr) {
      setSelectedFile(null);
      setFilePreviewText('');
      setAnalysisError(clientErr);
      pushToast({ title: 'Invalid Text File', description: clientErr, tone: 'alert' });
      return;
    }

    setSelectedFile(file);
    setInputMode('upload');
    setAnalysisResult(null);
    setAttachedEvidenceId(null);
    if (!sourceLabel.trim()) {
      setSourceLabel(file.name);
    }
    try {
      const preview = await file.text();
      setFilePreviewText(preview.slice(0, 4000));
    } catch {
      setFilePreviewText('');
    }
  };

  const handleRunForensicAnalysis = async () => {
    setAnalysisError(null);

    if (inputMode === 'upload') {
      if (!selectedFile) {
        setAnalysisError('Select a UTF-8 .txt file before running analysis.');
        return;
      }
      const err = validateTextFileClient(selectedFile);
      if (err) {
        setAnalysisError(err);
        return;
      }
    } else {
      if (!pastedText.trim()) {
        setAnalysisError('Enter or paste plain text before running analysis.');
        return;
      }
      if (pastedText.length > TEXT_LIMITS.MAX_CHARACTERS) {
        setAnalysisError(
          `Text length (${pastedText.length.toLocaleString()}) exceeds the ${TEXT_LIMITS.MAX_CHARACTERS.toLocaleString()} character limit.`
        );
        return;
      }
    }

    setIsAnalyzing(true);
    try {
      const result = await submitTextForForensicAnalysis(
        {
          file: inputMode === 'upload' ? selectedFile : undefined,
          text: inputMode === 'paste' ? pastedText : undefined,
          clientSha256,
          sourceLabel,
          claimedTimestamp,
          claimedContext,
        },
        settings.apiBaseUrl,
        getIdToken
      );

      setAnalysisResult(result);
      setResultTab('statistics');

      // Attach completed text analysis to ForensicContext
      const origHash = result.provenance.original_bytes_sha256;
      const derivedName =
        inputMode === 'upload' && selectedFile
          ? selectedFile.name
          : sourceLabel.trim()
            ? `${sourceLabel.trim().slice(0, 40)}.txt`
            : `context_note_${result.analysis_id}.txt`;

      let targetEv = evidence.find(
        (e) =>
          e.mediaType === 'text' &&
          !e.isDemoData &&
          (e.id === selectedEvidenceId || e.sha256 === origHash)
      );

      if (targetEv) {
        attachTextResult(targetEv.id, result);
        setAttachedEvidenceId(targetEv.id);
      } else {
        const newEvId = generateId('EV-TXT');
        const textSnapshot =
          inputMode === 'upload'
            ? filePreviewText
            : pastedText.slice(0, TEXT_LIMITS.MAX_CHARACTERS);

        addEvidenceItem(
          {
            id: newEvId,
            investigationId: activeInvestigationId,
            fileName: derivedName,
            mediaType: 'text',
            mimeType: 'text/plain',
            fileSizeBytes: result.provenance.original_byte_length,
            uploadedAt: new Date().toISOString(),
            sha256: origHash,
            hashOrigin: 'server_sha256',
            textContent: textSnapshot,
            textAnalysis: result,
            analysisStatus:
              result.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed',
            notes: [],
            custodyLog: [
              {
                id: generateId('COC'),
                timestamp: result.provenance.server_processing_metadata.processed_at_utc,
                action:
                  inputMode === 'upload'
                    ? 'Uploaded TXT file and completed forensic analysis'
                    : 'Submitted pasted text note and completed forensic analysis',
                actor: 'investigator',
                origin: 'forensic_backend',
                details: `Analysis ID ${result.analysis_id} — ${result.statistics.character_count} chars, ${result.statistics.word_count} words.`,
              },
            ],
          },
          inputMode === 'upload' && selectedFile ? selectedFile : undefined
        );
        attachTextResult(newEvId, result);
        setAttachedEvidenceId(newEvId);
      }

      pushToast({
        title: 'Text Forensic Analysis Complete',
        description: `Evaluated ${result.statistics.word_count.toLocaleString()} words (${result.assessment.status}) and attached to workspace.`,
        tone: result.assessment.status === 'REQUIRES_REVIEW' ? 'caution' : 'success',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Text forensic analysis failed.';
      setAnalysisError(msg);
      pushToast({ title: 'Text Analysis Failed', description: msg, tone: 'alert' });
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleResetForensic = () => {
    setPastedText('');
    setSelectedFile(null);
    setFilePreviewText('');
    setSourceLabel('');
    setClaimedTimestamp('');
    setClaimedContext('');
    setClientSha256(null);
    setAnalysisError(null);
    setAnalysisResult(null);
    setAttachedEvidenceId(null);
  };

  // Existing Side-by-Side Comparison & Investigator Claims State (preserved)
  const [textA, setTextA] = useState(demoMode ? DEMO_TEXT_A : '');
  const [textB, setTextB] = useState(demoMode ? DEMO_TEXT_B : '');
  const [sourceLabelA, setSourceLabelA] = useState(
    demoMode ? 'DEMO Source A (Sample Caption)' : 'Source Text A (Claim / Caption / OCR)'
  );
  const [sourceLabelB, setSourceLabelB] = useState(
    demoMode
      ? 'DEMO Source B (Sample Transit Log)'
      : 'Source Text B (Transcript / Reference Record)'
  );
  const [statements, setStatements] = useState<ContextStatement[]>(
    demoMode ? DEMO_STATEMENTS : []
  );
  const [usingDemoSample, setUsingDemoSample] = useState(demoMode);
  const [newBucket, setNewBucket] = useState<ContextStatement['bucket']>('Claims');
  const [newText, setNewText] = useState('');
  const [newSourceRef, setNewSourceRef] = useState('');

  useEffect(() => {
    if (demoMode) {
      setTextA(DEMO_TEXT_A);
      setTextB(DEMO_TEXT_B);
      setSourceLabelA('DEMO Source A (Sample Caption)');
      setSourceLabelB('DEMO Source B (Sample Transit Log)');
      setStatements(DEMO_STATEMENTS);
      setUsingDemoSample(true);
    } else if (usingDemoSample) {
      setTextA('');
      setTextB('');
      setSourceLabelA('Source Text A (Claim / Caption / OCR)');
      setSourceLabelB('Source Text B (Transcript / Reference Record)');
      setStatements([]);
      setUsingDemoSample(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [demoMode]);

  const diff = useMemo(() => computeWordDiff(textA, textB), [textA, textB]);
  const entitiesA = useMemo(() => extractEntities(textA), [textA]);
  const entitiesB = useMemo(() => extractEntities(textB), [textB]);

  const handleUploadCompareText = async (file: File) => {
    const content = await file.text();
    setTextA(content);
    setSourceLabelA(file.name);
    setUsingDemoSample(false);
  };

  const handleClearCompare = () => {
    setTextA('');
    setTextB('');
    setSourceLabelA('Source Text A (Claim / Caption / OCR)');
    setSourceLabelB('Source Text B (Transcript / Reference Record)');
    setStatements([]);
    setUsingDemoSample(false);
  };

  const handleAddStatement = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newText.trim()) return;
    setStatements((prev) => [
      {
        id: generateId('ST'),
        bucket: newBucket,
        text: newText.trim(),
        sourceRef: newSourceRef.trim() || 'Investigator entry',
      },
      ...prev,
    ]);
    setNewText('');
    setNewSourceRef('');
  };

  const buckets: ContextStatement['bucket'][] = [
    'Observed Facts',
    'Claims',
    'Context Provided by User',
    'Possible Inconsistencies',
    'Unverified Statements',
  ];

  const isBackendReady = backendHealth.status === 'connected';
  const pasteCharCount = pastedText.length;
  const pasteOverCharLimit = pasteCharCount > TEXT_LIMITS.MAX_CHARACTERS;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 border-b border-tl-border pb-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-display text-2xl font-bold tracking-tight text-tl-text">
              Text &amp; Context Notes Forensics
            </h1>
            <span className="inline-flex items-center px-2 py-0.5 rounded border border-tl-border bg-tl-panel">
              <StatusLabel status={isBackendReady ? 'Operational' : 'Local Tool'} />
            </span>
          </div>
          <p className="text-sm text-tl-muted max-w-3xl">
            Deterministic inspection of UTF-8 plain text and context notes: original-byte vs. normalized SHA-256 hashing, invisible Unicode and BiDi controls, formatting anomalies, and unverified timestamp/URL extraction.
          </p>
        </div>

        {/* Mode Switcher */}
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setWorkspaceView('forensic')}
            className={`px-3 py-1.5 rounded-md text-xs font-medium border transition-colors ${
              workspaceView === 'forensic'
                ? 'border-tl-cyan bg-tl-cyan/15 text-tl-cyan'
                : 'border-tl-border bg-tl-panel text-tl-muted hover:text-tl-text'
            }`}
          >
            Forensic Text Analysis
          </button>
          <button
            type="button"
            onClick={() => setWorkspaceView('comparison')}
            className={`px-3 py-1.5 rounded-md text-xs font-medium border transition-colors ${
              workspaceView === 'comparison'
                ? 'border-tl-cyan bg-tl-cyan/15 text-tl-cyan'
                : 'border-tl-border bg-tl-panel text-tl-muted hover:text-tl-text'
            }`}
          >
            Side-by-Side Diff &amp; Notes
          </button>
        </div>
      </div>

      {workspaceView === 'forensic' ? (
        <div className="space-y-5">
          <NoticeCallout tone="info" title="Deterministic Inert Text Analysis — No Authorship or AI Claims">
            TruthLens inspects plain UTF-8 bytes strictly as inert text without executing HTML, scripts, or embedded instructions, and without performing external URL requests. Findings report encoding, structural, and Unicode observations only — never proof of authorship, truthfulness, deception, or AI generation.
          </NoticeCallout>

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
            {/* LEFT PANEL: Input & Metadata Claims */}
            <section className="xl:col-span-5 rounded-lg border border-tl-border bg-tl-panel p-5 space-y-4">
              <div className="flex items-center justify-between border-b border-tl-border pb-3">
                <div className="flex items-center gap-2">
                  <Type className="w-4 h-4 text-tl-cyan" />
                  <h2 className="font-display text-sm font-semibold text-tl-text">
                    1. Text Evidence Input
                  </h2>
                </div>
                <div className="flex items-center gap-1 rounded border border-tl-border bg-tl-bg-secondary p-0.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => {
                      setInputMode('paste');
                      setAnalysisError(null);
                    }}
                    className={`px-2.5 py-1 rounded transition-colors ${
                      inputMode === 'paste'
                        ? 'bg-tl-cyan/20 text-tl-cyan font-medium'
                        : 'text-tl-muted hover:text-tl-text'
                    }`}
                  >
                    Paste Text
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setInputMode('upload');
                      setAnalysisError(null);
                    }}
                    className={`px-2.5 py-1 rounded transition-colors ${
                      inputMode === 'upload'
                        ? 'bg-tl-cyan/20 text-tl-cyan font-medium'
                        : 'text-tl-muted hover:text-tl-text'
                    }`}
                  >
                    TXT File Upload
                  </button>
                </div>
              </div>

              {inputMode === 'paste' ? (
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-[11px] text-tl-muted">
                    <span>UTF-8 Plain Text (max {TEXT_LIMITS.MAX_CHARACTERS.toLocaleString()} chars)</span>
                    <span className={`font-mono ${pasteOverCharLimit ? 'text-tl-alert font-semibold' : ''}`}>
                      {pasteCharCount.toLocaleString()} / {TEXT_LIMITS.MAX_CHARACTERS.toLocaleString()}
                    </span>
                  </div>
                  <textarea
                    rows={8}
                    value={pastedText}
                    onChange={(e) => {
                      setPastedText(e.target.value);
                      setAnalysisError(null);
                    }}
                    placeholder="Paste plain text, social caption, transcript, or investigator context note for deterministic inspection..."
                    className="w-full rounded-md border border-tl-border bg-tl-bg-secondary p-3 text-xs font-mono text-tl-text placeholder:text-tl-muted focus:border-tl-cyan outline-none leading-relaxed"
                  />
                </div>
              ) : (
                <div className="space-y-3">
                  <input
                    ref={txtFileInputRef}
                    type="file"
                    accept=".txt,text/plain"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handleSelectTxtFile(f);
                      e.target.value = '';
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => txtFileInputRef.current?.click()}
                    className="w-full rounded-lg border border-dashed border-tl-border hover:border-tl-cyan bg-tl-bg-secondary/60 p-6 flex flex-col items-center justify-center text-center gap-2 transition-colors"
                  >
                    <Upload className="w-6 h-6 text-tl-cyan" />
                    <div className="text-xs font-medium text-tl-text">
                      {selectedFile ? selectedFile.name : 'Click to choose a UTF-8 .txt file'}
                    </div>
                    <div className="text-[11px] text-tl-muted">
                      Accepted: .txt (UTF-8 / UTF-8 BOM) · Max {TEXT_LIMITS.MAX_FILE_MB} MB · Max {TEXT_LIMITS.MAX_CHARACTERS.toLocaleString()} extracted chars
                    </div>
                  </button>

                  {selectedFile && (
                    <div className="rounded border border-tl-border bg-tl-bg-secondary p-3 text-xs space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-tl-cyan truncate">{selectedFile.name}</span>
                        <span className="font-mono text-[11px] text-tl-muted">
                          {formatFileSize(selectedFile.size)}
                        </span>
                      </div>
                      {filePreviewText && (
                        <pre className="max-h-28 overflow-y-auto rounded bg-[#07080A] border border-tl-border/70 p-2 text-[11px] font-mono text-tl-muted whitespace-pre-wrap break-words">
                          {filePreviewText}
                        </pre>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* Unverified User-Supplied Context Metadata */}
              <div className="rounded-md border border-tl-border bg-tl-bg-secondary/50 p-3.5 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-tl-text">
                    User-Supplied Context Metadata (Optional)
                  </span>
                  <span className="px-1.5 py-0.5 rounded bg-tl-caution/15 text-tl-caution border border-tl-caution/30 text-[10px] font-mono">
                    UNVERIFIED CLAIM
                  </span>
                </div>
                <p className="text-[11px] text-tl-muted leading-snug">
                  Metadata entered here is recorded strictly as an unverified user claim, never as authenticated provenance.
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <input
                    type="text"
                    value={sourceLabel}
                    onChange={(e) => setSourceLabel(e.target.value)}
                    placeholder="Claimed source label (e.g., Witness Note)"
                    aria-label="Claimed source label"
                    className="rounded border border-tl-border bg-tl-panel px-2.5 py-1.5 text-xs text-tl-text placeholder:text-tl-muted outline-none focus:border-tl-cyan"
                  />
                  <input
                    type="text"
                    value={claimedTimestamp}
                    onChange={(e) => setClaimedTimestamp(e.target.value)}
                    placeholder="Claimed timestamp (e.g., 2026-11-18T17:48Z)"
                    aria-label="Claimed timestamp"
                    className="rounded border border-tl-border bg-tl-panel px-2.5 py-1.5 text-xs text-tl-text placeholder:text-tl-muted outline-none focus:border-tl-cyan"
                  />
                </div>
                <input
                  type="text"
                  value={claimedContext}
                  onChange={(e) => setClaimedContext(e.target.value)}
                  placeholder="Optional collection context note..."
                  aria-label="Optional collection context note"
                  className="w-full rounded border border-tl-border bg-tl-panel px-2.5 py-1.5 text-xs text-tl-text placeholder:text-tl-muted outline-none focus:border-tl-cyan"
                />
              </div>

              {clientSha256 && (
                <div className="rounded border border-tl-border bg-[#07080A] px-3 py-2 text-[11px] font-mono flex items-center justify-between gap-2">
                  <span className="text-tl-muted shrink-0">Pre-upload SHA-256:</span>
                  <span className="text-tl-cyan truncate" title={clientSha256}>
                    {clientSha256}
                  </span>
                </div>
              )}

              {analysisError && (
                <NoticeCallout tone="alert" title="Validation / Analysis Error">
                  {analysisError}
                </NoticeCallout>
              )}

              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  disabled={isAnalyzing}
                  onClick={() => void handleRunForensicAnalysis()}
                  className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-tl-cyan text-[#07080A] text-xs font-semibold hover:bg-tl-cyan/90 disabled:opacity-50 transition-colors"
                >
                  {isAnalyzing ? (
                    <>
                      <RefreshCw className="w-4 h-4 animate-spin" />
                      <span>Analyzing Text...</span>
                    </>
                  ) : (
                    <>
                      <ScanSearch className="w-4 h-4" />
                      <span>Analyze Text &amp; Attach Evidence</span>
                    </>
                  )}
                </button>
                {(pastedText || selectedFile || analysisResult) && (
                  <button
                    type="button"
                    onClick={handleResetForensic}
                    className="inline-flex items-center gap-1.5 px-3 py-2.5 rounded-md border border-tl-border bg-tl-bg-secondary text-xs text-tl-muted hover:text-tl-text"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    <span>Clear</span>
                  </button>
                )}
              </div>

              {attachedEvidenceId && (
                <div className="rounded border border-tl-success/30 bg-tl-success/10 px-3 py-2 text-xs flex items-center justify-between gap-2">
                  <span className="text-tl-success flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                    <span>Attached to Workspace Evidence:</span>
                  </span>
                  <span className="font-mono text-tl-text font-semibold">{attachedEvidenceId}</span>
                </div>
              )}
            </section>

            {/* RIGHT PANEL: Analysis Output */}
            <section className="xl:col-span-7 space-y-4">
              {!analysisResult ? (
                <div className="rounded-lg border border-tl-border bg-tl-panel p-12 flex flex-col items-center justify-center text-center space-y-3">
                  <FileText className="w-10 h-10 text-tl-muted/60" />
                  <h3 className="font-display text-base font-semibold text-tl-text">
                    Ready for Text &amp; Context Inspection
                  </h3>
                  <p className="text-xs text-tl-muted max-w-md leading-relaxed">
                    Paste UTF-8 text or upload a .txt file (up to 2 MB / 100,000 characters) to inspect cryptographic digests, invisible Unicode controls, formatting patterns, textual timestamps, and passive URL extraction.
                  </p>
                </div>
              ) : (
                <div className="space-y-4">
                  {/* Assessment Summary Banner */}
                  <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        {analysisResult.assessment.status === 'REQUIRES_REVIEW' ? (
                          <ShieldAlert className="w-5 h-5 text-tl-caution" />
                        ) : (
                          <ShieldCheck className="w-5 h-5 text-tl-success" />
                        )}
                        <h3 className="font-display text-sm font-semibold text-tl-text">
                          Assessment: {analysisResult.assessment.status}
                        </h3>
                      </div>
                      <span className="font-mono text-[11px] text-tl-muted">
                        ID: {analysisResult.analysis_id} · {analysisResult.provenance.server_processing_metadata.processing_duration_ms} ms
                      </span>
                    </div>
                    <p className="text-xs text-tl-text leading-relaxed">
                      {analysisResult.assessment.summary}
                    </p>
                    {analysisResult.assessment.review_triggers.length > 0 && (
                      <div className="rounded border border-tl-caution/30 bg-tl-caution/10 p-3 space-y-1">
                        <div className="text-[11px] font-semibold text-tl-caution flex items-center gap-1.5">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          <span>Investigator Review Triggers</span>
                        </div>
                        <ul className="list-disc pl-4 text-xs text-tl-text space-y-0.5">
                          {analysisResult.assessment.review_triggers.map((t, idx) => (
                            <li key={idx}>{t}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>

                  {/* Result Tabs */}
                  <div className="flex flex-wrap gap-1.5 border-b border-tl-border pb-2">
                    {[
                      { id: 'statistics', label: 'Text Statistics & Scripts' },
                      { id: 'unicode', label: `Unicode & Formatting (${analysisResult.unicode_analysis.total_suspicious_findings})` },
                      { id: 'patterns', label: `Timestamps & URLs (${analysisResult.timestamp_extraction.total_matches + analysisResult.url_domain_extraction.total_matches})` },
                      { id: 'provenance', label: 'Hashing & Provenance' },
                      { id: 'methodology', label: 'Methodology & Limits' },
                    ].map((tab) => (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setResultTab(tab.id as typeof resultTab)}
                        className={`px-3 py-1.5 rounded text-xs font-medium transition-colors ${
                          resultTab === tab.id
                            ? 'bg-tl-cyan/15 text-tl-cyan border border-tl-cyan/40'
                            : 'bg-tl-panel text-tl-muted border border-tl-border hover:text-tl-text'
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>

                  {/* Tab 1: Statistics & Scripts */}
                  {resultTab === 'statistics' && (
                    <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-4">
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                        {[
                          { label: 'Characters', value: analysisResult.statistics.character_count.toLocaleString() },
                          { label: 'Words', value: analysisResult.statistics.word_count.toLocaleString() },
                          { label: 'Sentences', value: analysisResult.statistics.sentence_count.toLocaleString() },
                          { label: 'Paragraphs', value: analysisResult.statistics.paragraph_count.toLocaleString() },
                          { label: 'Lines', value: analysisResult.statistics.line_count.toLocaleString() },
                          { label: 'Unique Words', value: analysisResult.statistics.unique_word_count.toLocaleString() },
                          { label: 'Avg Word Len', value: `${analysisResult.statistics.average_word_length}` },
                          { label: 'Lexical TTR', value: `${analysisResult.statistics.lexical_diversity_ttr}` },
                        ].map((stat) => (
                          <div
                            key={stat.label}
                            className="rounded border border-tl-border bg-tl-bg-secondary/60 p-3"
                          >
                            <div className="text-[11px] text-tl-muted">{stat.label}</div>
                            <div className="font-mono text-base font-semibold text-tl-text mt-0.5">
                              {stat.value}
                            </div>
                          </div>
                        ))}
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-tl-border">
                        <div className="space-y-2">
                          <h4 className="text-xs font-semibold text-tl-text">
                            Unicode Script Distribution
                          </h4>
                          {analysisResult.unicode_analysis.script_distribution.length === 0 ? (
                            <p className="text-xs text-tl-muted">No alphabetic script codepoints present.</p>
                          ) : (
                            <div className="space-y-1.5">
                              {analysisResult.unicode_analysis.script_distribution.map((s) => (
                                <div key={s.script} className="text-xs space-y-0.5">
                                  <div className="flex justify-between font-mono">
                                    <span className="text-tl-text">{s.script}</span>
                                    <span className="text-tl-muted">
                                      {s.character_count} ({s.percentage}%)
                                    </span>
                                  </div>
                                  <div className="h-1.5 rounded bg-tl-bg-secondary overflow-hidden">
                                    <div
                                      className="h-full bg-tl-cyan"
                                      style={{ width: `${Math.min(100, s.percentage)}%` }}
                                    />
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>

                        <div className="rounded border border-tl-border bg-tl-bg-secondary/40 p-3 space-y-1.5">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-semibold text-tl-text">
                              Language Identification
                            </span>
                            <span className="px-2 py-0.5 rounded bg-tl-panel border border-tl-border text-[10px] font-mono text-tl-muted">
                              {analysisResult.language_identification.status}
                            </span>
                          </div>
                          <p className="text-xs text-tl-muted leading-relaxed">
                            {analysisResult.language_identification.reason}
                          </p>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Tab 2: Unicode & Formatting */}
                  {resultTab === 'unicode' && (
                    <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-4">
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                        <div className="rounded border border-tl-border bg-tl-bg-secondary p-2.5">
                          <div className="text-tl-muted">NFC Status</div>
                          <div className="font-mono font-semibold text-tl-text mt-0.5">
                            {analysisResult.unicode_analysis.is_nfc_normalized ? 'Canonical NFC' : `Non-NFC (Δ ${analysisResult.unicode_analysis.nfc_delta_chars})`}
                          </div>
                        </div>
                        <div className="rounded border border-tl-border bg-tl-bg-secondary p-2.5">
                          <div className="text-tl-muted">Invisible / Format</div>
                          <div className="font-mono font-semibold text-tl-text mt-0.5">
                            {analysisResult.unicode_analysis.invisible_char_count}
                          </div>
                        </div>
                        <div className="rounded border border-tl-border bg-tl-bg-secondary p-2.5">
                          <div className="text-tl-muted">BiDi Controls</div>
                          <div className="font-mono font-semibold text-tl-text mt-0.5">
                            {analysisResult.unicode_analysis.bidi_control_count}
                          </div>
                        </div>
                        <div className="rounded border border-tl-border bg-tl-bg-secondary p-2.5">
                          <div className="text-tl-muted">Mixed-Script Tokens</div>
                          <div className="font-mono font-semibold text-tl-text mt-0.5">
                            {analysisResult.unicode_analysis.mixed_script_token_count}
                          </div>
                        </div>
                      </div>

                      {analysisResult.unicode_analysis.findings.length > 0 && (
                        <div className="space-y-2">
                          <h4 className="text-xs font-semibold text-tl-text">
                            Suspicious / Invisible Unicode Observations
                          </h4>
                          <div className="rounded border border-tl-border overflow-x-auto">
                            <table className="w-full text-left text-[11px] font-mono">
                              <thead className="bg-tl-bg-secondary border-b border-tl-border text-tl-muted">
                                <tr>
                                  <th className="px-2.5 py-2">Category</th>
                                  <th className="px-2.5 py-2">Codepoint</th>
                                  <th className="px-2.5 py-2">Offset</th>
                                  <th className="px-2.5 py-2">Name &amp; Explanation</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-tl-border bg-[#07080A]">
                                {analysisResult.unicode_analysis.findings.map((f, idx) => (
                                  <tr key={idx}>
                                    <td className="px-2.5 py-2 text-tl-caution">{f.category}</td>
                                    <td className="px-2.5 py-2 text-tl-cyan">{f.codepoint}</td>
                                    <td className="px-2.5 py-2 text-tl-muted">@{f.offset}</td>
                                    <td className="px-2.5 py-2 font-sans text-tl-text">
                                      <div className="font-medium">{f.unicode_name}</div>
                                      <div className="text-tl-muted text-[10px]">{f.explanation}</div>
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-tl-border text-xs">
                        <div className="space-y-1.5">
                          <h4 className="font-semibold text-tl-text">
                            Control Chars &amp; Whitespace
                          </h4>
                          <div className="font-mono text-[11px] text-tl-muted space-y-1">
                            <div>Line Endings: <span className="text-tl-text">{analysisResult.whitespace_and_controls.line_ending_style}</span></div>
                            <div>Control Chars (Cc): <span className="text-tl-text">{analysisResult.whitespace_and_controls.control_char_count}</span></div>
                            <div>Non-standard Spaces: <span className="text-tl-text">{analysisResult.whitespace_and_controls.non_standard_space_count}</span></div>
                            <div>Trailing WS Lines: <span className="text-tl-text">{analysisResult.whitespace_and_controls.trailing_whitespace_lines}</span></div>
                          </div>
                        </div>

                        <div className="space-y-1.5">
                          <h4 className="font-semibold text-tl-text">
                            Structural &amp; Formatting Consistency
                          </h4>
                          <div className="font-mono text-[11px] text-tl-muted space-y-1">
                            <div>Quote Style: <span className="text-tl-text">{analysisResult.structural_analysis.quote_style}</span></div>
                            <div>Dash Style: <span className="text-tl-text">{analysisResult.structural_analysis.dash_style}</span></div>
                            <div>Duplicate Lines: <span className="text-tl-text">{analysisResult.structural_analysis.duplicate_line_count}</span></div>
                            <div>Repeated Phrases: <span className="text-tl-text">{analysisResult.structural_analysis.repeated_phrases.length}</span></div>
                          </div>
                        </div>
                      </div>

                      {analysisResult.structural_analysis.repeated_phrases.length > 0 && (
                        <div className="pt-2 border-t border-tl-border space-y-1.5">
                          <h4 className="text-xs font-semibold text-tl-text">
                            Repeated Multi-Word Phrases
                          </h4>
                          <div className="flex flex-wrap gap-2">
                            {analysisResult.structural_analysis.repeated_phrases.map((rp, idx) => (
                              <span
                                key={idx}
                                className="px-2 py-1 rounded border border-tl-border bg-tl-bg-secondary text-[11px] font-mono text-tl-text"
                              >
                                &ldquo;{rp.phrase}&rdquo; ({rp.occurrences}×)
                              </span>
                            ))}
                          </div>
                        </div>
                      )}

                      {analysisResult.structural_analysis.markup_or_code_patterns_detected.length > 0 && (
                        <NoticeCallout tone="caution" title="Inert Markup String Detected">
                          {analysisResult.structural_analysis.markup_or_code_patterns_detected.join(' ')}
                        </NoticeCallout>
                      )}
                    </div>
                  )}

                  {/* Tab 3: Timestamps & URLs */}
                  {resultTab === 'patterns' && (
                    <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-4">
                      <div className="space-y-2">
                        <div className="flex items-center justify-between">
                          <h4 className="text-xs font-semibold text-tl-text flex items-center gap-1.5">
                            <Clock className="w-3.5 h-3.5 text-tl-cyan" />
                            <span>Extracted Dates, Times &amp; Timezones</span>
                          </h4>
                          <span className="text-[10px] font-mono text-tl-caution">
                            UNVERIFIED TEXT CLAIMS
                          </span>
                        </div>
                        {analysisResult.timestamp_extraction.matches.length === 0 ? (
                          <p className="text-xs text-tl-muted">No date or time patterns detected in text.</p>
                        ) : (
                          <div className="space-y-1.5">
                            {analysisResult.timestamp_extraction.matches.map((m, idx) => (
                              <div
                                key={idx}
                                className="rounded border border-tl-border bg-tl-bg-secondary/50 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs font-mono"
                              >
                                <span className="text-tl-text font-medium">{m.raw_text}</span>
                                <div className="flex items-center gap-2 text-[10px]">
                                  <span className="text-tl-muted">{m.pattern_type} @{m.offset}</span>
                                  <span className="px-1.5 py-0.5 rounded bg-tl-panel border border-tl-border text-tl-cyan">
                                    {m.timezone_status}
                                  </span>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      <div className="space-y-2 pt-3 border-t border-tl-border">
                        <div className="flex items-center justify-between">
                          <h4 className="text-xs font-semibold text-tl-text flex items-center gap-1.5">
                            <Globe className="w-3.5 h-3.5 text-tl-cyan" />
                            <span>Passively Extracted URLs &amp; Domains</span>
                          </h4>
                          <span className="text-[10px] font-mono text-tl-muted">
                            NO NETWORK REQUESTS PERFORMED
                          </span>
                        </div>
                        {analysisResult.url_domain_extraction.matches.length === 0 ? (
                          <p className="text-xs text-tl-muted">No URLs or domains detected in text.</p>
                        ) : (
                          <div className="space-y-1.5">
                            {analysisResult.url_domain_extraction.matches.map((u, idx) => (
                              <div
                                key={idx}
                                className="rounded border border-tl-border bg-[#07080A] px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs font-mono"
                              >
                                {/* Render strictly as inert text, never as an active clickable href */}
                                <span className="text-tl-cyan break-all">{u.raw_text}</span>
                                <div className="flex items-center gap-2 text-[10px]">
                                  <span className="text-tl-muted">domain: {u.domain}</span>
                                  {u.is_punycode && (
                                    <span className="px-1.5 py-0.5 rounded bg-tl-caution/15 text-tl-caution border border-tl-caution/30">
                                      PUNYCODE
                                    </span>
                                  )}
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  {/* Tab 4: Hashing & Provenance */}
                  {resultTab === 'provenance' && (
                    <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-4 text-xs">
                      <div className="space-y-2">
                        <div className="flex items-center justify-between">
                          <h4 className="font-semibold text-tl-text flex items-center gap-1.5">
                            <Hash className="w-3.5 h-3.5 text-tl-cyan" />
                            <span>Cryptographic Digests &amp; Encoding</span>
                          </h4>
                          <span
                            className={`px-2 py-0.5 rounded font-mono text-[10px] border ${
                              analysisResult.provenance.hash_integrity_status === 'VERIFIED'
                                ? 'bg-tl-success/15 text-tl-success border-tl-success/30'
                                : analysisResult.provenance.hash_integrity_status === 'MISMATCH'
                                  ? 'bg-tl-alert/15 text-tl-alert border-tl-alert/30'
                                  : 'bg-tl-bg-secondary text-tl-muted border-tl-border'
                            }`}
                          >
                            {analysisResult.provenance.hash_integrity_status}
                          </span>
                        </div>
                        <div className="rounded border border-tl-border bg-[#07080A] p-3 font-mono text-[11px] space-y-2">
                          <div>
                            <span className="text-tl-muted block">Original Input Bytes SHA-256 ({analysisResult.provenance.original_byte_length.toLocaleString()} bytes · {analysisResult.provenance.encoding_detected}):</span>
                            <span className="text-tl-cyan break-all">{analysisResult.provenance.original_bytes_sha256}</span>
                          </div>
                          <div className="pt-1 border-t border-tl-border/60">
                            <span className="text-tl-muted block">Normalized ({analysisResult.provenance.normalized_representation_form}) Representation SHA-256 ({analysisResult.provenance.normalized_byte_length.toLocaleString()} bytes):</span>
                            <span className="text-tl-text break-all">{analysisResult.provenance.normalized_representation_sha256}</span>
                          </div>
                          {analysisResult.provenance.client_sha256 && (
                            <div className="pt-1 border-t border-tl-border/60">
                              <span className="text-tl-muted block">Client Pre-Upload SHA-256:</span>
                              <span className="text-tl-text break-all">{analysisResult.provenance.client_sha256}</span>
                            </div>
                          )}
                        </div>
                        <p className="text-tl-muted">{analysisResult.provenance.integrity_statement}</p>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-tl-border">
                        <div className="rounded border border-tl-caution/30 bg-tl-caution/5 p-3 space-y-1.5">
                          <div className="font-semibold text-tl-caution flex items-center justify-between">
                            <span>User-Supplied Metadata</span>
                            <span className="font-mono text-[10px]">
                              {analysisResult.provenance.user_supplied_metadata.trust_status}
                            </span>
                          </div>
                          <div className="font-mono text-[11px] text-tl-text space-y-1">
                            <div>Source: {analysisResult.provenance.user_supplied_metadata.source_label || 'None supplied'}</div>
                            <div>Claimed Time: {analysisResult.provenance.user_supplied_metadata.claimed_timestamp || 'None supplied'}</div>
                            <div>Filename: {analysisResult.provenance.user_supplied_metadata.original_filename || 'Pasted text'}</div>
                          </div>
                          <p className="text-[11px] text-tl-muted">
                            {analysisResult.provenance.user_supplied_metadata.statement}
                          </p>
                        </div>

                        <div className="rounded border border-tl-border bg-tl-bg-secondary/50 p-3 space-y-1.5">
                          <div className="font-semibold text-tl-text flex items-center justify-between">
                            <span>Server Processing Metadata</span>
                            <span className="font-mono text-[10px] text-tl-cyan">SERVER OBSERVED</span>
                          </div>
                          <div className="font-mono text-[11px] text-tl-text space-y-1">
                            <div>Processed UTC: {analysisResult.provenance.server_processing_metadata.processed_at_utc}</div>
                            <div>Mode: {analysisResult.provenance.input_mode}</div>
                            <div>Duration: {analysisResult.provenance.server_processing_metadata.processing_duration_ms} ms</div>
                          </div>
                          <p className="text-[11px] text-tl-muted">
                            {analysisResult.provenance.server_processing_metadata.statement}
                          </p>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Tab 5: Methodology & Limitations */}
                  {resultTab === 'methodology' && (
                    <div className="rounded-lg border border-tl-border bg-tl-panel p-4 space-y-3 text-xs">
                      {analysisResult.methodology.map((m, idx) => (
                        <div
                          key={idx}
                          className="rounded border border-tl-border bg-tl-bg-secondary/40 p-3 space-y-1"
                        >
                          <div className="font-semibold text-tl-cyan">{m.domain}</div>
                          <div className="text-tl-text">{m.method}</div>
                          <ul className="list-disc pl-4 text-[11px] text-tl-muted space-y-0.5 pt-1">
                            {m.limitations.map((lim, lIdx) => (
                              <li key={lIdx}>{lim}</li>
                            ))}
                          </ul>
                        </div>
                      ))}

                      <div className="pt-2 border-t border-tl-border space-y-1">
                        <div className="font-semibold text-tl-text flex items-center gap-1.5">
                          <Info className="w-3.5 h-3.5 text-tl-cyan" />
                          <span>TruthLens Disclosures</span>
                        </div>
                        <ul className="list-disc pl-4 text-[11px] text-tl-muted space-y-1">
                          {analysisResult.disclosures.map((d, dIdx) => (
                            <li key={dIdx}>{d}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </section>
          </div>
        </div>
      ) : (
        /* PRESERVED SIDE-BY-SIDE COMPARISON & INVESTIGATOR CLAIM SEPARATION WORKSPACE */
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-end gap-2">
            <input
              ref={compareFileInputRef}
              type="file"
              accept=".txt,.md,.srt,.vtt,.json"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleUploadCompareText(f);
                e.target.value = '';
              }}
            />
            <button
              type="button"
              onClick={() => compareFileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-tl-border bg-tl-panel text-xs font-medium text-tl-text hover:border-tl-cyan"
            >
              <Upload className="w-3.5 h-3.5 text-tl-cyan" />
              <span>Load Source A Text</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setTextA(DEMO_TEXT_A);
                setTextB(DEMO_TEXT_B);
                setSourceLabelA('DEMO Source A (Sample Caption)');
                setSourceLabelB('DEMO Source B (Sample Transit Log)');
                setStatements(DEMO_STATEMENTS);
                setUsingDemoSample(true);
              }}
              className="px-3.5 py-2 rounded-md border border-tl-border bg-tl-elevated text-xs font-medium text-tl-text hover:border-tl-cyan"
            >
              Load DEMO Sample
            </button>
            {(textA || textB || statements.length > 0) && (
              <button
                type="button"
                onClick={handleClearCompare}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-tl-border bg-tl-panel text-xs font-medium text-tl-muted hover:text-tl-text hover:border-tl-muted"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Clear</span>
              </button>
            )}
          </div>

          {usingDemoSample && (
            <NoticeCallout tone="caution" title="DEMO Sample Text Loaded">
              The current text comparison contains sample demonstration fixtures, not real investigation evidence. Upload a file or clear the fields to compare your own text.
            </NoticeCallout>
          )}

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
            <section className="xl:col-span-4 rounded-lg border border-tl-border bg-tl-panel p-4 space-y-4">
              <h2 className="font-display text-sm font-semibold text-tl-text">
                1. Text Comparison Inputs
              </h2>
              <div className="space-y-1.5">
                <input
                  type="text"
                  value={sourceLabelA}
                  onChange={(e) => setSourceLabelA(e.target.value)}
                  aria-label="Source A label"
                  className="w-full rounded border border-tl-border bg-tl-bg-secondary px-2.5 py-1 text-xs font-medium text-tl-cyan outline-none"
                />
                <textarea
                  rows={6}
                  value={textA}
                  onChange={(e) => setTextA(e.target.value)}
                  placeholder="Paste primary claim, social media caption, subtitle, or OCR text..."
                  className="w-full rounded-md border border-tl-border bg-tl-bg-secondary p-2.5 text-xs text-tl-text placeholder:text-tl-muted focus:border-tl-cyan outline-none leading-relaxed"
                />
              </div>
              <div className="space-y-1.5">
                <input
                  type="text"
                  value={sourceLabelB}
                  onChange={(e) => setSourceLabelB(e.target.value)}
                  aria-label="Source B label"
                  className="w-full rounded border border-tl-border bg-tl-bg-secondary px-2.5 py-1 text-xs font-medium text-tl-ice outline-none"
                />
                <textarea
                  rows={6}
                  value={textB}
                  onChange={(e) => setTextB(e.target.value)}
                  placeholder="Paste reference statement, official transcript, or second text version to compare..."
                  className="w-full rounded-md border border-tl-border bg-tl-bg-secondary p-2.5 text-xs text-tl-text placeholder:text-tl-muted focus:border-tl-cyan outline-none leading-relaxed"
                />
              </div>
            </section>

            <section className="xl:col-span-4 rounded-lg border border-tl-border bg-tl-panel p-4 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="font-display text-sm font-semibold text-tl-text">
                  2. Text A vs. Text B Comparison
                </h2>
                <span className="text-[11px] font-mono text-tl-muted">Word-level lexical diff</span>
              </div>

              {!textA.trim() && !textB.trim() ? (
                <div className="rounded border border-tl-border bg-tl-bg-secondary p-6 text-center text-xs text-tl-muted">
                  <Layers className="w-6 h-6 text-tl-cyan mx-auto mb-2" />
                  Enter text in both panels to inspect added, removed, and changed wording alongside extracted dates and named references.
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="rounded border border-tl-border bg-tl-bg-secondary p-3 space-y-2">
                    <div className="text-[11px] font-semibold text-tl-cyan">{sourceLabelA}</div>
                    <p className="text-xs leading-relaxed text-tl-text">
                      {diff.left.map((tok, i) => (
                        <span
                          key={i}
                          className={
                            tok.status === 'removed'
                              ? 'bg-tl-alert/20 text-tl-alert px-0.5 rounded mx-0.5 line-through'
                              : 'mx-0.5'
                          }
                        >
                          {tok.word}
                        </span>
                      ))}
                    </p>
                  </div>

                  <div className="rounded border border-tl-border bg-tl-bg-secondary p-3 space-y-2">
                    <div className="text-[11px] font-semibold text-tl-ice">{sourceLabelB}</div>
                    <p className="text-xs leading-relaxed text-tl-text">
                      {diff.right.map((tok, i) => (
                        <span
                          key={i}
                          className={
                            tok.status === 'added'
                              ? 'bg-tl-success/20 text-tl-success px-0.5 rounded mx-0.5'
                              : 'mx-0.5'
                          }
                        >
                          {tok.word}
                        </span>
                      ))}
                    </p>
                  </div>

                  <div className="rounded border border-tl-border bg-tl-bg-secondary p-3 space-y-2.5 text-xs">
                    <div className="font-semibold text-tl-text">
                      Detected Dates, Times &amp; Named Entities
                    </div>
                    <div className="grid grid-cols-1 gap-2">
                      <div>
                        <div className="text-[11px] text-tl-muted flex items-center gap-1 mb-1">
                          <Calendar className="w-3 h-3 text-tl-cyan" />
                          <span>Temporal References (A vs B)</span>
                        </div>
                        <div className="font-mono text-[11px] text-tl-text">
                          A: {entitiesA.dates.join(', ') || 'None detected'}
                        </div>
                        <div className="font-mono text-[11px] text-tl-ice mt-0.5">
                          B: {entitiesB.dates.join(', ') || 'None detected'}
                        </div>
                      </div>
                      <div className="pt-2 border-t border-tl-border/70">
                        <div className="text-[11px] text-tl-muted flex items-center gap-1 mb-1">
                          <MapPin className="w-3 h-3 text-tl-caution" />
                          <User className="w-3 h-3 text-tl-caution" />
                          <span>Named Places / Entities (A vs B)</span>
                        </div>
                        <div className="font-mono text-[11px] text-tl-text">
                          A: {entitiesA.capitalized.join(', ') || 'None detected'}
                        </div>
                        <div className="font-mono text-[11px] text-tl-ice mt-0.5">
                          B: {entitiesB.capitalized.join(', ') || 'None detected'}
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </section>

            <section className="xl:col-span-4 rounded-lg border border-tl-border bg-tl-panel p-4 space-y-4">
              <h2 className="font-display text-sm font-semibold text-tl-text">
                3. Evidence Context &amp; Claim Separation
              </h2>

              <form onSubmit={handleAddStatement} className="space-y-2 pb-3 border-b border-tl-border">
                <select
                  aria-label="Statement category"
                  value={newBucket}
                  onChange={(e) => setNewBucket(e.target.value as ContextStatement['bucket'])}
                  className="w-full rounded border border-tl-border bg-tl-bg-secondary px-2.5 py-1.5 text-xs text-tl-text outline-none"
                >
                  {buckets.map((b) => (
                    <option key={b} value={b}>
                      {b}
                    </option>
                  ))}
                </select>
                <textarea
                  rows={2}
                  value={newText}
                  onChange={(e) => setNewText(e.target.value)}
                  placeholder="Log an observed fact, claim, user context, or possible inconsistency..."
                  className="w-full rounded border border-tl-border bg-tl-bg-secondary p-2 text-xs text-tl-text placeholder:text-tl-muted outline-none focus:border-tl-cyan"
                />
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={newSourceRef}
                    onChange={(e) => setNewSourceRef(e.target.value)}
                    placeholder="Source ref (e.g., Text A, Transcript)"
                    className="flex-1 rounded border border-tl-border bg-tl-bg-secondary px-2.5 py-1.5 text-xs text-tl-text outline-none"
                  />
                  <button
                    type="submit"
                    disabled={!newText.trim()}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-tl-text text-tl-bg text-xs font-semibold disabled:opacity-45"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Log</span>
                  </button>
                </div>
              </form>

              <div className="space-y-3 max-h-[430px] overflow-y-auto">
                {buckets.map((bucket) => {
                  const items = statements.filter((s) => s.bucket === bucket);
                  return (
                    <div key={bucket} className="space-y-1.5">
                      <div className="flex items-center justify-between text-[11px] font-semibold">
                        <span
                          className={
                            bucket === 'Observed Facts'
                              ? 'text-tl-success'
                              : bucket === 'Possible Inconsistencies'
                                ? 'text-tl-caution'
                                : bucket === 'Unverified Statements'
                                  ? 'text-tl-alert'
                                  : 'text-tl-cyan'
                          }
                        >
                          {bucket}
                        </span>
                        <span className="font-mono text-tl-muted">{items.length}</span>
                      </div>
                      {items.length === 0 ? (
                        <p className="text-[11px] text-tl-muted/80 pl-1">No entries logged.</p>
                      ) : (
                        items.map((item) => (
                          <div
                            key={item.id}
                            className="rounded border border-tl-border bg-tl-bg-secondary p-2.5 text-xs space-y-1"
                          >
                            <p className="text-tl-text leading-relaxed">{item.text}</p>
                            <div className="font-mono text-[10px] text-tl-muted">
                              Ref: {item.sourceRef || 'Unspecified'}
                              {item.timestampRef ? ` · ${item.timestampRef}` : ''}
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          </div>
        </div>
      )}
    </div>
  );
};
