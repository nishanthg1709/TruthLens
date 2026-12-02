import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  collection,
  deleteDoc,
  doc,
  onSnapshot,
  query,
  serverTimestamp,
  setDoc,
  updateDoc,
  where,
} from 'firebase/firestore';
import { BACKEND_LIMITS } from '../constants/assets';
import {
  DEMO_ACTIVITY_FEED,
  DEMO_EVIDENCE,
  DEMO_INVESTIGATIONS,
} from '../data/demoData';
import { db, handleFirestoreError, OperationType } from '../firebase';
import { useAuth } from './AuthContext';
import { getDefaultApiBaseUrl } from '../services/api';
import { checkBackendHealth } from '../services/healthService';
import {
  ActivityFeedItem,
  AppSettings,
  AudioForensicResult,
  BackendHealthState,
  EvidenceItem,
  ImageForensicResult,
  Investigation,
  InvestigatorNote,
  TextForensicResult,
  ToastMessage,
  VideoForensicResult,
} from '../types/forensics';
import { generateId } from '../utils/cryptoAndValidation';
import {
  isWorkspaceScopeReady,
  mergeRecordsById,
  readScopedWorkspace,
  readWorkspaceValue,
  removeScopedWorkspaceKeys,
  reportStorageFailureOnce,
  scopedWorkspaceKey,
  writeWorkspaceValue,
} from './workspaceStorage';

const STORAGE_KEYS = {
  INVESTIGATIONS: 'truthlens_investigations_v1',
  EVIDENCE: 'truthlens_evidence_v1',
  ACTIVITY: 'truthlens_activity_v1',
  SETTINGS: 'truthlens_settings_v1',
  DEMO_MODE: 'truthlens_demo_mode_v1',
};

const DEFAULT_SETTINGS: AppSettings = {
  theme: 'dark',
  animationsEnabled: true,
  compactMode: false,
  reducedMotion: false,
  highContrast: false,
  textScale: 'standard',
  apiBaseUrl: getDefaultApiBaseUrl(),
  showGridOverlayByDefault: false,
  showRegionIdsOnGrid: true,
  highlightFlaggedRegions: true,
};

interface ForensicContextValue {
  // Mode & Health
  demoMode: boolean;
  setDemoMode: (enabled: boolean) => void;
  backendHealth: BackendHealthState;
  refreshBackendHealth: (overrideUrl?: string) => Promise<BackendHealthState>;

  // Active data (strictly separated between real and demo)
  investigations: Investigation[];
  evidence: EvidenceItem[];
  activityFeed: ActivityFeedItem[];
  realInvestigationsCount: number;
  realEvidenceCount: number;

  // Selection
  activeInvestigationId: string | null;
  setActiveInvestigationId: (id: string | null) => void;
  selectedEvidenceId: string | null;
  setSelectedEvidenceId: (id: string | null) => void;

  // Session File Map (keeps raw File objects in memory for API uploads without bloating localStorage)
  sessionFiles: Record<string, File>;
  registerSessionFile: (evidenceId: string, file: File) => void;

  // Mutations (operate on real workspace data)
  createInvestigation: (
    input: Omit<Investigation, 'id' | 'createdAt' | 'updatedAt' | 'evidenceIds' | 'status'>,
    attachedEvidence?: Array<Omit<EvidenceItem, 'investigationId'>>
  ) => Investigation;
  updateInvestigationStatus: (id: string, status: Investigation['status']) => void;
  duplicateInvestigation: (id: string) => Investigation | null;
  deleteInvestigation: (id: string) => void;
  markReportGenerated: (investigationId: string) => void;

  addEvidenceItem: (item: EvidenceItem, rawFile?: File) => void;
  attachAnalysisResult: (evidenceId: string, result: ImageForensicResult) => void;
  attachImageResult: (evidenceId: string, result: ImageForensicResult) => void;
  attachVideoResult: (evidenceId: string, result: VideoForensicResult) => void;
  attachAudioResult: (evidenceId: string, result: AudioForensicResult) => void;
  attachTextResult: (evidenceId: string, result: TextForensicResult) => void;
  updateEvidenceStatus: (evidenceId: string, status: EvidenceItem['analysisStatus']) => void;
  addEvidenceNote: (
    evidenceId: string,
    note: Omit<InvestigatorNote, 'id' | 'createdAt'>
  ) => void;
  assignEvidenceToInvestigation: (evidenceIds: string[], investigationId: string) => void;
  removeEvidenceItem: (evidenceId: string) => void;

  // Settings & Local Storage
  settings: AppSettings;
  updateSettings: (partial: Partial<AppSettings>) => void;
  clearLocalWorkspaceData: () => void;
  hasLegacyWorkspaceData: boolean;
  recoverLegacyWorkspaceData: () => boolean;
  storageWarning: string | null;

  // Global search & notifications
  globalSearchQuery: string;
  setGlobalSearchQuery: (q: string) => void;
  toasts: ToastMessage[];
  pushToast: (toast: Omit<ToastMessage, 'id'>) => void;
  dismissToast: (id: string) => void;
}

