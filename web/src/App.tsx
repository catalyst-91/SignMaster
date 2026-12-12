import { useCallback, useEffect, useState } from "react";
import { PasswordGate } from "./pages/PasswordGate";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { connectEvents, get, post, setUnauthorizedHandler, useApi, useEvents } from "./api";
import { AuthCtx, Me } from "./auth";
import Login from "./pages/Login";
import Phone from "./pages/Phone";
import PreviewLink from "./pages/PreviewLink";
import CastGuest from "./pages/CastGuest";
import { MfaGate } from "./pages/TwoFactor";
import Dashboard from "./pages/Dashboard";
import Players from "./pages/Players";
import Displays from "./pages/Displays";
import Sites from "./pages/Sites";
import Media from "./pages/Media";
import Playlists from "./pages/Playlists";
import StudioList from "./pages/StudioList";
import Studio from "./studio/Studio";
import Schedule from "./pages/Schedule";
import Campaigns from "./pages/Campaigns";
import Monitoring from "./pages/Monitoring";
import Deployments from "./pages/Deployments";
import Reports from "./pages/Reports";
import Users from "./pages/Users";
import Settings from "./pages/Settings";
import Integrations from "./pages/Integrations";
import System from "./pages/System";
import Broadcasts from "./pages/Broadcasts";
import QrTool from "./pages/QrTool";
import Notifications from "./pages/Notifications";
import Walls from "./pages/Walls";
import Conditions from "./pages/Conditions";
import Trash from "./pages/Trash";
import Venue from "./pages/Venue";
import { AdRules, Compliance, Insights, Polls, Requests } from "./pages/Tools";
import { AlertRoutes, Beacons, Handoff, History, Queues, ThemeAmbient, Twin } from "./pages/Extras";
import { FeaturesProvider, useFeatures } from "./features";

/** Hides menu entries the user can't use or whose optional feature is off. */
function FeatureGate({ can, children }: { can: (p: string) => boolean; children: (show: (i: { perm?: string; feature?: string }) => boolean) => React.ReactNode }) {
  const { on } = useFeatures();
  return <>{children((i) => (!i.perm || can(i.perm)) && (!i.feature || on(i.feature)))}</>;
}
import QuickSearch from "./QuickSearch";
import WhatsNew from "./WhatsNew";

