/** Original GLSL for the narrative scene. Procedural only: no textures, no external assets. */

export const flowVertex = /* glsl */ `
attribute vec3 aSeed;
uniform float uTime;
uniform float uBoundaryX;
uniform float uPixelRatio;
uniform float uIntensity;
varying float vClass;   // 0 approaching, 1 passed, 2 denied, 3 held
varying float vAlpha;

float hash(float n) { return fract(sin(n * 127.1) * 43758.5453123); }

void main() {
  float speed = 0.5 + 0.7 * aSeed.z;
  float t = fract(aSeed.z * 7.0 + uTime * speed * 0.06);
  float x = mix(-15.0, 15.0, t);
  vec3 p = vec3(x, (aSeed.x - 0.5) * 9.0, (aSeed.y - 0.5) * 9.0);
  p.y += sin(uTime * 0.7 + aSeed.y * 6.2831 + x * 0.35) * 0.4;
  p.z += cos(uTime * 0.55 + aSeed.x * 6.2831 + x * 0.3) * 0.4;

  float cls = hash(aSeed.x * 91.7 + aSeed.y * 13.3 + aSeed.z * 5.1);
  float d = x - uBoundaryX;
  float state = 0.0;
  float alpha = 0.55;

  if (d > 0.0) {
    if (cls > 0.62) {
      // authorized: converge through a narrow aperture, then widen again
      float k = smoothstep(0.0, 3.0, d);
      p.y = mix(p.y * 0.12, p.y, k);
      p.z = mix(p.z * 0.12, p.z, k);
      state = 1.0;
      alpha = 0.9;
    } else if (cls > 0.32) {
      // held: slow down against the boundary and pool there
      p.x = uBoundaryX + 0.25 + (1.0 - exp(-d * 0.6)) * 0.9;
      p.y += sin(uTime * 2.0 + aSeed.x * 40.0) * 0.12;
      state = 3.0;
      alpha = 0.8;
    } else {
      // denied: scatter and fade within a short distance
      float k = clamp(d / 3.0, 0.0, 1.0);
      p += (vec3(hash(aSeed.x * 3.0), hash(aSeed.y * 5.0), hash(aSeed.z * 9.0)) - 0.5) * 6.0 * k;
      p.x = uBoundaryX + d * (1.0 - k) * 0.6;
      state = 2.0;
      alpha = (1.0 - k) * 0.85;
    }
  }
  vClass = state;
  vAlpha = alpha * uIntensity;
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  gl_Position = projectionMatrix * mv;
  // Fine telemetry streams: small points, capped so nothing reads as a blob behind text.
  gl_PointSize = clamp(uPixelRatio * (1.3 + 1.9 * aSeed.z) * (13.0 / -mv.z), 1.0, 6.5);
}
`;

export const flowFragment = /* glsl */ `
precision mediump float;
varying float vClass;
varying float vAlpha;
void main() {
  vec2 c = gl_PointCoord - 0.5;
  float r = length(c);
  if (r > 0.5) discard;
  float soft = smoothstep(0.5, 0.12, r);
  float core = smoothstep(0.22, 0.0, r);  // bright centre for a luminous trail
  vec3 col = vec3(0.6, 0.72, 0.9);
  if (vClass > 0.5 && vClass < 1.5) col = vec3(0.22, 0.74, 0.97);
  else if (vClass > 1.5 && vClass < 2.5) col = vec3(1.0, 0.36, 0.48);
  else if (vClass > 2.5) col = vec3(1.0, 0.76, 0.37);
  gl_FragColor = vec4(col * (1.0 + 0.8 * core), min(1.0, (soft * 0.85 + core * 0.5) * vAlpha));
}
`;

export const boundaryVertex = /* glsl */ `
varying vec2 vUv;
varying vec3 vNormalW;
varying vec3 vViewDir;
void main() {
  vUv = uv;
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vNormalW = normalize(mat3(modelMatrix) * normal);
  vViewDir = normalize(cameraPosition - wp.xyz);
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`;

export const boundaryFragment = /* glsl */ `
precision mediump float;
uniform float uTime;
uniform float uStrength;
varying vec2 vUv;
varying vec3 vNormalW;
varying vec3 vViewDir;
void main() {
  vec2 g = abs(fract(vUv * vec2(24.0, 16.0)) - 0.5);
  float grid = smoothstep(0.485, 0.5, max(g.x, g.y));
  float fres = pow(1.0 - abs(dot(normalize(vNormalW), normalize(vViewDir))), 2.0);
  float ripple = 0.5 + 0.5 * sin(length(vUv - 0.5) * 38.0 - uTime * 1.6);
  float edge = smoothstep(0.0, 0.08, vUv.x) * smoothstep(1.0, 0.92, vUv.x) *
               smoothstep(0.0, 0.08, vUv.y) * smoothstep(1.0, 0.92, vUv.y);
  float a = (0.08 + grid * 0.9 + fres * 0.9 + ripple * 0.08) * edge * uStrength;
  vec3 c = mix(vec3(0.22, 0.74, 0.97), vec3(0.2, 0.83, 0.6), vUv.y);  // sky to emerald
  gl_FragColor = vec4(c * (0.9 + 0.45 * ripple), min(1.0, a));
}
`;