const ForensicContext = createContext<ForensicContextValue | null>(null);

function safeReadStorage<T>(key: string, fallback: T): { value: T; success: boolean } {
  try {
    return readWorkspaceValue(window.localStorage, key, fallback);
  } catch {
    return { value: fallback, success: false };
  }
}

function safeWriteStorage(key: string, value: unknown): boolean {
  const success = writeWorkspaceValue(window.localStorage, key, value);
  if (!success) console.warn('Local storage write failed.');
  return success;
}

const ALLOWED_CATEGORIES: Investigation['category'][] = [
  'Media Verification',
  'Disinformation Review',
  'Deepfake Investigation',
  'Document & Provenance',
  'Incident Response',
  'Academic Research',
];

function clampStr(val: string, maxLen: number): string {
  return val.trim().slice(0, maxLen);
}

export const ForensicProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, profile, emailVerified, authReady } = useAuth();
  const storageScope = user?.uid ?? 'local';
  const activeStorageScope = useRef(storageScope);
  activeStorageScope.current = storageScope;
  const [hydratedScope, setHydratedScope] = useState<string | null>(null);
  const [storageWarning, setStorageWarning] = useState<string | null>(null);
  const storageFailureReported = useRef(false);

  const [initialSettingsRead] = useState(() =>
    safeReadStorage<Partial<AppSettings>>(STORAGE_KEYS.SETTINGS, {})
  );
  const [initialDemoModeRead] = useState(() =>
    safeReadStorage<boolean>(STORAGE_KEYS.DEMO_MODE, true)
  );
  const [settings, setSettings] = useState<AppSettings>(() => ({
    ...DEFAULT_SETTINGS,
    ...initialSettingsRead.value,
  }));

  const [demoMode, setDemoModeState] = useState<boolean>(initialDemoModeRead.value);

  const [realInvestigations, setRealInvestigations] = useState<Investigation[]>([]);

  const [realEvidence, setRealEvidence] = useState<EvidenceItem[]>([]);

  const [realActivity, setRealActivity] = useState<ActivityFeedItem[]>([]);

  const [sessionFiles, setSessionFiles] = useState<Record<string, File>>({});
  const [activeInvestigationId, setActiveInvestigationId] = useState<string | null>(null);
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string | null>(null);
  const [globalSearchQuery, setGlobalSearchQuery] = useState('');
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const [backendHealth, setBackendHealth] = useState<BackendHealthState>({
    status: 'checking',
    analysisEndpointStatus: 'checking',
    apiBaseUrl: settings.apiBaseUrl,
    lastCheckedAt: null,
    lastSuccessAt: null,
    responseTimeMs: null,
    version: null,
    supportedFormats: [...BACKEND_LIMITS.SUPPORTED_IMAGE_LABELS],
    limits: {
      maxFileSizeMb: BACKEND_LIMITS.MAX_FILE_SIZE_MB,
      maxDimensionPx: BACKEND_LIMITS.MAX_DIMENSION_PX,
      maxMegapixels: BACKEND_LIMITS.MAX_MEGAPIXELS,
    },
    errorMessage: null,
    analysisEndpointError: null,
    endpointsConfirmed: { health: false, analyze: false },
  });

  const pushToast = useCallback((toast: Omit<ToastMessage, 'id'>) => {
    const id = generateId('TST');
    setToasts((prev) => [...prev.slice(-3), { ...toast, id }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4800);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const reportStorageFailure = useCallback(
    (operation: 'read' | 'write' | 'cleanup') => {
      const message =
        operation === 'read'
          ? 'Local workspace data could not be read from this browser.'
          : operation === 'cleanup'
            ? 'Some local workspace data could not be removed from this browser.'
            : 'Local workspace changes are in memory but could not be saved to this browser.';
      reportStorageFailureOnce(
        storageFailureReported,
        message,
        setStorageWarning,
        (warning) => pushToast({
          title: 'Local Storage Unavailable',
          description: warning,
          tone: 'alert',
        })
      );
    },
    [pushToast]
  );

  useEffect(() => {
    if (!initialSettingsRead.success || !initialDemoModeRead.success) {
      reportStorageFailure('read');
    }
  }, [initialDemoModeRead.success, initialSettingsRead.success, reportStorageFailure]);

  const hasLegacyWorkspaceData = useMemo(
    () =>
      [
        STORAGE_KEYS.INVESTIGATIONS,
        STORAGE_KEYS.EVIDENCE,
        STORAGE_KEYS.ACTIVITY,
      ].some((key) => {
        try {
          return window.localStorage.getItem(key) !== null;
        } catch (error) {
          console.error('Local storage read failed.', error);
          return false;
        }
      }),
    [hydratedScope]
  );

  const refreshBackendHealth = useCallback(
    async (overrideUrl?: string) => {
      const targetUrl = overrideUrl || settings.apiBaseUrl;
      setBackendHealth((prev) => ({ ...prev, status: 'checking', apiBaseUrl: targetUrl }));
      const next = await checkBackendHealth(targetUrl, backendHealth.lastSuccessAt);
      setBackendHealth(next);
      return next;
    },
    [settings.apiBaseUrl, backendHealth.lastSuccessAt]
  );

  // Initial backend health check on mount and when API base URL changes
  useEffect(() => {
    let active = true;
    checkBackendHealth(settings.apiBaseUrl, null).then((res) => {
      if (active) setBackendHealth(res);
    });
    return () => {
      active = false;
    };
  }, [settings.apiBaseUrl]);

  // Apply theme, reduced motion, contrast, and text scale to <html>
  useEffect(() => {
    const root = document.documentElement;
    if (settings.theme === 'dark') {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
    root.classList.toggle('reduced-motion', settings.reducedMotion || !settings.animationsEnabled);
    root.classList.toggle('high-contrast', settings.highContrast);
    root.classList.remove('text-scale-large', 'text-scale-compact');
    if (settings.textScale === 'large') root.classList.add('text-scale-large');
    if (settings.textScale === 'compact') root.classList.add('text-scale-compact');
    if (!safeWriteStorage(STORAGE_KEYS.SETTINGS, settings)) reportStorageFailure('write');
  }, [settings, reportStorageFailure]);

  // Persist real workspace records (strip transient blob preview URLs before serializing)
  useEffect(() => {
    if (!isWorkspaceScopeReady(storageScope, hydratedScope)) return;
    if (
      !safeWriteStorage(
        scopedWorkspaceKey(STORAGE_KEYS.INVESTIGATIONS, storageScope),
        realInvestigations
      )
    ) {
      reportStorageFailure('write');
    }
  }, [hydratedScope, storageScope, realInvestigations, reportStorageFailure]);

  useEffect(() => {
    if (!isWorkspaceScopeReady(storageScope, hydratedScope)) return;
    const serializable = realEvidence.map((e) => ({
      ...e,
      previewUrl: e.previewUrl?.startsWith('blob:') ? undefined : e.previewUrl,
    }));
    if (!safeWriteStorage(scopedWorkspaceKey(STORAGE_KEYS.EVIDENCE, storageScope), serializable)) {
      reportStorageFailure('write');
    }
  }, [hydratedScope, storageScope, realEvidence, reportStorageFailure]);

  useEffect(() => {
    if (!isWorkspaceScopeReady(storageScope, hydratedScope)) return;
    if (
      !safeWriteStorage(
        scopedWorkspaceKey(STORAGE_KEYS.ACTIVITY, storageScope),
        realActivity.slice(0, 80)
      )
    ) {
      reportStorageFailure('write');
    }
  }, [hydratedScope, storageScope, realActivity, reportStorageFailure]);


  // Real-time Firestore listener for authenticated investigator's cloud cases
  useEffect(() => {
    if (!authReady || !user || !profile || !emailVerified) return;
    const casesPath = `users/${user.uid}/cases`;
    const q = query(
      collection(db, 'users', user.uid, 'cases'),
      where('ownerId', '==', user.uid)
    );

    const unsubscribe = onSnapshot(
      q,
      (snapshot) => {
        if (activeStorageScope.current !== user.uid) return;
        const cloudCases: Investigation[] = snapshot.docs.map((docSnap) => {
          const d = docSnap.data();
          const createdIso =
            d.createdAt && typeof d.createdAt.toDate === 'function'
              ? d.createdAt.toDate().toISOString()
              : new Date().toISOString();
          const updatedIso =
            d.updatedAt && typeof d.updatedAt.toDate === 'function'
              ? d.updatedAt.toDate().toISOString()
              : createdIso;
          const cat = ALLOWED_CATEGORIES.includes(d.category)
            ? (d.category as Investigation['category'])
            : 'Media Verification';
          const status = (
            ['Active', 'In Review', 'Completed', 'Archived'].includes(d.status)
              ? d.status
              : 'Active'
          ) as Investigation['status'];
          return {
            id: String(d.id || docSnap.id),
            caseReference: String(d.caseReference || docSnap.id),
            title: String(d.title || 'Untitled Investigation'),
            description: String(d.summary || ''),
            category: cat,
            investigator: String(d.investigator || profile.displayName || 'Investigator'),
            status,
            selectedModules: ['Image Forensics'],
            contextualNotes: '',
            createdAt: createdIso,
            updatedAt: updatedIso,
            evidenceIds: [],
            reportGeneratedAt: null,
            isDemoData: false,
          };
        });

        setRealInvestigations((localPrev) => {
          const localById = new Map(localPrev.map((i) => [i.id, i]));
          const merged = cloudCases.map((c) => {
            const existingLocal = localById.get(c.id);
            return existingLocal
              ? {
                  ...c,
                  evidenceIds: existingLocal.evidenceIds,
                  reportGeneratedAt: existingLocal.reportGeneratedAt,
                  selectedModules: existingLocal.selectedModules,
                  contextualNotes: existingLocal.contextualNotes,
                }
              : c;
          });
          // Keep any local-only unsynced cases so nothing disappears
          const cloudIds = new Set(cloudCases.map((c) => c.id));
          const localOnly = localPrev.filter((i) => !cloudIds.has(i.id));
          return [...merged, ...localOnly].sort((a, b) =>
            b.createdAt.localeCompare(a.createdAt)
          );
        });
      },
      (error) => {
        if (activeStorageScope.current !== user.uid) return;
        try {
          handleFirestoreError(error, OperationType.LIST, casesPath);
        } catch (err) {
          console.error('Firestore cases listener error:', err);
          pushToast({
            title: 'Cloud Case Sync Unavailable',
            description:
              'Unable to subscribe to cloud cases. Local browser workspace remains available.',
            tone: 'caution',
          });
        }
      }
    );

    return () => unsubscribe();
  }, [authReady, user, profile, emailVerified, pushToast]);

  useEffect(() => {
    if (!authReady) return;
    setRealEvidence((previous) => {
      previous.forEach((item) => {
        if (item.previewUrl?.startsWith('blob:')) URL.revokeObjectURL(item.previewUrl);
      });
      return [];
    });
    setRealInvestigations([]);
    setRealActivity([]);
    setSessionFiles({});
    setActiveInvestigationId(null);
    setSelectedEvidenceId(null);
    setGlobalSearchQuery('');
    setHydratedScope(null);

    const investigations = readScopedWorkspace<Investigation[]>(
      window.localStorage,
      STORAGE_KEYS.INVESTIGATIONS,
      storageScope,
      []
    );
    const evidence = readScopedWorkspace<EvidenceItem[]>(
      window.localStorage,
      STORAGE_KEYS.EVIDENCE,
      storageScope,
      []
    );
    const activity = readScopedWorkspace<ActivityFeedItem[]>(
      window.localStorage,
      STORAGE_KEYS.ACTIVITY,
      storageScope,
      []
    );
    if (!investigations.success || !evidence.success || !activity.success) {
      reportStorageFailure('read');
    }
    setRealInvestigations(investigations.value);
    setRealEvidence(evidence.value);
    setRealActivity(activity.value);
    setHydratedScope(storageScope);
  }, [authReady, reportStorageFailure, storageScope]);

  const syncCaseToFirestore = useCallback(
    async (inv: Investigation) => {
      if (!user || !profile || !emailVerified) return;
      const casePath = `users/${user.uid}/cases/${inv.id}`;
      try {
        const safeCategory = ALLOWED_CATEGORIES.includes(inv.category)
          ? inv.category
          : 'Media Verification';
        await setDoc(doc(db, 'users', user.uid, 'cases', inv.id), {
          id: clampStr(inv.id, 128),
          ownerId: user.uid,
          caseReference: clampStr(inv.caseReference || inv.id, 64) || inv.id,
          title: clampStr(inv.title || 'Untitled Investigation', 180) || 'Untitled Investigation',
          category: safeCategory,
          investigator:
            clampStr(inv.investigator || profile.displayName || 'Investigator', 120) ||
            'Investigator',
          status: inv.status,
          summary: clampStr(inv.description || '', 1500),
          evidenceCount: Math.max(0, Math.min(1000, inv.evidenceIds.length)),
          createdAt: serverTimestamp(),
          updatedAt: serverTimestamp(),
        });
      } catch (error) {
        try {
          handleFirestoreError(error, OperationType.CREATE, casePath);
        } catch (err) {
          console.error(err);
        }
      }
    },
    [user, profile, emailVerified]
  );

  const setDemoMode = useCallback(
    (enabled: boolean) => {
      setDemoModeState(enabled);
      if (!safeWriteStorage(STORAGE_KEYS.DEMO_MODE, enabled)) reportStorageFailure('write');
      setActiveInvestigationId(null);
      setSelectedEvidenceId(null);
      pushToast({
        title: enabled ? 'Demo Mode Enabled' : 'Live Workspace Mode Enabled',
        description: enabled
          ? 'Viewing clearly labeled sample fixtures. Real workspace data remains separated.'
          : 'Showing only real local workspace investigations and live backend responses.',
        tone: enabled ? 'caution' : 'info',
      });
    },
    [pushToast, reportStorageFailure]
  );

  const registerSessionFile = useCallback((evidenceId: string, file: File) => {
    setSessionFiles((prev) => ({ ...prev, [evidenceId]: file }));
  }, []);

  const appendActivity = useCallback((item: Omit<ActivityFeedItem, 'id' | 'timestamp' | 'isDemoData'>) => {
    setRealActivity((prev) => [
      {
        ...item,
        id: generateId('ACT'),
        timestamp: new Date().toISOString(),
        isDemoData: false,
      },
      ...prev,
    ]);
  }, []);

  const createInvestigation: ForensicContextValue['createInvestigation'] = useCallback(
    (input, attachedEvidence = []) => {
      if (demoMode) {
        setDemoModeState(false);
        if (!safeWriteStorage(STORAGE_KEYS.DEMO_MODE, false)) reportStorageFailure('write');
      }
      const now = new Date().toISOString();
      const invId = generateId('INV');
      const evidenceIds = attachedEvidence.map((e) => e.id);

      const newInv: Investigation = {
        ...input,
        id: invId,
        status: 'Active',
        createdAt: now,
        updatedAt: now,
        evidenceIds,
        reportGeneratedAt: null,
        isDemoData: false,
      };

      setRealInvestigations((prev) => [newInv, ...prev]);
      void syncCaseToFirestore(newInv);

      if (attachedEvidence.length > 0) {
        const linkedItems: EvidenceItem[] = attachedEvidence.map((ev) => ({
          ...ev,
          investigationId: invId,
          isDemoData: false,
        }));
        setRealEvidence((prev) => [...linkedItems, ...prev]);
      }

      appendActivity({
        type: 'investigation_created',
        title: 'Investigation created',
        detail: `${newInv.title} (${newInv.caseReference}) with ${evidenceIds.length} evidence item(s).`,
        investigationId: invId,
      });

      setActiveInvestigationId(invId);
      if (evidenceIds[0]) setSelectedEvidenceId(evidenceIds[0]);

      pushToast({
        title: 'Investigation Created',
        description: `${newInv.caseReference} was added to the active workspace. Persistence failures are reported separately.`,
        tone: 'info',
      });

      return newInv;
    },
    [demoMode, appendActivity, pushToast, syncCaseToFirestore, reportStorageFailure]
  );

  const updateInvestigationStatus = useCallback(
    (id: string, status: Investigation['status']) => {
      const target = realInvestigations.find((i) => i.id === id);
      if (target?.status === 'Archived') {
        pushToast({
          title: 'Archived Case Locked',
          description: 'Archived cases are locked to preserve chain-of-custody integrity.',
          tone: 'caution',
        });
        return;
      }
      setRealInvestigations((prev) =>
        prev.map((inv) =>
          inv.id === id ? { ...inv, status, updatedAt: new Date().toISOString() } : inv
        )
      );
      if (user && profile && emailVerified) {
        const casePath = `users/${user.uid}/cases/${id}`;
        void updateDoc(doc(db, 'users', user.uid, 'cases', id), {
          status,
          updatedAt: serverTimestamp(),
        }).catch((error) => {
          try {
            handleFirestoreError(error, OperationType.UPDATE, casePath);
          } catch (err) {
            console.error(err);
          }
        });
      }
    },
    [realInvestigations, pushToast, user, profile, emailVerified]
  );

  const duplicateInvestigation = useCallback(
    (id: string) => {
      const source = (demoMode ? DEMO_INVESTIGATIONS : realInvestigations).find((i) => i.id === id);
      if (!source) return null;
      if (demoMode) {
        setDemoModeState(false);
        if (!safeWriteStorage(STORAGE_KEYS.DEMO_MODE, false)) reportStorageFailure('write');
      }
      const now = new Date().toISOString();
      const copy: Investigation = {
        ...source,
        id: generateId('INV'),
        caseReference: `${source.caseReference}-COPY`,
        title: `${source.title} (Copy)`,
        status: 'Active',
        createdAt: now,
        updatedAt: now,
        evidenceIds: [],
        reportGeneratedAt: null,
        isDemoData: false,
      };
      setRealInvestigations((prev) => [copy, ...prev]);
      void syncCaseToFirestore(copy);
      pushToast({
        title: 'Investigation Duplicated',
        description: `Created ${copy.caseReference} in your workspace.`,
        tone: 'info',
      });
      return copy;
    },
    [demoMode, realInvestigations, pushToast, syncCaseToFirestore, reportStorageFailure]
  );

  const deleteInvestigation = useCallback(
    (id: string) => {
      setRealInvestigations((prev) => prev.filter((i) => i.id !== id));
      setRealEvidence((prev) =>
        prev.map((e) => (e.investigationId === id ? { ...e, investigationId: null } : e))
      );
      if (activeInvestigationId === id) setActiveInvestigationId(null);
      if (user && profile && emailVerified) {
        const casePath = `users/${user.uid}/cases/${id}`;
        void deleteDoc(doc(db, 'users', user.uid, 'cases', id)).catch((error) => {
          try {
            handleFirestoreError(error, OperationType.DELETE, casePath);
          } catch (err) {
            console.error(err);
          }
        });
      }
      pushToast({
        title: 'Investigation Deleted',
        description: 'Removed investigation record from your workspace.',
        tone: 'caution',
      });
    },
    [activeInvestigationId, pushToast, user, profile, emailVerified]
  );

  const markReportGenerated = useCallback(
    (investigationId: string) => {
      const now = new Date().toISOString();
      setRealInvestigations((prev) =>
        prev.map((i) =>
          i.id === investigationId ? { ...i, reportGeneratedAt: now, updatedAt: now } : i
        )
      );
      appendActivity({
        type: 'report_generated',
        title: 'Forensic report exported',
        detail: `Report generated for investigation ${investigationId}.`,
        investigationId,
      });
    },
    [appendActivity]
  );

  const addEvidenceItem = useCallback(
    (item: EvidenceItem, rawFile?: File) => {
      if (demoMode) {
        setDemoModeState(false);
        if (!safeWriteStorage(STORAGE_KEYS.DEMO_MODE, false)) reportStorageFailure('write');
      }
      const cleanItem: EvidenceItem = { ...item, isDemoData: false };
      setRealEvidence((prev) => [cleanItem, ...prev]);
      if (rawFile) {
        setSessionFiles((prev) => ({ ...prev, [cleanItem.id]: rawFile }));
      }
      if (cleanItem.investigationId) {
        setRealInvestigations((prev) =>
          prev.map((inv) =>
            inv.id === cleanItem.investigationId
              ? {
                  ...inv,
                  evidenceIds: Array.from(new Set([cleanItem.id, ...inv.evidenceIds])),
                  updatedAt: new Date().toISOString(),
                }
              : inv
          )
        );
      }
      appendActivity({
        type: 'evidence_uploaded',
        title: 'Evidence added to workspace',
        detail: `${cleanItem.fileName} (${cleanItem.mediaType.toUpperCase()})`,
        investigationId: cleanItem.investigationId || undefined,
        evidenceId: cleanItem.id,
      });
    },
    [demoMode, appendActivity, reportStorageFailure]
  );

  const attachImageResult = useCallback(
    (evidenceId: string, result: ImageForensicResult) => {
      setRealEvidence((prev) =>
        prev.map((item) => {
          if (item.id !== evidenceId) return item;
          const nextStatus =
            result.regionsRequiringReview > 0 ? 'Requires Review' : 'Analyzed';
          return {
            ...item,
            analysisStatus: nextStatus,
            analysisResult: result,
            imageAnalysis: result,
            custodyLog: [
              ...item.custodyLog,
              {
                id: generateId('COC'),
                timestamp: result.analyzedAt,
                action: 'Forensic analysis response received',
                actor: result.engineVersion,
                origin: 'forensic_backend',
                details: `Analysis ID ${result.analysisId} — ${result.independentDomainsAvailable} independent domain(s), ${result.regionsRequiringReview} region(s) flagged for review.`,
              },
            ],
          };
        })
      );
      appendActivity({
        type: 'analysis_completed',
        title: 'Forensic analysis completed',
        detail: `Evidence ${evidenceId} analyzed via FastAPI engine (${result.analysisId}).`,
        evidenceId,
      });
    },
    [appendActivity]
  );

  const attachAnalysisResult = attachImageResult;

  const attachVideoResult = useCallback(
    (evidenceId: string, result: VideoForensicResult) => {
      setRealEvidence((prev) =>
        prev.map((item) => {
          if (item.id !== evidenceId) return item;
          const nextStatus =
            result.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed';
          return {
            ...item,
            analysisStatus: nextStatus,
            videoAnalysis: result,
            custodyLog: [
              ...item.custodyLog,
              {
                id: generateId('COC'),
                timestamp: new Date().toISOString(),
                action: 'Video forensic analysis completed',
                actor: 'video_forensics',
                origin: 'forensic_backend',
                details: `Sampled ${result.sampled_frames.length} frames — ${result.temporal_analysis.scene_cuts_detected} scene cut(s), ${result.temporal_analysis.frozen_intervals_detected} frozen interval(s).`,
              },
            ],
          };
        })
      );
      appendActivity({
        type: 'analysis_completed',
        title: 'Video forensic analysis completed',
        detail: `Evidence ${evidenceId} analyzed via video forensics pipeline.`,
        evidenceId,
      });
    },
    [appendActivity]
  );

  const attachAudioResult = useCallback(
    (evidenceId: string, result: AudioForensicResult) => {
      setRealEvidence((prev) =>
        prev.map((item) => {
          if (item.id !== evidenceId) return item;
          const nextStatus =
            result.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed';
          return {
            ...item,
            analysisStatus: nextStatus,
            audioAnalysis: result,
            custodyLog: [
              ...item.custodyLog,
              {
                id: generateId('COC'),
                timestamp: new Date().toISOString(),
                action: 'Audio forensic analysis completed',
                actor: 'audio_forensics',
                origin: 'forensic_backend',
                details: `Analysis ID ${result.analysis_id} — ${result.waveform_analysis.clipping_sample_count} clipped samples, ${result.temporal_analysis.amplitude_spikes_detected} spike(s).`,
              },
            ],
          };
        })
      );
      appendActivity({
        type: 'analysis_completed',
        title: 'Audio forensic analysis completed',
        detail: `Evidence ${evidenceId} analyzed via audio forensics pipeline (${result.analysis_id}).`,
        evidenceId,
      });
    },
    [appendActivity]
  );

  const attachTextResult = useCallback(
    (evidenceId: string, result: TextForensicResult) => {
      setRealEvidence((prev) =>
        prev.map((item) => {
          if (item.id !== evidenceId) return item;
          const nextStatus =
            result.assessment.status === 'REQUIRES_REVIEW' ? 'Requires Review' : 'Analyzed';
          return {
            ...item,
            analysisStatus: nextStatus,
            textAnalysis: result,
            custodyLog: [
              ...item.custodyLog,
              {
                id: generateId('COC'),
                timestamp: result.provenance.server_processing_metadata.processed_at_utc,
                action: 'Text & context forensic analysis completed',
                actor: 'text_forensics',
                origin: 'forensic_backend',
                details: `Analysis ID ${result.analysis_id} — ${result.statistics.word_count} words, ${result.unicode_analysis.total_suspicious_findings} Unicode observation(s).`,
              },
            ],
          };
        })
      );
      appendActivity({
        type: 'analysis_completed',
        title: 'Text forensic analysis completed',
        detail: `Evidence ${evidenceId} analyzed via text forensics pipeline (${result.analysis_id}).`,
        evidenceId,
      });
    },
    [appendActivity]
  );

  const updateEvidenceStatus = useCallback(
    (evidenceId: string, status: EvidenceItem['analysisStatus']) => {
      setRealEvidence((prev) =>
        prev.map((item) => (item.id === evidenceId ? { ...item, analysisStatus: status } : item))
      );
    },
    []
  );

  const addEvidenceNote = useCallback(
    (evidenceId: string, note: Omit<InvestigatorNote, 'id' | 'createdAt'>) => {
      const now = new Date().toISOString();
      const fullNote: InvestigatorNote = {
        ...note,
        id: generateId('NOTE'),
        createdAt: now,
      };
      setRealEvidence((prev) =>
        prev.map((item) =>
          item.id === evidenceId
            ? {
                ...item,
                notes: [fullNote, ...item.notes],
                custodyLog: [
                  ...item.custodyLog,
                  {
                    id: generateId('COC'),
                    timestamp: now,
                    action: `Investigator note added (${note.category})`,
                    actor: note.author,
                    origin: 'investigator',
                    details: note.content.slice(0, 120),
                  },
                ],
              }
            : item
        )
      );
      appendActivity({
        type: 'human_review_added',
        title: 'Human review note recorded',
        detail: `${note.category}: ${note.content.slice(0, 80)}`,
        evidenceId,
      });
      pushToast({
        title: 'Review Note Saved',
        description: 'Added to evidence review log.',
        tone: 'success',
      });
    },
    [appendActivity, pushToast]
  );

  const assignEvidenceToInvestigation = useCallback(
    (evidenceIds: string[], investigationId: string) => {
      setRealEvidence((prev) =>
        prev.map((e) => (evidenceIds.includes(e.id) ? { ...e, investigationId } : e))
      );
      setRealInvestigations((prev) =>
        prev.map((inv) =>
          inv.id === investigationId
            ? {
                ...inv,
                evidenceIds: Array.from(new Set([...inv.evidenceIds, ...evidenceIds])),
                updatedAt: new Date().toISOString(),
              }
            : inv
        )
      );
      pushToast({
        title: 'Evidence Assigned',
        description: `Linked ${evidenceIds.length} item(s) to investigation.`,
        tone: 'success',
      });
    },
    [pushToast]
  );

  const removeEvidenceItem = useCallback(
    (evidenceId: string) => {
      setRealEvidence((prev) => {
        const target = prev.find((e) => e.id === evidenceId);
        if (target?.previewUrl?.startsWith('blob:')) {
          URL.revokeObjectURL(target.previewUrl);
        }
        return prev.filter((e) => e.id !== evidenceId);
      });
      setSessionFiles((prev) => {
        if (!(evidenceId in prev)) return prev;
        const next = { ...prev };
        delete next[evidenceId];
        return next;
      });
      setRealInvestigations((prev) =>
        prev.map((inv) => ({
          ...inv,
          evidenceIds: inv.evidenceIds.filter((id) => id !== evidenceId),
        }))
      );
      if (selectedEvidenceId === evidenceId) setSelectedEvidenceId(null);
      pushToast({
        title: 'Evidence Removed',
        description: 'Evidence item removed from local workspace.',
        tone: 'caution',
      });
    },
    [selectedEvidenceId, pushToast]
  );

  const updateSettings = useCallback((partial: Partial<AppSettings>) => {
    setSettings((prev) => ({ ...prev, ...partial }));
  }, []);

  const clearLocalWorkspaceData = useCallback(() => {
    setRealEvidence((prev) => {
      prev.forEach((item) => {
        if (item.previewUrl?.startsWith('blob:')) {
          URL.revokeObjectURL(item.previewUrl);
        }
      });
      return [];
    });
    setRealInvestigations([]);
    setRealActivity([]);
    setSessionFiles({});
    setActiveInvestigationId(null);
    setSelectedEvidenceId(null);
    const cleanupSucceeded = removeScopedWorkspaceKeys(window.localStorage, [
      STORAGE_KEYS.INVESTIGATIONS,
      STORAGE_KEYS.EVIDENCE,
      STORAGE_KEYS.ACTIVITY,
    ], storageScope);
    if (!cleanupSucceeded) {
      reportStorageFailure('cleanup');
      return;
    }
    pushToast({
      title: 'Local Workspace Cleared',
      description: 'This workspace’s local investigations, evidence metadata, and logs were removed.',
      tone: 'caution',
    });
  }, [pushToast, reportStorageFailure, storageScope]);

  const recoverLegacyWorkspaceData = useCallback(() => {
    if (!authReady || !isWorkspaceScopeReady(storageScope, hydratedScope)) return false;
    const investigations = readWorkspaceValue<Investigation[]>(
      window.localStorage,
      STORAGE_KEYS.INVESTIGATIONS,
      []
    );
    const evidence = readWorkspaceValue<EvidenceItem[]>(
      window.localStorage,
      STORAGE_KEYS.EVIDENCE,
      []
    );
    const activity = readWorkspaceValue<ActivityFeedItem[]>(
      window.localStorage,
      STORAGE_KEYS.ACTIVITY,
      []
    );
    if (!investigations.success || !evidence.success || !activity.success) {
      reportStorageFailure('read');
      return false;
    }
    const mergedInvestigations = mergeRecordsById(realInvestigations, investigations.value);
    const mergedEvidence = mergeRecordsById(realEvidence, evidence.value);
    const mergedActivity = mergeRecordsById(realActivity, activity.value);
    const persisted =
      safeWriteStorage(
        scopedWorkspaceKey(STORAGE_KEYS.INVESTIGATIONS, storageScope),
        mergedInvestigations
      ) &&
      safeWriteStorage(scopedWorkspaceKey(STORAGE_KEYS.EVIDENCE, storageScope), mergedEvidence) &&
      safeWriteStorage(scopedWorkspaceKey(STORAGE_KEYS.ACTIVITY, storageScope), mergedActivity);
    if (!persisted) {
      reportStorageFailure('write');
      return false;
    }
    setRealInvestigations(mergedInvestigations);
    setRealEvidence(mergedEvidence);
    setRealActivity(mergedActivity);
    setDemoModeState(false);
    if (!safeWriteStorage(STORAGE_KEYS.DEMO_MODE, false)) reportStorageFailure('write');
    pushToast({
      title: 'Legacy Workspace Recovered',
      description:
        'Legacy records were copied into the current workspace. Original legacy data was preserved.',
      tone: 'success',
    });
    return true;
  }, [
    authReady,
    hydratedScope,
    pushToast,
    realActivity,
    realEvidence,
    realInvestigations,
    reportStorageFailure,
    storageScope,
  ]);

  // Strict segregation: Demo Mode shows ONLY demo fixtures; Live Mode shows ONLY real workspace data.
  const investigations = useMemo(
    () =>
      demoMode
        ? DEMO_INVESTIGATIONS
        : isWorkspaceScopeReady(storageScope, hydratedScope)
          ? realInvestigations
          : [],
    [demoMode, hydratedScope, realInvestigations, storageScope]
  );
  const evidence = useMemo(
    () =>
      demoMode
        ? DEMO_EVIDENCE
        : isWorkspaceScopeReady(storageScope, hydratedScope)
          ? realEvidence
          : [],
    [demoMode, hydratedScope, realEvidence, storageScope]
  );
  const activityFeed = useMemo(
    () =>
      demoMode
        ? DEMO_ACTIVITY_FEED
        : isWorkspaceScopeReady(storageScope, hydratedScope)
          ? realActivity
          : [],
    [demoMode, hydratedScope, realActivity, storageScope]
  );

  const value: ForensicContextValue = {
    demoMode,
    setDemoMode,
    backendHealth,
    refreshBackendHealth,
    investigations,
    evidence,
    activityFeed,
    realInvestigationsCount: isWorkspaceScopeReady(storageScope, hydratedScope)
      ? realInvestigations.length
      : 0,
    realEvidenceCount: isWorkspaceScopeReady(storageScope, hydratedScope) ? realEvidence.length : 0,
    activeInvestigationId: isWorkspaceScopeReady(storageScope, hydratedScope)
      ? activeInvestigationId
      : null,
    setActiveInvestigationId,
    selectedEvidenceId: isWorkspaceScopeReady(storageScope, hydratedScope)
      ? selectedEvidenceId
      : null,
    setSelectedEvidenceId,
    sessionFiles: isWorkspaceScopeReady(storageScope, hydratedScope) ? sessionFiles : {},
    registerSessionFile,
    createInvestigation,
    updateInvestigationStatus,
    duplicateInvestigation,
    deleteInvestigation,
    markReportGenerated,
    addEvidenceItem,
    attachAnalysisResult,
    attachImageResult,
    attachVideoResult,
    attachAudioResult,
    attachTextResult,
    updateEvidenceStatus,
    addEvidenceNote,
    assignEvidenceToInvestigation,
    removeEvidenceItem,
    settings,
    updateSettings,
    clearLocalWorkspaceData,
    hasLegacyWorkspaceData,
    recoverLegacyWorkspaceData,
    storageWarning,
    globalSearchQuery,
    setGlobalSearchQuery,
    toasts,
    pushToast,
    dismissToast,
  };

  return <ForensicContext.Provider value={value}>{children}</ForensicContext.Provider>;
};

export function useForensic(): ForensicContextValue {
  const ctx = useContext(ForensicContext);
  if (!ctx) {
    throw new Error('useForensic must be used within ForensicProvider');
  }
  return ctx;
}
