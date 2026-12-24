"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { boundaryFragment, boundaryVertex, flowFragment, flowVertex } from "./shaders";

export type ModuleChip = { id: string; status: string };

const TIERS = [15000, 40000, 90000] as const;
const BOUNDARY_X = 0;

function useProgress(): React.RefObject<number> {
  const p = useRef(0);
  useEffect(() => {
    const onScroll = () => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      p.current = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    };
  }, []);
  return p;
}

const camPath = new THREE.CatmullRomCurve3([
  new THREE.Vector3(-17, 3.5, 15),
  new THREE.Vector3(-7, 2, 11),
  new THREE.Vector3(-1, 0.5, 9),
  new THREE.Vector3(7, -1, 9.5),
  new THREE.Vector3(12, 3, 12),
  new THREE.Vector3(3, 7, 16),
]);
const lookPath = new THREE.CatmullRomCurve3([
  new THREE.Vector3(-4, 0, 0),
  new THREE.Vector3(-1, 0, 0),
  new THREE.Vector3(1, 0, 0),
  new THREE.Vector3(6, -1, 0),
  new THREE.Vector3(9, 0, 0),
  new THREE.Vector3(2, 0, 0),
]);
const ease = (t: number) => t * t * (3 - 2 * t);

function CameraRig({ progress }: { progress: React.RefObject<number> }) {
  const smooth = useRef(0);
  const pos = useMemo(() => new THREE.Vector3(), []);
  const look = useMemo(() => new THREE.Vector3(), []);
  const { size, camera } = useThree();
  // On wide viewports the sculpture sits right of the editorial column: shift the projection
  // window, not the world, so the camera choreography is unchanged.
  useEffect(() => {
    const cam = camera as THREE.PerspectiveCamera;
    if (size.width >= 900) cam.setViewOffset(size.width, size.height, -Math.round(size.width * 0.2), 0, size.width, size.height);
    else cam.clearViewOffset();
    cam.updateProjectionMatrix();
  }, [size.width, size.height, camera]);
  useFrame(({ camera: cam, clock }, delta) => {
    smooth.current = THREE.MathUtils.damp(smooth.current, progress.current ?? 0, 3.5, delta);
    const t = ease(smooth.current);
    camPath.getPoint(t, pos);
    lookPath.getPoint(smooth.current, look);
    // slow, small orbit for parallax depth
    pos.x += Math.sin(clock.elapsedTime * 0.12) * 0.6;
    pos.y += Math.cos(clock.elapsedTime * 0.1) * 0.35;
    cam.position.copy(pos);
    cam.lookAt(look);
  });
  return null;
}

/** 0..1 for a scroll window with soft edges: rises over [a, a+f], falls over [b-f, b]. */
const band = (p: number, a: number, b: number, f = 0.08) =>
  THREE.MathUtils.clamp((p - a) / f, 0, 1) * THREE.MathUtils.clamp((b - p) / f, 0, 1);

function glow(color: string, opacity = 1) {
  return new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, blending: THREE.AdditiveBlending });
}

/** Section 1: the zero-trust boundary ring the streams pass through. */
function BoundaryRing({ progress }: { progress: React.RefObject<number> }) {
  const g = useRef<THREE.Group>(null);
  const mats = useMemo(() => [glow("#38bdf8", 1), glow("#34d399", 0.7), glow("#38bdf8", 0.8), glow("#38bdf8", 0.16)], []);
  const peak = useMemo(() => [1, 0.7, 0.8, 0.16], []);
  useEffect(() => () => mats.forEach((m) => m.dispose()), [mats]);
  useFrame(({ clock }) => {
    if (!g.current) return;
    const k = band(progress.current ?? 0, -0.2, 0.36, 0.12);
    g.current.visible = k > 0.01;
    const pulse = 0.85 + 0.15 * Math.sin(clock.elapsedTime * 1.4);
    mats.forEach((m, i) => { m.opacity = peak[i]! * k * (i === 3 ? pulse : 1); });
    const t = clock.elapsedTime;
    g.current.children[0]!.rotation.z = t * 0.25;
    g.current.children[1]!.rotation.z = -t * 0.12;
    g.current.children[2]!.rotation.z = t * 0.4;
  });
  return (
    <group ref={g} position={[BOUNDARY_X, 0, 0]} rotation={[0, Math.PI / 2, 0]}>
      <mesh material={mats[0]}><torusGeometry args={[4.6, 0.05, 10, 180]} /></mesh>
      <mesh material={mats[1]}><torusGeometry args={[5.15, 0.03, 8, 180, Math.PI * 1.6]} /></mesh>
      <mesh material={mats[2]}><torusGeometry args={[4.15, 0.04, 8, 72, Math.PI * 0.45]} /></mesh>
      <mesh material={mats[3]}><torusGeometry args={[4.6, 0.32, 12, 180]} /></mesh>
    </group>
  );
}

