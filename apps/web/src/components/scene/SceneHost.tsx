"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import type { ModuleChip } from "./Scene";

const Scene = dynamic(() => import("./Scene"), { ssr: false });

function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

type Mode = "pending" | "webgl" | "static";

/** Chooses the animated scene or the static alternative. Both carry the same information. */
export function SceneHost({ modules }: { modules: ModuleChip[] }) {
  const [mode, setMode] = useState<Mode>("pending");
  const [paused, setPaused] = useState(false);
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const stored = window.localStorage.getItem("ab-motion");
    const wantsReduced = stored ? stored === "reduced" : mq.matches;
    setReduced(wantsReduced);
    setMode(wantsReduced || !webglAvailable() ? "static" : "webgl");
    const onChange = () => { if (!window.localStorage.getItem("ab-motion")) { setReduced(mq.matches); setMode(mq.matches || !webglAvailable() ? "static" : "webgl"); } };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  function setMotion(next: "full" | "reduced") {
    window.localStorage.setItem("ab-motion", next);
    setReduced(next === "reduced");
    setMode(next === "reduced" || !webglAvailable() ? "static" : "webgl");
  }

  return (
    <>
      <div className="stage" data-mode={mode} aria-hidden={mode === "webgl"}>
        {mode === "webgl" && <Scene modules={modules} paused={paused} onContextLost={() => setMode("static")} />}
        {mode === "static" && <StaticDiagram />}
      </div>
      <div className="controls">
        <span className="label" data-testid="illustrative-label">Illustrative visualization. Not live data.</span>
        {mode === "webgl" && <button onClick={() => setPaused((p) => !p)} aria-pressed={paused}>{paused ? "Resume animation" : "Pause animation"}</button>}
        <button onClick={() => setMotion(reduced ? "full" : "reduced")} aria-pressed={reduced}>{reduced ? "Enable motion" : "Reduce motion"}</button>
      </div>
    </>
  );
}

function StaticDiagram() {
  return (
    <svg className="static-diagram" viewBox="0 0 960 360" role="img"
      aria-label="Diagram: an agent sends tool calls to the boundary. Authorized calls reach the tools. Denied calls stop. Every decision is recorded in a hash-chained ledger.">
      <rect width="960" height="360" fill="#06080c" />
      <g stroke="#243040"><path d="M0 60h960M0 120h960M0 180h960M0 240h960M0 300h960" /></g>
      <rect x="40" y="130" width="150" height="100" rx="10" fill="#0c1118" stroke="#93a2b5" />
      <text x="115" y="185" fill="#e8eef6" textAnchor="middle" fontSize="18">Agent</text>
      <path d="M190 180h250" stroke="#93a2b5" strokeWidth="2" />
      <rect x="440" y="40" width="10" height="280" fill="#5ef2ff" opacity="0.8" />
      <text x="445" y="30" fill="#5ef2ff" textAnchor="middle" fontSize="16">Boundary</text>
      <path d="M450 150h210" stroke="#5ef2ff" strokeWidth="3" />
      <text x="555" y="140" fill="#5ef2ff" textAnchor="middle" fontSize="14">authorized</text>
      <path d="M450 200h60" stroke="#ff5d7a" strokeWidth="3" /><path d="M510 190l14 20m0-20l-14 20" stroke="#ff5d7a" strokeWidth="3" />
      <text x="490" y="232" fill="#ff5d7a" textAnchor="middle" fontSize="14">denied</text>
      <path d="M450 260h60" stroke="#ffc15e" strokeWidth="3" strokeDasharray="6 5" />
      <text x="490" y="284" fill="#ffc15e" textAnchor="middle" fontSize="14">held for approval</text>
      <rect x="670" y="110" width="150" height="80" rx="10" fill="#0c1118" stroke="#5ef2ff" />
      <text x="745" y="156" fill="#e8eef6" textAnchor="middle" fontSize="18">Tools</text>
      <g fill="#10222a" stroke="#5ef2ff">{[0, 1, 2, 3, 4, 5].map((i) => <rect key={i} x={560 + i * 56} y="310" width="40" height="30" rx="4" />)}</g>
      <text x="480" y="352" fill="#93a2b5" textAnchor="middle" fontSize="13">hash-chained evidence ledger</text>
    </svg>
  );
}
