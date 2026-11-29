export function scopedWorkspaceKey(key: string, scope: string): string {
  return `${key}:${encodeURIComponent(scope)}`;
}

export function readScopedWorkspace<T>(
  storage: Pick<Storage, 'getItem'>,
  key: string,
  scope: string,
  fallback: T
): { value: T; success: boolean } {
  try {
    const raw = storage.getItem(scopedWorkspaceKey(key, scope));
    return { value: raw === null ? fallback : (JSON.parse(raw) as T), success: true };
  } catch {
    return { value: fallback, success: false };
  }
}

export function readWorkspaceValue<T>(
  storage: Pick<Storage, 'getItem'>,
  key: string,
  fallback: T
): { value: T; success: boolean } {
  try {
    const raw = storage.getItem(key);
    return { value: raw === null ? fallback : (JSON.parse(raw) as T), success: true };
  } catch {
    return { value: fallback, success: false };
  }
}

export function writeWorkspaceValue(
  storage: Pick<Storage, 'setItem'>,
  key: string,
  value: unknown
): boolean {
  try {
    storage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export function reportStorageFailureOnce(
  reported: { current: boolean },
  message: string,
  updateWarning: (message: string) => void,
  notify: (message: string) => void
): void {
  updateWarning(message);
  if (reported.current) return;
  reported.current = true;
  notify(message);
}

export function removeScopedWorkspaceKeys(
  storage: Pick<Storage, 'removeItem'>,
  keys: string[],
  scope: string
): boolean {
  let success = true;
  keys.forEach((key) => {
    try {
      storage.removeItem(scopedWorkspaceKey(key, scope));
    } catch {
      success = false;
    }
  });
  return success;
}

export function isWorkspaceScopeReady(
  currentScope: string,
  hydratedScope: string | null
): boolean {
  return currentScope === hydratedScope;
}

export function mergeRecordsById<T extends { id: string }>(
  existing: T[],
  imported: T[]
): T[] {
  const records = new Map(existing.map((record) => [record.id, record]));
  imported.forEach((record) => {
    if (!records.has(record.id)) records.set(record.id, record);
  });
  return [...records.values()];
}
