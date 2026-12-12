// Optional features switched on under Settings > Advanced. Menus and pages for a feature appear
// only while it is on; the server hides its routes too.
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { get, useEvents } from "./api";

export type Feature = { name: string; title: string; description: string; group: string; enabled: boolean; on_for_everyone?: boolean; hidden_for_you?: boolean };
type Ctx = { list: Feature[]; on: (name: string) => boolean; reload: () => void };
const FeaturesCtx = createContext<Ctx>({ list: [], on: () => false, reload: () => undefined });

export function FeaturesProvider({ children }: { children: React.ReactNode }) {
  const [list, setList] = useState<Feature[]>([]);
  const reload = useCallback(() => { get<Feature[]>("/system/features").then(setList).catch(() => undefined); }, []);
  useEffect(() => { reload(); }, [reload]);
  useEvents((m) => { if (m.type === "event" && m.event === "features_changed") reload(); }, [reload]);
  const on = (name: string) => !!list.find((f) => f.name === name && f.enabled);
  return <FeaturesCtx.Provider value={{ list, on, reload }}>{children}</FeaturesCtx.Provider>;
}
export const useFeatures = () => useContext(FeaturesCtx);
