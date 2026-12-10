import { useEffect, useMemo, useRef } from "react";
import { renderLayout } from "../../../player/src/renderer";
import { themed } from "../theme";
import "../../../player/src/renderer.css";
import { makeContext } from "./runtime";

const FRAMES = ["webpage", "youtube", "powerbi", "html", "radar", "slides", "office"];

/** A static, scaled render of a layout document (used where no saved thumbnail exists, such as built-in templates). */
export function LayoutThumb({ layout, media = [] }: { layout: { width: number; height: number; document: any; name?: string }; media?: any[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const ctx = useMemo(() => makeContext(() => ({ media, playlists: [], datasources: {}, timezone: "Australia/Brisbane" })), [media]);
  useEffect(() => {
    if (!ref.current || !layout.document) return;
    // Skip timelines and entry animations so the thumbnail shows the finished design.
    const doc = { ...layout.document, elements: (layout.document.elements || []).map((e: any) => ({ ...e, animation: undefined, timeline: undefined, type: FRAMES.includes(e.type) ? "shape" : e.type, style: FRAMES.includes(e.type) ? { fill: "rgba(255,255,255,.12)" } : e.style })) };
    const slide = renderLayout(ctx, { id: 0, name: layout.name || "", width: layout.width, height: layout.height, duration_ms: 0, document: themed(doc) });
    ref.current.innerHTML = "";
    ref.current.appendChild(slide.el);
    return () => slide.dispose();
  }, [layout, ctx]);
  return <div ref={ref} className="layout-thumb" aria-hidden />;
}
