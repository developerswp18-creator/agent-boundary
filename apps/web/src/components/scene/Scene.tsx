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
  useFrame(({ camera }, delta) => {
    smooth.current = THREE.MathUtils.damp(smooth.current, progress.current ?? 0, 3.5, delta);
    const t = ease(smooth.current);
    camPath.getPoint(t, pos);
    lookPath.getPoint(smooth.current, look);
    camera.position.copy(pos);
    camera.lookAt(look);
  });
  return null;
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
    uniforms.uIntensity.value = 0.55 + 0.45 * Math.min(1, (progress.current ?? 0) * 3);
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

function ChainAndModules({ modules, progress }: { modules: ModuleChip[]; progress: React.RefObject<number> }) {
  const group = useRef<THREE.Group>(null);
  const links = useMemo(() => Array.from({ length: 18 }, (_, i) => i), []);
  useFrame(({ clock }) => {
    const p = progress.current ?? 0;
    if (!group.current) return;
    const k = THREE.MathUtils.clamp((p - 0.55) * 4, 0, 1);
    group.current.visible = k > 0.01;
    group.current.scale.setScalar(0.4 + 0.6 * k);
    group.current.rotation.y = clock.elapsedTime * 0.08;
  });
  return (
    <group ref={group} position={[9, -2.2, 0]}>
      {links.map((i) => (
        <mesh key={i} position={[(i - 8.5) * 0.62, Math.sin(i * 0.5) * 0.35, 0]} rotation={[0.3 * i, 0.5 * i, 0]}>
          <boxGeometry args={[0.38, 0.38, 0.38]} />
          <meshStandardMaterial color="#10222a" emissive="#5ef2ff" emissiveIntensity={0.85} roughness={0.35} metalness={0.4} />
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
      <pointLight position={[9, -1, 3]} intensity={30} color="#5ef2ff" distance={18} />
      <CameraRig progress={progress} />
      <Flow count={TIERS[tier] ?? TIERS[1]} progress={progress} />
      <Boundary progress={progress} />
      <ChainAndModules modules={modules} progress={progress} />
      <Quality tier={tier} setTier={setTier} />
      <Visibility onChange={setVisible} />
    </Canvas>
  );
}
