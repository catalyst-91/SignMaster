import { useCallback, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { connectEvents, get, post, setUnauthorizedHandler, useApi, useEvents } from "./api";
import { AuthCtx, Me } from "./auth";
import Login from "./pages/Login";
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

const NAV: { group: string; items: { to: string; label: string; perm?: string }[] }[] = [
  { group: "Operate", items: [{ to: "/", label: "Dashboard" }, { to: "/monitoring", label: "Monitoring wall" }, { to: "/players", label: "Players" },
    { to: "/displays", label: "Displays" }, { to: "/sites", label: "Sites and groups" }] },
  { group: "Content", items: [{ to: "/media", label: "Media library" }, { to: "/studio", label: "Studio" }, { to: "/playlists", label: "Playlists" },
    { to: "/schedule", label: "Schedule" }, { to: "/campaigns", label: "Campaigns" }] },
  { group: "Deliver", items: [{ to: "/deployments", label: "Deployments" }, { to: "/reports", label: "Reports" }] },
  { group: "Administer", items: [{ to: "/users", label: "Users", perm: "users.manage" }, { to: "/integrations", label: "Integrations", perm: "integrations.manage" },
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

  if (me === undefined) return null;
  if (me === null) return <Login onLogin={refresh} />;
  if (loc.pathname.startsWith("/studio/")) {
    return <AuthCtx.Provider value={{ me, can, logout, refresh }}><Routes><Route path="/studio/:id" element={<Studio />} /></Routes></AuthCtx.Provider>;
  }
  return (
    <AuthCtx.Provider value={{ me, can, logout, refresh }}>
      <div className="shell">
        <aside className="rail">
          <div className="rail-brand"><span className="mark" aria-hidden />SIGNMASTER</div>
          <nav aria-label="Main">
            {NAV.map((g) => (
              <div key={g.group} style={{ display: "contents" }}>
                <div className="group-label">{g.group}</div>
                {g.items.filter((i) => !i.perm || can(i.perm)).map((i) => (
                  <NavLink key={i.to} to={i.to} end={i.to === "/"}>{i.label}{i.to === "/players" && <PendingCount />}</NavLink>
                ))}
              </div>
            ))}
          </nav>
        </aside>
        <div className="main">
          <TopBar me={me} onLogout={logout} />
          <main className="content">
            <Routes>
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
              <Route path="/settings" element={<Settings />} />
              <Route path="/system" element={<System />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </main>
        </div>
      </div>
    </AuthCtx.Provider>
  );
}

function PendingCount() {
  const { data, reload } = useApi<any[]>("/pairing");
  useEvents((m) => { if (m.type === "pairing_pending" || (m.type === "event" && m.event === "player.paired")) reload(); }, [reload]);
  return data && data.length ? <span className="count badge tally">{data.length} waiting</span> : null;
}

function TopBar({ me, onLogout }: { me: Me; onLogout: () => void }) {
  const { data: ov, reload } = useApi<any>("/monitoring/overview");
  useEffect(() => { const t = setInterval(reload, 15000); return () => clearInterval(t); }, [reload]);
  useEvents((m) => { if (m.type === "player_status" || m.type === "event") reload(); }, [reload]);
  const off = ov ? ov.players_offline : 0;
  return (
    <header className="topbar">
      <span className={`tally-lamp ${off ? "off" : ""}`}><i />{ov ? `${ov.players_online} of ${ov.players_total} players online` : "Connecting…"}</span>
      {ov?.open_alerts ? <NavLink to="/monitoring" className="badge fault">{ov.open_alerts} open alerts</NavLink> : null}
      <span className="spacer" />
      <span className="muted">{me.user.display_name || me.user.username} ({me.user.role})</span>
      <button className="btn small" onClick={onLogout}>Sign out</button>
    </header>
  );
}