/** Section 2: containment rings and a polyhedral shield that lock into alignment. */
function Containment({ progress }: { progress: React.RefObject<number> }) {
  const g = useRef<THREE.Group>(null);
  const rings = useRef<(THREE.Mesh | null)[]>([]);
  const shield = useRef<THREE.Mesh>(null);
  const mats = useMemo(() => {
    const wire = glow("#5ef2ff", 0.35);
    wire.wireframe = true;
    return [glow("#38bdf8", 1), glow("#34d399", 0.85), glow("#38bdf8", 0.75), wire, glow("#34d399", 0.55)];
  }, []);
  useEffect(() => () => mats.forEach((m) => m.dispose()), [mats]);
  const start = useMemo(() => [[1.1, 0.4, 0.2], [-0.7, 1.2, -0.5], [0.3, -0.9, 1.3]] as const, []);
  useFrame(({ clock }, delta) => {
    if (!g.current) return;
    const p = progress.current ?? 0;
    const k = band(p, 0.22, 0.62);
    g.current.visible = k > 0.01;
    // alignment: 0 = scattered, 1 = locked (all rings coplanar facing the viewer)
    const lock = THREE.MathUtils.smoothstep(p, 0.3, 0.48);
    rings.current.forEach((r, i) => {
      if (!r) return;
      const s0 = start[i]!;
      const spin = (1 - lock) * clock.elapsedTime * (0.3 + i * 0.15);
      r.rotation.set(s0[0] * (1 - lock) + spin, s0[1] * (1 - lock), s0[2] * (1 - lock));
    });
    mats.forEach((m, i) => { m.opacity = k * [1, 0.85, 0.75, 0.7, 0.55][i]! * (i === 4 ? 0.6 + 0.4 * lock : 1); });
    if (shield.current) {
      shield.current.rotation.y += delta * (0.4 - 0.3 * lock);
      shield.current.scale.setScalar(0.8 + 0.4 * lock);
    }
  });
  return (
    <group ref={g} position={[4, -0.5, 0]}>
      {[1.4, 2.1, 2.8].map((r, i) => (
        <mesh key={r} ref={(m) => { rings.current[i] = m; }} material={mats[i]}>
          <torusGeometry args={[r, 0.045, 10, 160]} />
        </mesh>
      ))}
      <mesh ref={shield} material={mats[3]}>
        <icosahedronGeometry args={[0.85, 1]} />
      </mesh>
      <mesh material={mats[4]}>
        <icosahedronGeometry args={[0.42, 2]} />
      </mesh>
    </group>
  );
}

