import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  isWorkspaceScopeReady,
  mergeRecordsById,
  readWorkspaceValue,
  readScopedWorkspace,
  reportStorageFailureOnce,
  removeScopedWorkspaceKeys,
  scopedWorkspaceKey,
  writeWorkspaceValue,
} from './workspaceStorage';

test('workspace keys are isolated by Firebase UID and local scope', () => {
  const keyForA = scopedWorkspaceKey('truthlens_evidence_v1', 'user-a');
  const keyForB = scopedWorkspaceKey('truthlens_evidence_v1', 'user-b');
  const keyForLocal = scopedWorkspaceKey('truthlens_evidence_v1', 'local');

  assert.notEqual(keyForA, keyForB);
  assert.notEqual(keyForA, keyForLocal);
});

test('scope cleanup leaves legacy and other account records untouched', () => {
  const values = new Map([
    ['truthlens_evidence_v1', 'legacy'],
    [scopedWorkspaceKey('truthlens_evidence_v1', 'user-a'), 'account-a'],
    [scopedWorkspaceKey('truthlens_evidence_v1', 'user-b'), 'account-b'],
  ]);
  removeScopedWorkspaceKeys(
    { removeItem: (key) => void values.delete(key) },
    ['truthlens_evidence_v1'],
    'user-a'
  );

  assert.equal(values.get('truthlens_evidence_v1'), 'legacy');
  assert.equal(values.has(scopedWorkspaceKey('truthlens_evidence_v1', 'user-a')), false);
  assert.equal(values.get(scopedWorkspaceKey('truthlens_evidence_v1', 'user-b')), 'account-b');
});

test('switching accounts never reads another UID or unscoped legacy workspace', () => {
  const values = new Map([
    ['truthlens_investigations_v1', JSON.stringify([{ id: 'legacy' }])],
    [scopedWorkspaceKey('truthlens_investigations_v1', 'user-a'), JSON.stringify([{ id: 'a' }])],
    [scopedWorkspaceKey('truthlens_investigations_v1', 'user-b'), JSON.stringify([{ id: 'b' }])],
  ]);
  const storage = { getItem: (key: string) => values.get(key) ?? null };

  assert.deepEqual(
    readScopedWorkspace(storage, 'truthlens_investigations_v1', 'user-a', []),
    { value: [{ id: 'a' }], success: true }
  );
  assert.deepEqual(
    readScopedWorkspace(storage, 'truthlens_investigations_v1', 'user-b', []),
    { value: [{ id: 'b' }], success: true }
  );
  assert.deepEqual(
    readScopedWorkspace(storage, 'truthlens_investigations_v1', 'local', []),
    { value: [], success: true }
  );
});

test('logout and account switching hide stale workspace state until the new scope loads', () => {
  assert.equal(isWorkspaceScopeReady('user-b', 'user-a'), false);
  assert.equal(isWorkspaceScopeReady('local', 'user-a'), false);
  assert.equal(isWorkspaceScopeReady('local', 'local'), true);
});

test('explicit legacy recovery merges by ID without duplicating records', () => {
  const merged = mergeRecordsById(
    [{ id: 'existing', value: 'current' }],
    [
      { id: 'existing', value: 'recovered' },
      { id: 'legacy', value: 'legacy' },
    ]
  );

  assert.deepEqual(merged, [
    { id: 'existing', value: 'current' },
    { id: 'legacy', value: 'legacy' },
  ]);
});

test('storage writes report quota and unavailable-storage failures', () => {
  const quotaStorage = {
    setItem: () => {
      const error = new Error('quota');
      error.name = 'QuotaExceededError';
      throw error;
    },
  };
  const unavailableStorage = {
    setItem: () => {
      throw new Error('unavailable');
    },
  };

  assert.equal(writeWorkspaceValue(quotaStorage, 'key', {}), false);
  assert.equal(writeWorkspaceValue(unavailableStorage, 'key', {}), false);
  assert.equal(writeWorkspaceValue({ setItem: () => undefined }, 'key', {}), true);
});

test('storage read and cleanup failures are returned rather than treated as success', () => {
  const failedRead = readWorkspaceValue(
    { getItem: () => { throw new Error('unavailable'); } },
    'legacy',
    [],
  );
  const failedCleanup = removeScopedWorkspaceKeys(
    { removeItem: () => { throw new Error('denied'); } },
    ['evidence'],
    'user-a'
  );

  assert.deepEqual(failedRead, { value: [], success: false });
  assert.equal(failedCleanup, false);
});

test('storage reads distinguish values, missing keys, and thrown errors', () => {
  const storage = {
    getItem: (key: string) => (key === 'present' ? JSON.stringify({ value: 1 }) : null),
  };

  assert.deepEqual(readWorkspaceValue(storage, 'present', {}), {
    value: { value: 1 },
    success: true,
  });
  assert.deepEqual(readWorkspaceValue(storage, 'missing', { fallback: true }), {
    value: { fallback: true },
    success: true,
  });
  assert.deepEqual(
    readWorkspaceValue(
      { getItem: () => { throw new Error('storage unavailable'); } },
      'unavailable',
      { fallback: true }
    ),
    { value: { fallback: true }, success: false }
  );
});

test('storage warning remains visible while repeated notifications are deduplicated', () => {
  const reported = { current: false };
  const warnings: string[] = [];
  const notifications: string[] = [];
  const updateWarning = (message: string) => warnings.push(message);
  const notify = (message: string) => notifications.push(message);

  reportStorageFailureOnce(reported, 'Storage read failed.', updateWarning, notify);
  reportStorageFailureOnce(reported, 'Storage read failed.', updateWarning, notify);

  assert.deepEqual(warnings, ['Storage read failed.', 'Storage read failed.']);
  assert.deepEqual(notifications, ['Storage read failed.']);
  assert.equal(reported.current, true);
});