// 24px outline icons (stroke = currentColor), one per section.
const ICON: Record<string, string> = {
  "/": "M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z",
  "/monitoring": "M3 5h8v6H3zM13 5h8v6h-8zM3 13h8v6H3zM13 13h8v6h-8z",
  "/players": "M7 4h10a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM10 17h4M9 8h6",
  "/displays": "M3 5h18v11H3zM9 20h6M12 16v4",
  "/walls": "M3 6h5v12H3zM9.5 6h5v12h-5zM16 6h5v12h-5z",
  "/sites": "M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  "/media": "M4 5h16v14H4zM4 15l4-4 4 4 3-3 5 5M15 9.5a1.5 1.5 0 1 0 0-.01",
  "/studio": "M4 20l4-1 11-11-3-3L5 16zM14 7l3 3",
  "/playlists": "M4 6h12M4 12h12M4 18h8M18 15v6l4-3z",
  "/schedule": "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4M8 14h3",
  "/campaigns": "M5 21V4M5 4h11l-2 4 2 4H5",
  "/conditions": "M4 8h9M17 8h3M4 16h3M11 16h9M15 5v6M9 13v6",
  "/qr": "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 14h2v2h-2zM14 18h2v2h-2zM18 18h2v2h-2zM16 16h2v2h-2z",
  "/trash": "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6",
  "/emergency": "M12 4 2.5 20h19zM12 10v4M12 17v.5",
  "/deployments": "M12 15V4M7 9l5-5 5 5M4 15v4h16v-4",
  "/reports": "M5 20V10M12 20V4M19 20v-7",
  "/users": "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21a7 7 0 0 1 14 0M17 4a4 4 0 0 1 0 7M22 21a6 6 0 0 0-4-5.6",
  "/notifications": "M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0",
  "/integrations": "M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0zM12 16v5",
  "/settings": "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z",
  "/venue": "M4 21V5l8-2 8 2v16M4 21h16M9 21v-5h6v5M8 8h2M14 8h2M8 12h2M14 12h2",
  "/ad-rules": "M4 6h16M4 12h10M4 18h6M17 15l3 3-3 3",
  "/content-rules": "M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7zM9 12l2 2 4-4",
  "/insights": "M4 19h16M6 16l4-5 3 3 5-7",
  "/polls": "M5 20V12M10 20V6M15 20v-9M20 20V9",
  "/requests": "M4 5h16v11H8l-4 4zM8 9h8M8 12h5",
  "/system": "M4 4h16v6H4zM4 14h16v6H4zM8 7h.01M8 17h.01",
  "/queues": "M5 20v-3a3 3 0 0 1 6 0v3M8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4M14 20v-2a3 3 0 0 1 6 0v2M17 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4",
  "/twin": "M3 5h18v14H3zM3 12h7M10 5v14M15 9h2v2h-2z",
  "/handoff": "M7 3h10v18H7zM10 18h4M3 9l3 3-3 3",
  "/beacons": "M12 12h.01M8.5 15.5a5 5 0 0 1 0-7M15.5 8.5a5 5 0 0 1 0 7M5.6 18.4a9 9 0 0 1 0-12.8M18.4 5.6a9 9 0 0 1 0 12.8",
  "/theme": "M12 3a9 9 0 1 0 0 18c1 0 1.5-.8 1.5-1.6 0-1.3 1-1.9 2-1.9H18a3 3 0 0 0 3-3A9 9 0 0 0 12 3zM7.5 12h.01M10 8h.01M15 8h.01",
  "/alert-routes": "M4 6h7l3 6h6M14 12l-3 6H4M17 9l3 3-3 3",
  "/history": "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 3",
};
export const Icon = ({ path }: { path: string }) => <svg viewBox="0 0 24 24" aria-hidden="true"><path d={ICON[path] || ""} /></svg>;

function useTheme(): [string, () => void] {
  const [theme, setTheme] = useState(() => localStorage.getItem("sm-look") || "light");
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem("sm-look", theme); }, [theme]);
  return [theme, () => setTheme((t) => (t === "dark" ? "light" : "dark"))];
}

