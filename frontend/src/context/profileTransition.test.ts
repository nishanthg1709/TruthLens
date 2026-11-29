import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ProfileTransitionGuard } from './profileTransition';

test('a delayed prior-account profile is not applied after logout and another sign-in', async () => {
  const guard = new ProfileTransitionGuard();
  let visibleProfile: { uid: string; email: string } | null = null;
  let resolveProfile!: (value: { uid: string; email: string }) => void;
  const delayedLoad = new Promise<{ uid: string; email: string }>((resolve) => {
    resolveProfile = resolve;
  });

  guard.activate('user-a');
  const profileRequest = delayedLoad.then((profile) =>
    guard.applyIfCurrent('user-a', profile, (value) => {
      visibleProfile = value;
    })
  );
  guard.activate(null);
  visibleProfile = null;
  guard.activate('user-b');
  resolveProfile({ uid: 'user-a', email: 'a@example.test' });

  assert.equal(await profileRequest, false);
  assert.equal(visibleProfile, null);
});

test('logout invalidates pending profile results and clears current profile state', () => {
  const guard = new ProfileTransitionGuard();
  let visibleProfile: { uid: string } | null = { uid: 'user-a' };

  guard.activate(null);
  visibleProfile = null;

  assert.equal(guard.applyIfCurrent('user-a', { uid: 'user-a' }, (value) => {
    visibleProfile = value;
  }), false);
  assert.equal(visibleProfile, null);
});
