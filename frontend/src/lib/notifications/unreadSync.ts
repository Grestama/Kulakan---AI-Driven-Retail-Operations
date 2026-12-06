/**
 * Lightweight client-side coordinator so feature pages that already fetch
 * notification `unread_count` (e.g. DashboardFeature) can publish it to AppShell
 * and prevent a duplicate `/api/v1/notifications/unread-count` request on mount.
 */

export const UNREAD_COUNT_SYNC_EVENT = "kulakan:unread-count";

let activeUnreadProviderCount = 0;

export function registerUnreadCountProvider(): () => void {
  activeUnreadProviderCount += 1;
  return () => {
    activeUnreadProviderCount = Math.max(0, activeUnreadProviderCount - 1);
  };
}

export function hasActiveUnreadCountProvider(): boolean {
  return activeUnreadProviderCount > 0;
}

export function publishUnreadCount(count: number): void {
  if (typeof window === "undefined" || !Number.isFinite(count)) {
    return;
  }
  window.dispatchEvent(
    new CustomEvent<number>(UNREAD_COUNT_SYNC_EVENT, {
      detail: Math.max(0, Math.trunc(count)),
    }),
  );
}