function Flow({ count, progress }: { count: number; progress: React.RefObject<number> }) {
  const mat = useRef<THREE.ShaderMaterial>(null);
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const seeds = new Float32Array(count * 3);
    for (let i = 0; i < seeds.length; i++) seeds[i] = Math.random();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
    g.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 3));
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 40);
    return g;
  }, [count]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  const uniforms = useMemo(
    () => ({ uTime: { value: 0 }, uBoundaryX: { value: BOUNDARY_X }, uPixelRatio: { value: 1 }, uIntensity: { value: 1 } }),
    [],
  );
  useFrame(({ clock, gl }) => {
    uniforms.uTime.value = clock.elapsedTime;
    uniforms.uPixelRatio.value = gl.getPixelRatio();
    uniforms.uIntensity.value = 0.6 + 0.35 * Math.min(1, (progress.current ?? 0) * 3);
  });
  return (
    <points geometry={geometry} frustumCulled={false}>
      <shaderMaterial
        ref={mat}
        vertexShader={flowVertex}
        fragmentShader={flowFragment}
        uniforms={uniforms}
        transparent
        depthWrite={false}
        blending={THREE.AdditiveBlending}
      />
    </points>
  );
}

function Boundary({ progress }: { progress: React.RefObject<number> }) {
  const uniforms = useMemo(() => ({ uTime: { value: 0 }, uStrength: { value: 0 } }), []);
  useFrame(({ clock }) => {
    uniforms.uTime.value = clock.elapsedTime;
    uniforms.uStrength.value = THREE.MathUtils.clamp(((progress.current ?? 0) - 0.08) * 6, 0.15, 1);
  });
  return (
    <mesh position={[BOUNDARY_X, 0, 0]} rotation={[0, Math.PI / 2, 0]}>
      <planeGeometry args={[11, 11, 1, 1]} />
      <shaderMaterial vertexShader={boundaryVertex} fragmentShader={boundaryFragment} uniforms={uniforms}
        transparent depthWrite={false} side={THREE.DoubleSide} blending={THREE.AdditiveBlending} />
    </mesh>
  );
}

const STATUS_COLOR: Record<string, string> = { planned: "#3a4658", "in progress": "#ffc15e", "backend verified": "#5ef2ff" };

const LINKS = 18;

function ChainAndModules({ modules, progress }: { modules: ModuleChip[]; progress: React.RefObject<number> }) {
  const group = useRef<THREE.Group>(null);
  const links = useMemo(() => Array.from({ length: LINKS }, (_, i) => i), []);
  const nodeMats = useMemo(() => links.map((i) => new THREE.MeshStandardMaterial({ color: "#0c1a22", emissive: i % 3 === 2 ? "#34d399" : "#38bdf8", emissiveIntensity: 0.12, roughness: 0.25, metalness: 0.5 })), [links]);
  const line = useMemo(() => {
    const pts = links.map((i) => new THREE.Vector3((i - 8.5) * 0.62, Math.sin(i * 0.5) * 0.35, 0));
    return new THREE.BufferGeometry().setFromPoints(pts);
  }, [links]);
  const lineMat = useMemo(() => new THREE.LineBasicMaterial({ color: "#38bdf8", transparent: true, opacity: 0.4, blending: THREE.AdditiveBlending, depthWrite: false }), []);
  const chainLine = useMemo(() => new THREE.Line(line, lineMat), [line, lineMat]);
  useEffect(() => () => { nodeMats.forEach((m) => m.dispose()); line.dispose(); lineMat.dispose(); }, [nodeMats, line, lineMat]);
  useFrame(({ clock }) => {
    const p = progress.current ?? 0;
    if (!group.current) return;
    const k = THREE.MathUtils.clamp((p - 0.55) * 4, 0, 1);
    group.current.visible = k > 0.01;
    group.current.scale.setScalar(0.4 + 0.6 * k);
    group.current.rotation.y = Math.sin(clock.elapsedTime * 0.08) * 0.35;
    // links light up one after another as the reader scrolls through the ledger section
    const lit = THREE.MathUtils.clamp((p - 0.58) / 0.3, 0, 1) * LINKS;
    nodeMats.forEach((m, i) => {
      const on = THREE.MathUtils.clamp(lit - i, 0, 1);
      m.emissiveIntensity = 0.12 + 1.8 * on + (on > 0 && on < 1 ? 1.0 : 0);
    });
    lineMat.opacity = 0.25 + 0.65 * (lit / LINKS);
  });
  return (
    <group ref={group} position={[9, -2.2, 0]}>
      <primitive object={chainLine} />
      {links.map((i) => (
        <mesh key={i} position={[(i - 8.5) * 0.62, Math.sin(i * 0.5) * 0.35, 0]} rotation={[0.3 * i, 0.5 * i, 0]} material={nodeMats[i]}>
          <octahedronGeometry args={[0.24, 0]} />
        </mesh>
      ))}
      {modules.map((m, i) => {
        const a = (i / modules.length) * Math.PI * 2;
        const c = STATUS_COLOR[m.status] ?? "#3a4658";
        return (
          <mesh key={m.id} position={[Math.cos(a) * 4, 3.6 + Math.sin(a) * 1.3, Math.sin(a) * 2]}>
            <octahedronGeometry args={[0.32, 0]} />
            <meshStandardMaterial color={c} emissive={c} emissiveIntensity={m.status === "planned" ? 0.18 : 0.95} roughness={0.4} />
          </mesh>
        );
      })}
    </group>
  );
}

