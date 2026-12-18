---
inclusion: fileMatch
fileMatchPattern: ["apps/web/**", "packages/ui/**", "**/*.tsx", "**/*.css", "**/*.glsl", "**/*.vert", "**/*.frag"]
---

# Design System

Applies to all frontend work. The product needs one original, cohesive, premium identity. No stock-image collages, no generic SaaS template layouts, no decoration without purpose.

## Concept

Agent Boundary is about a **line that agents cannot cross without authorization**. The visual language is built from that idea: a luminous boundary surface, agents as particle flows approaching it, authorized paths passing through, denied paths halting and dissipating. One continuous 3D world carries the landing narrative and informs the operational UI's motifs. Final palette, type and motion tokens are defined in the first frontend spec and recorded here when approved. Do not hardcode ad hoc values meanwhile.

## Narrative (landing)

One continuous scene, scroll-driven camera path, no hard section cuts: problem (unbounded agents) -> architecture (gateway, policy, isolation, evidence) -> capabilities (the twelve modules) -> call to action. The landing is explanatory. It may use procedural visuals but states plainly that they are illustrative and not live data.

## Real vs. illustrative (hard rule)

- **Operational surfaces** (command center, policy studio, lineage, evidence, approvals) render only real API data and real events. Empty state when none.
- **Illustrative visuals** are labeled as such where a reader could mistake them for activity. Never animate "alerts", counters, or logs that imply real events.
- Any number on screen has a data source. No placeholder metrics.

## Technical approach

- Procedural geometry and custom GLSL shaders; GPU particles (instanced or `Points` with shader-driven motion); physically inspired lighting. No heavy bundled asset dependence.
- One shared WebGL canvas for the landing narrative; avoid multiple contexts. Dispose geometries, materials, textures and render targets on unmount.
- GSAP + ScrollTrigger drive camera timelines; Lenis for smooth scroll, disabled for reduced motion.
- Execution and policy graphs: React Flow with ELK.js layout. Charts: ECharts or D3. Policy editor: Monaco.
- Components: Radix primitives via shadcn/ui, themed with design tokens (CSS variables + Tailwind). Dark theme is primary; verify contrast in any additional theme.

## Accessibility (required, not optional)

- WCAG 2.2 AA target: contrast, focus visibility, target size, text scaling to 200%.
- Full keyboard operation for every control, graph and editor; logical focus order; visible focus rings; skip link.
- **Reduced motion:** honor `prefers-reduced-motion`. Replace camera choreography, particles and parallax with static, still-informative alternatives (static render or poster scene). Offer an in-app toggle too.
- Canvas content is not the only carrier of meaning. Provide text equivalents (headings, descriptions, ARIA live regions for event updates, throttled).
- WebGL unavailable or context lost: graceful non-WebGL fallback with the same information.
- No flashing content above WCAG thresholds.

## Performance

- Budgets are set in the first frontend spec and measured, not assumed. Target steady 60 fps on mid-range hardware, adaptive quality (particle count, DPR cap, post-processing off) driven by measured frame time.
- Pause rendering when offscreen or tab hidden. Lazy-load Three.js, Monaco and ELK routes. Code-split by route.
- Report measured numbers with method; never claim performance that was not measured.

## Typography and layout

Define a deliberate type scale with fluid sizing, a display face and a UI/mono face with proper licensing and `font-display` handling. Responsive from mobile to ultra-wide; operational tables and graphs remain usable at tablet width. Use semantic HTML first.

## UI states

Every data view implements: loading, empty, error (with retry and cause), partial, and real-time-disconnected states. Destructive or security-relevant actions require explicit confirmation showing exactly what will happen.
