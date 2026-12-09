// Downloads every asset of a manifest into IndexedDB before the deployment is activated.
// - Resumable: files are fetched in ranged chunks; completed chunks survive restarts.
// - Verified: SHA-256 of the assembled file must equal the manifest checksum.
import type { Api } from "./api";
import { Sha256 } from "./sha256";
import { store } from "./store";
import type { Manifest, MediaEntry } from "./types";

const CHUNK = 4 * 1024 * 1024;

export interface Progress { total: number; done: number; files: number; filesDone: number; current?: string; }

/** Somewhere else to get file chunks from first, such as other players at the site. Returns null
 *  when it can't help; the chunk then comes from the server. */
export interface ChunkSource { fetch(sha256: string, start: number, end: number): Promise<Blob | null>; }

export async function hasBlob(sha: string): Promise<boolean> {
  return !!(await store.get("blobs", sha));
}

async function verify(chunks: Blob[], expected: string): Promise<boolean> {
  const h = new Sha256();
  for (const c of chunks) {
    const buf = new Uint8Array(await new Response(c).arrayBuffer());
    // hash in slices to keep the UI thread responsive on low-power players
    for (let i = 0; i < buf.length; i += 1 << 20) {
      h.update(buf.subarray(i, i + (1 << 20)));
      await new Promise((r) => setTimeout(r, 0));
    }
  }
  return h.hex() === expected;
}

async function downloadOne(api: Api, m: MediaEntry, onBytes: (n: number) => void, source?: ChunkSource): Promise<void> {
  if (await hasBlob(m.sha256)) { onBytes(m.size); return; }
  const n = Math.max(1, Math.ceil(m.size / CHUNK));
  const chunks: Blob[] = [];
  for (let i = 0; i < n; i++) {
    const key = `${m.sha256}:${i}`;
    let part: Blob | undefined = await store.get("chunks", key);
    if (!part) {
      const start = i * CHUNK;
      const end = Math.min(m.size, start + CHUNK) - 1;
      if (source && m.size > 0) {
        const got = await source.fetch(m.sha256, start, end).catch(() => null);
        if (got && got.size === end - start + 1) part = got; // a bad peer chunk fails the checksum below
      }
      if (!part) {
        const headers: Record<string, string> = m.size > CHUNK ? { Range: `bytes=${start}-${end}` } : {};
        const r = await api.request(m.url, { headers }, 120000);
        if (!(r.ok || r.status === 206)) throw new Error(`download ${m.name}: HTTP ${r.status}`);
        part = await r.blob();
        if (m.size > CHUNK && r.status !== 206) throw new Error(`server ignored range request for ${m.name}`);
      }
      await store.put("chunks", key, part);
    }
    chunks.push(part);
    onBytes(part.size);
  }
  if (!(await verify(chunks, m.sha256))) {
    for (let i = 0; i < n; i++) await store.del("chunks", `${m.sha256}:${i}`);
    throw new Error(`checksum mismatch for ${m.name}`);
  }
  await store.put("blobs", m.sha256, new Blob(chunks, { type: m.mime }));
  for (let i = 0; i < n; i++) await store.del("chunks", `${m.sha256}:${i}`);
}

export async function downloadManifest(api: Api, man: Manifest, onProgress: (p: Progress) => void, source?: ChunkSource): Promise<void> {
  const files = Object.values(man.media);
  const p: Progress = { total: files.reduce((s, f) => s + f.size, 0), done: 0, files: files.length, filesDone: 0 };
  onProgress(p);
  for (const f of files) {
    p.current = f.name;
    let attempt = 0;
    for (;;) {
      try {
        const before = p.done;
        await downloadOne(api, f, (b) => { p.done += b; onProgress(p); }, source);
        if (p.done < before + f.size) p.done = before + f.size;
        break;
      } catch (e) {
        if (++attempt >= 3) throw e;
        await new Promise((r) => setTimeout(r, 2000 * attempt));
      }
    }
    p.filesDone++;
    onProgress(p);
  }
}

/** Remove blobs/chunks not referenced by any of the given manifests. */
export async function garbageCollect(keep: (Manifest | null)[]): Promise<number> {
  const wanted = new Set<string>();
  for (const m of keep) if (m) for (const f of Object.values(m.media)) wanted.add(f.sha256);
  let removed = 0;
  for (const k of await store.keys("blobs")) if (!wanted.has(String(k))) { await store.del("blobs", k); removed++; }
  for (const k of await store.keys("chunks")) if (!wanted.has(String(k).split(":")[0])) await store.del("chunks", k);
  return removed;
}

export async function cacheBytes(): Promise<number> {
  let total = 0;
  for (const b of await store.all<Blob>("blobs")) total += b.size;
  return total;
}