/** Measures real frame time and moves between quality tiers (NR-05). */
function Quality({ tier, setTier }: { tier: number; setTier: (n: number) => void }) {
  const acc = useRef({ t: 0, n: 0, good: 0 });
  useFrame((_, delta) => {
    const a = acc.current;
    a.t += delta;
    a.n += 1;
    if (a.n < 90) return;
    const avg = a.t / a.n;
    a.t = 0;
    a.n = 0;
    if (avg > 0.024 && tier > 0) { a.good = 0; setTier(tier - 1); }
    else if (avg < 0.0145 && tier < 2) { a.good += 1; if (a.good >= 3) { a.good = 0; setTier(tier + 1); } }
    else a.good = 0;
  });
  return null;
}

function Visibility({ onChange }: { onChange: (visible: boolean) => void }) {
  const { gl } = useThree();
  useEffect(() => {
    const el = gl.domElement;
    const io = new IntersectionObserver(([e]) => onChange(!!e?.isIntersecting));
    io.observe(el);
    const vis = () => onChange(!document.hidden);
    document.addEventListener("visibilitychange", vis);
    return () => { io.disconnect(); document.removeEventListener("visibilitychange", vis); };
  }, [gl, onChange]);
  return null;
}

export default function Scene({ modules, paused, onContextLost }: { modules: ModuleChip[]; paused: boolean; onContextLost: () => void }) {
  const progress = useProgress();
  const [tier, setTier] = useState(1);
  const [visible, setVisible] = useState(true);
  return (
    <Canvas
      data-testid="scene-canvas"
      data-tier={tier}
      aria-hidden="true"
      frameloop={paused || !visible ? "never" : "always"}
      dpr={[1, tier === 2 ? 1.75 : tier === 1 ? 1.25 : 1]}
      gl={{ antialias: false, powerPreference: "high-performance", toneMapping: THREE.ACESFilmicToneMapping }}
      camera={{ fov: 50, near: 0.1, far: 120, position: [-17, 3.5, 15] }}
      onCreated={({ gl }) => {
        gl.setClearColor("#06080c");
        gl.domElement.addEventListener("webglcontextlost", (e) => { e.preventDefault(); onContextLost(); });
      }}
    >
      <hemisphereLight args={["#7aa7ff", "#06080c", 0.55]} />
      <directionalLight position={[6, 8, 6]} intensity={1.1} color="#cfe9ff" />
      <pointLight position={[9, -1, 3]} intensity={42} color="#38bdf8" distance={20} />
      <pointLight position={[4, 2, 4]} intensity={18} color="#34d399" distance={14} />
      <CameraRig progress={progress} />
      <Flow count={TIERS[tier] ?? TIERS[1]} progress={progress} />
      <Boundary progress={progress} />
      <BoundaryRing progress={progress} />
      <Containment progress={progress} />
      <ChainAndModules modules={modules} progress={progress} />
      <Quality tier={tier} setTier={setTier} />
      <Visibility onChange={setVisible} />
    </Canvas>
  );
}
