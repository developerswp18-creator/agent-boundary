# Cinematic Narrative Site: Design

Stack (ADR 0002, versions resolved in CI, unbuilt): Next.js App Router, React, Three.js, `@react-three/fiber`, `@react-three/drei` (used sparingly), GSAP with ScrollTrigger, Lenis, Tailwind. Unverified: browser behavior and performance of this stack together. Task T-NR-01 establishes it.

## 1. Architecture

```
app/(site)/page.tsx            server component: copy, module status (from build-time data)
components/scene/SceneRoot     client, dynamic import (no SSR), owns the single Canvas
components/scene/rig/          camera rig driven by a normalized scroll progress value p in [0,1]
components/scene/layers/       FieldLayer (tool lattice), BoundaryLayer (shader surface), FlowLayer (GPU particles), ChainLayer (hash links), ModulesLayer
shaders/*.glsl                 vertex and fragment sources, imported as strings
lib/scroll.ts                  Lenis plus ScrollTrigger bridge, publishes p
lib/quality.ts                 adaptive quality controller
lib/capabilities.generated.ts  generated from docs/product/capability-matrix.md at build
```

One `Canvas`, one render loop, `frameloop="demand"` when the page is idle or reduced motion is set. Scene objects are driven by `p` and time uniforms. No per-section Canvas, so transitions are continuous (NR-R01).

## 2. Camera choreography

A camera path is a `CatmullRomCurve3` through authored waypoints, with a second curve for look-at targets. `p` maps to curve parameter with easing per beat. ScrollTrigger scrubs a timeline that sets `p`, and Lenis provides smoothing. Text beats are DOM elements pinned to scroll ranges, positioned in normal document flow so they remain real, selectable, screen-reader readable text.

## 3. Shaders and particles

- **BoundaryLayer:** a plane or lattice with a fragment shader: signed-distance based ripples from flow impact points, Fresnel rim, procedural noise displacement, additive glow. Uniforms: `uTime`, `uProgress`, `uImpacts[N]`.
- **FlowLayer:** particles stored in `DataTexture` or attributes, advanced in the vertex shader with analytic curl-noise flow (no CPU per-particle updates). Three behaviors by state uniform: pass (through aperture), dissipate (fade and scatter), hold (slow at gate). Particle count adaptive: 100k, 40k, 15k tiers.
- **ChainLayer:** instanced box links with emissive shading, hash text is not rendered as fake data.
- **Lighting:** physically inspired: one key directional light, hemisphere ambient, emissive materials with tone mapping (ACES), bloom only on the high tier. Color management in sRGB output, linear workflow.

All visuals are procedural. Shaders are original code in the repository.

## 4. Adaptive quality

`quality.ts` samples frame time over a rolling window using `requestAnimationFrame` deltas. Tiers high, medium, low, off. Downgrade after 30 frames over budget (default 20 ms), upgrade only after a sustained window under budget with hysteresis. DPR cap by tier. Pause rendering when the canvas is offscreen (IntersectionObserver) or the tab is hidden. Tier choices are logged to the console only in development.

## 5. Reduced motion and fallbacks

- `prefers-reduced-motion: reduce` or an in-page toggle (persisted) switches to: Lenis disabled, no camera animation, one static composed render (a single frame at selected `p` values per beat, rendered by the same scene with `frameloop="never"` and invalidated on beat change, or a pre-rendered poster generated from the scene by a build script in the repository), copy unchanged.
- No WebGL or context loss: `<noscript>` and runtime detection show a CSS and SVG layout with the same copy and structure, no canvas. Context-loss handler stops the loop and swaps to the fallback.
- Keyboard: skip link to main content, beats are headings with landmarks, "pause animation" control, focus never trapped by the canvas (canvas is `aria-hidden` and decorative, with a text description in the page).

## 6. Honesty controls

- A persistent small label: "Illustrative visualization. Not live data."
- Module status chips come from the generated file. Allowed values: `planned`, `in progress`, `verified`. A build step fails if a chip says `verified` while the matrix says otherwise (it derives from it).
- No network requests to operational API paths from the narrative (checked by Playwright request interception, NR-04).

## 7. Performance and budgets

Budgets are proposals to be measured, not claims: JS payload for the route under 350 KB gzip excluding Three.js chunk, Three.js loaded lazily after first paint, Largest Contentful Paint from text content not canvas, frame time target 16.7 ms on the high tier on mid-range hardware. NR-05 requires a committed measurement report (device, browser, method, results) before any performance claim appears in docs or UI.

## 8. Resource disposal

On unmount: dispose geometries, materials, textures, render targets, remove event listeners, kill GSAP timelines and ScrollTrigger instances, destroy Lenis. A test reads `renderer.info.memory` before and after mount and unmount cycles (NR-06).

## 9. Security

No third-party scripts. Fonts self-hosted with proper licenses (selection recorded in the design system when approved). CSP compatible. Links to the repository use `rel="noopener noreferrer"`.

## 10. Failure modes

Shader compile failure: caught, fallback. Low memory: tier drops, then off. Slow device: low tier. Browser without `EXT_color_buffer_float` or needed extensions: use non-float paths or fallback.

## 11. Test plan

NR-01 Playwright with `reducedMotion: 'reduce'` and toggle, assert no canvas animation frames (frame counter exposed in test mode) and content parity of headings. NR-02 launch Chromium with WebGL disabled flag. NR-03 keyboard-only traversal script, axe. NR-04 request interception and visible label assertion. NR-05 frame time capture via `PerformanceObserver` and rAF deltas across a scripted scroll, results written to a report file. NR-06 mount and unmount cycles with memory counts. Visual snapshots at fixed `p` values for regression (with tolerance, labeled as visual regression, not correctness).
