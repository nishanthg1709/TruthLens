export class ProfileTransitionGuard {
  private activeUid: string | null = null;

  activate(uid: string | null): void {
    this.activeUid = uid;
  }

  isCurrent(uid: string | null): boolean {
    return this.activeUid === uid;
  }

  applyIfCurrent<T>(uid: string, value: T, apply: (current: T) => void): boolean {
    if (!this.isCurrent(uid)) return false;
    apply(value);
    return true;
  }
}