const NAV: { group: string; items: { to: string; label: string; perm?: string; feature?: string }[] }[] = [
  { group: "Operate", items: [{ to: "/", label: "Dashboard" }, { to: "/monitoring", label: "Monitoring wall" }, { to: "/players", label: "Players" },
    { to: "/displays", label: "Displays" }, { to: "/walls", label: "Screen walls" }, { to: "/sites", label: "Sites and groups" },
    { to: "/venue", label: "Venue events", feature: "venue_mode" }, { to: "/twin", label: "Floor plan", feature: "twin" },
    { to: "/queues", label: "Queues and staff calls", feature: "queues" }] },
  { group: "Content", items: [{ to: "/media", label: "Media library" }, { to: "/studio", label: "Studio" }, { to: "/playlists", label: "Playlists" },
    { to: "/schedule", label: "Schedule" }, { to: "/conditions", label: "Conditions" }, { to: "/campaigns", label: "Campaigns" }, { to: "/ad-rules", label: "Advertiser rules", feature: "ad_rules" },
    { to: "/content-rules", label: "Content rules", feature: "compliance" }, { to: "/polls", label: "Live polls", feature: "interactive" },
    { to: "/requests", label: "Requests", feature: "staff" }, { to: "/handoff", label: "Phone handoff", feature: "interactive" },
    { to: "/beacons", label: "Beacons", feature: "beacons" }, { to: "/theme", label: "Theme and ambient", feature: "ambient" },
    { to: "/history", label: "Change history", feature: "history" }, { to: "/qr", label: "QR codes" }, { to: "/trash", label: "Recently deleted" }] },
  { group: "Respond", items: [{ to: "/emergency", label: "Emergency messages" }] },
  { group: "Deliver", items: [{ to: "/deployments", label: "Deployments" }, { to: "/reports", label: "Reports" }, { to: "/insights", label: "Insights", feature: "insights" }] },
  { group: "Administer", items: [{ to: "/users", label: "People", perm: "users.manage" }, { to: "/notifications", label: "Notifications", perm: "system.manage" },
    { to: "/alert-routes", label: "Alert routing", perm: "system.manage", feature: "alert_routing" }, { to: "/integrations", label: "Integrations", perm: "integrations.manage" },
    { to: "/settings", label: "Settings" }, { to: "/system", label: "System", perm: "system.manage" }] },
];

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const loc = useLocation();
  const refresh = useCallback(() => { get<Me>("/auth/me").then(setMe).catch(() => setMe(null)); }, []);
  useEffect(() => { refresh(); setUnauthorizedHandler(() => setMe(null)); }, [refresh]);
  useEffect(() => { if (me) connectEvents(); }, [me]);
  const logout = async () => { await post("/auth/logout").catch(() => undefined); setMe(null); };
  const can = (p: string) => !!me?.permissions.includes(p);

  if (loc.pathname.startsWith("/preview/")) return <PreviewLink token={loc.pathname.slice("/preview/".length)} />;
  if (loc.pathname === "/cast") return <CastGuest />;
  if (me === undefined) return null;
  if (me === null) return <Login onLogin={refresh} />;
  if (me.user.must_change_password && me.kind !== "apikey") return <PasswordGate name={me.user.display_name || me.user.username} onDone={refresh} onLogout={logout} />;
  if (me.mfa_enrol_required) return <MfaGate onDone={refresh} onLogout={logout} />;
  if (loc.pathname === "/m" || loc.pathname.startsWith("/m/")) {
    return <AuthCtx.Provider value={{ me, can, logout, refresh }}><Phone /></AuthCtx.Provider>;
  }
  if (loc.pathname.startsWith("/studio/")) {
    return <AuthCtx.Provider value={{ me, can, logout, refresh }}><FeaturesProvider><Routes><Route path="/studio/:id" element={<Studio />} /></Routes></FeaturesProvider></AuthCtx.Provider>;
  }
  return (
    <AuthCtx.Provider value={{ me, can, logout, refresh }}><FeaturesProvider><FeatureGate can={can}>{(show) => (
      <div className="shell">
        <aside className="rail">
          <div className="rail-brand"><span className="mark" aria-hidden />Signmaster</div>
          <nav aria-label="Main">
            {NAV.map((g) => (
              <div key={g.group} style={{ display: "contents" }}>
                <div className="group-label">{g.group}</div>
                {g.items.filter(show).map((i) => (
                  <NavLink key={i.to} to={i.to} end={i.to === "/"} className={i.to === "/emergency" ? "danger-link" : undefined}><Icon path={i.to} />{i.label}{i.to === "/players" && <PendingCount />}{i.to === "/emergency" && <LiveBroadcasts />}</NavLink>
                ))}
              </div>
            ))}
          </nav>
        </aside>
        <div className="main">
          <TopBar me={me} onLogout={logout} />
          <WhatsNew userId={me.user.id} />
          <QuickSearch pages={NAV.flatMap((g) => g.items).filter(show)} />
          <main className="content">
            <Routes key={loc.search}>
              <Route path="/" element={<Dashboard />} />
              <Route path="/monitoring" element={<Monitoring />} />
              <Route path="/players" element={<Players />} />
              <Route path="/displays" element={<Displays />} />
              <Route path="/sites" element={<Sites />} />
              <Route path="/media" element={<Media />} />
              <Route path="/studio" element={<StudioList />} />
              <Route path="/playlists" element={<Playlists />} />
              <Route path="/schedule" element={<Schedule />} />
              <Route path="/campaigns" element={<Campaigns />} />
              <Route path="/deployments" element={<Deployments />} />
              <Route path="/reports" element={<Reports />} />
              <Route path="/users" element={<Users />} />
              <Route path="/integrations" element={<Integrations />} />
              <Route path="/notifications" element={<Notifications />} />
              <Route path="/walls" element={<Walls />} />
              <Route path="/conditions" element={<Conditions />} />
              <Route path="/settings" element={<Settings />} />
              <Route path="/system" element={<System />} />
              <Route path="/emergency" element={<Broadcasts />} />
              <Route path="/qr" element={<QrTool />} />
              <Route path="/trash" element={<Trash />} />
              <Route path="/venue" element={<Venue />} />
              <Route path="/ad-rules" element={<AdRules />} />
              <Route path="/content-rules" element={<Compliance />} />
              <Route path="/insights" element={<Insights />} />
              <Route path="/polls" element={<Polls />} />
              <Route path="/requests" element={<Requests />} />
              <Route path="/queues" element={<Queues />} />
              <Route path="/twin" element={<Twin />} />
              <Route path="/handoff" element={<Handoff />} />
              <Route path="/beacons" element={<Beacons />} />
              <Route path="/theme" element={<ThemeAmbient />} />
              <Route path="/history" element={<History />} />
              <Route path="/alert-routes" element={<AlertRoutes />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </main>
        </div>
      </div>)}</FeatureGate></FeaturesProvider>
    </AuthCtx.Provider>
  );
}

