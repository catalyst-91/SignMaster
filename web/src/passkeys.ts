// Passkeys in the browser: turn the server's JSON options into what navigator.credentials wants,
// and the answer back into JSON. Uses the browser's own helpers where it has them.
import { api } from "./api";

const toBuf = (s: string) => { const b = atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (s.length % 4)) % 4)); return Uint8Array.from(b, (c) => c.charCodeAt(0)).buffer; };
const toB64 = (b: ArrayBuffer | null | undefined) => b ? btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "") : undefined;

export const passkeysSupported = () => typeof window !== "undefined" && !!window.PublicKeyCredential && window.isSecureContext;

function creationOptions(o: any): PublicKeyCredentialCreationOptions {
  const P = PublicKeyCredential as any;
  if (P.parseCreationOptionsFromJSON) return P.parseCreationOptionsFromJSON(o);
  return { ...o, challenge: toBuf(o.challenge), user: { ...o.user, id: toBuf(o.user.id) },
    excludeCredentials: (o.excludeCredentials || []).map((c: any) => ({ ...c, id: toBuf(c.id) })) };
}

function requestOptions(o: any): PublicKeyCredentialRequestOptions {
  const P = PublicKeyCredential as any;
  if (P.parseRequestOptionsFromJSON) return P.parseRequestOptionsFromJSON(o);
  return { ...o, challenge: toBuf(o.challenge), allowCredentials: (o.allowCredentials || []).map((c: any) => ({ ...c, id: toBuf(c.id) })) };
}

function toJSON(c: PublicKeyCredential): any {
  if (typeof (c as any).toJSON === "function") return (c as any).toJSON();
  const r: any = c.response;
  const out: any = { id: c.id, rawId: toB64(c.rawId), type: c.type, clientExtensionResults: c.getClientExtensionResults?.() || {},
    response: { clientDataJSON: toB64(r.clientDataJSON) } };
  if (r.attestationObject) { out.response.attestationObject = toB64(r.attestationObject); out.response.transports = r.getTransports?.() || []; }
  else { out.response.authenticatorData = toB64(r.authenticatorData); out.response.signature = toB64(r.signature); out.response.userHandle = toB64(r.userHandle); }
  return out;
}

const friendly = (e: any) => {
  if (e?.name === "NotAllowedError") return new Error("Cancelled, or no passkey for this site on this device.");
  if (e?.name === "InvalidStateError") return new Error("This device already has a passkey for your account.");
  return e instanceof Error ? e : new Error(String(e));
};

/** Make a passkey on this device for the signed-in person. */
export async function addPasskey(name: string) {
  const { ticket, options } = await api("/auth/passkeys/register/start", { body: {} });
  let cred: PublicKeyCredential;
  try { cred = (await navigator.credentials.create({ publicKey: creationOptions(options) })) as PublicKeyCredential; }
  catch (e) { throw friendly(e); }
  return api("/auth/passkeys/register/finish", { body: { ticket, credential: toJSON(cred), name } });
}

/** Sign in with whichever passkey the device offers for this site. */
export async function signInWithPasskey() {
  const { ticket, options } = await api("/auth/passkeys/login/start", { body: {} });
  let cred: PublicKeyCredential;
  try { cred = (await navigator.credentials.get({ publicKey: requestOptions(options) })) as PublicKeyCredential; }
  catch (e) { throw friendly(e); }
  return api("/auth/passkeys/login/finish", { body: { ticket, credential: toJSON(cred) } });
}

/** A name for a new passkey, from the device it's made on. */
export function deviceName() {
  const ua = navigator.userAgent;
  if (/iPhone/.test(ua)) return "iPhone";
  if (/iPad/.test(ua)) return "iPad";
  if (/Android/.test(ua)) return "Android phone";
  if (/Mac OS X/.test(ua)) return "Mac";
  if (/Windows/.test(ua)) return "Windows PC";
  if (/Linux/.test(ua)) return "Linux computer";
  return "Passkey";
}
