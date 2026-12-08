// Deterministic playlist timing for synchronised playback.
// All players in a sync group share an epoch; position = (serverNow - epoch) mod cycle.
export interface Timed { duration_ms: number; }

export function syncPosition(items: Timed[], epochMs: number, nowMs: number): { index: number; elapsed: number; remaining: number } {
  const total = items.reduce((s, i) => s + Math.max(1000, i.duration_ms), 0);
  if (!items.length || total <= 0) return { index: 0, elapsed: 0, remaining: 0 };
  let off = ((nowMs - epochMs) % total + total) % total;
  for (let i = 0; i < items.length; i++) {
    const d = Math.max(1000, items[i].duration_ms);
    if (off < d) return { index: i, elapsed: off, remaining: d - off };
    off -= d;
  }
  return { index: 0, elapsed: 0, remaining: Math.max(1000, items[0].duration_ms) };
}

export function shuffled<T>(arr: T[]): T[] {
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}