function PendingCount() {
  const { data, reload } = useApi<any[]>("/pairing");
  useEvents((m) => { if (m.type === "pairing_pending" || (m.type === "event" && m.event === "player.paired")) reload(); }, [reload]);
  return data && data.length ? <span className="count badge tally">{data.length} waiting</span> : null;
}

function LiveBroadcasts() {
  const { data, reload } = useApi<any[]>("/broadcasts");
  useEvents((m) => { if (m.type === "event" && String(m.event).startsWith("emergency.")) reload(); }, [reload]);
  return data && data.length ? <span className="count badge fault">{data.length} live</span> : null;
}

function TopBar({ me, onLogout }: { me: Me; onLogout: () => void }) {
  const [theme, toggle] = useTheme();
  const { data: ov, reload } = useApi<any>("/monitoring/overview");
  useEffect(() => { const t = setInterval(reload, 15000); return () => clearInterval(t); }, [reload]);
  useEvents((m) => { if (m.type === "player_status" || m.type === "event") reload(); }, [reload]);
  const off = ov ? ov.players_offline : 0;
  return (
    <header className="topbar">
      <span className={`tally-lamp ${off ? "off" : ""}`}><i />{ov ? `${ov.players_online} of ${ov.players_total} players online` : "Connecting…"}</span>
      {ov?.open_alerts ? <NavLink to="/monitoring" className="badge fault">{ov.open_alerts} open alerts</NavLink> : null}
      <span className="spacer" />
      <button className="btn ghost small qs-open" onClick={() => window.dispatchEvent(new Event("sm-quick-search"))} title="Search (Ctrl+K)">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4" /></svg>Search<kbd>{/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘K" : "Ctrl K"}</kbd>
      </button>
      <NavLink to="/m" className="btn ghost small" title="Emergency messages, screens and approvals, sized for a phone">Phone view</NavLink>
      <button className="btn ghost small theme-toggle" onClick={toggle} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} title="Switch theme">
        <svg viewBox="0 0 24 24" aria-hidden="true">{theme === "dark" ? <path d="M12 3v2M12 19v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M3 12h2M19 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z" /> : <path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" />}</svg>
      </button>
      <span className="user"><span className="avatar" aria-hidden>{(me.user.display_name || me.user.username).slice(0, 1).toUpperCase()}</span>{me.user.display_name || me.user.username}<span className="badge">{me.user.role}</span></span>
      <button className="btn small" onClick={onLogout}>Sign out</button>
    </header>
  );
}
