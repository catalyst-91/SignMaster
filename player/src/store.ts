// IndexedDB persistence: works on plain-HTTP origins (unlike CacheStorage), on BrightSign,
// Tizen, webOS, Android WebView and Electron.
const DB_NAME = "signmaster-player";
const DB_VERSION = 1;
let dbp: Promise<IDBDatabase> | null = null;

function open(): Promise<IDBDatabase> {
  if (dbp) return dbp;
  dbp = new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      for (const s of ["blobs", "chunks", "kv", "queue"]) if (!db.objectStoreNames.contains(s)) db.createObjectStore(s, s === "queue" ? { autoIncrement: true } : undefined);
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return dbp;
}

function tx<T>(store: string, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T> | void): Promise<T> {
  return open().then((db) => new Promise<T>((resolve, reject) => {
    const t = db.transaction(store, mode);
    const s = t.objectStore(store);
    const r = fn(s);
    let result: T;
    if (r) r.onsuccess = () => { result = r.result; };
    t.oncomplete = () => resolve(result);
    t.onerror = () => reject(t.error);
    t.onabort = () => reject(t.error || new Error("transaction aborted"));
  }));
}

export const store = {
  get: <T = any>(s: string, key: IDBValidKey) => tx<T>(s, "readonly", (o) => o.get(key)),
  put: (s: string, key: IDBValidKey | undefined, value: any) => tx(s, "readwrite", (o) => (key === undefined ? o.put(value) : o.put(value, key))),
  del: (s: string, key: IDBValidKey) => tx(s, "readwrite", (o) => o.delete(key)),
  keys: (s: string) => tx<IDBValidKey[]>(s, "readonly", (o) => o.getAllKeys()),
  all: <T = any>(s: string) => tx<T[]>(s, "readonly", (o) => o.getAll()),
  clear: (s: string) => tx(s, "readwrite", (o) => o.clear()),
  /** Atomically move up to n queued items out (returns keys + values). */
  async peekQueue(n: number): Promise<{ keys: IDBValidKey[]; values: any[] }> {
    const db = await open();
    return new Promise((resolve, reject) => {
      const t = db.transaction("queue", "readonly");
      const keys: IDBValidKey[] = [];
      const values: any[] = [];
      const cur = t.objectStore("queue").openCursor();
      cur.onsuccess = () => {
        const c = cur.result;
        if (c && keys.length < n) { keys.push(c.key); values.push(c.value); c.continue(); }
      };
      t.oncomplete = () => resolve({ keys, values });
      t.onerror = () => reject(t.error);
    });
  },
  async deleteKeys(s: string, keys: IDBValidKey[]): Promise<void> {
    const db = await open();
    return new Promise((resolve, reject) => {
      const t = db.transaction(s, "readwrite");
      for (const k of keys) t.objectStore(s).delete(k);
      t.oncomplete = () => resolve();
      t.onerror = () => reject(t.error);
    });
  },
};

// Small synchronous settings in localStorage (survive reboot; available before IDB opens).
export const settings = {
  get(k: string): string | null { try { return localStorage.getItem("sm." + k); } catch { return null; } },
  set(k: string, v: string | null) { try { v === null ? localStorage.removeItem("sm." + k) : localStorage.setItem("sm." + k, v); } catch { /* ignore */ } },
};
