# Cinematic Narrative Site: Tasks

Nothing started. Check only after implementation and passing CI plus owner visual review where stated. Depends on M2 and the design tokens.

- [ ] T-NR-01 Spike: Next.js plus R3F plus GSAP plus Lenis single canvas with scroll-driven camera. Verify: Playwright loads, no console errors, frame timing captured on CI runner (software rendering results labeled as such, not performance claims).
- [ ] T-NR-02 Design tokens, type scale, font selection with license record. Verify: owner review, contrast checks.
- [ ] T-NR-03 Capability status generator from `capability-matrix.md`. Verify: unit test that the generated statuses equal the matrix, build fails on mismatch.
- [ ] T-NR-04 Camera rig and scroll bridge. Verify: unit tests for progress mapping, Playwright scroll script.
- [ ] T-NR-05 BoundaryLayer shader. Verify: renders without shader errors on CI, owner visual review.
- [ ] T-NR-06 FlowLayer GPU particles with three behaviors and quality tiers. Verify: renders, tier switching test with injected frame times.
- [ ] T-NR-07 FieldLayer, ChainLayer, ModulesLayer. Verify: renders, owner visual review.
- [ ] T-NR-08 Copy and beats with real DOM text. Verify: NR-03 axe and keyboard script, claims reviewed against the matrix.
- [ ] T-NR-09 Reduced-motion path and toggle. Verify: NR-01.
- [ ] T-NR-10 No-WebGL and context-loss fallback. Verify: NR-02.
- [ ] T-NR-11 Resource disposal. Verify: NR-06.
- [ ] T-NR-12 Illustrative label and no-operational-API check. Verify: NR-04.
- [ ] T-NR-13 Performance measurement report on real hardware (owner-supplied device or documented method). Verify: NR-05 report committed.
