# Cinematic Narrative Site: Requirements

Status: draft for review. Parallel track after the scaffold. Criteria: NR-01..NR-06. Design rules: `.kiro/steering/design-system.md`.

## Purpose

Explain the problem, the architecture and the twelve capabilities through one continuous procedural 3D narrative, honestly labeled as illustrative.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| NR-R01 | The site shall present one persistent WebGL scene with a scroll-driven camera path and no hard section cuts. | NR-05 |
| NR-R02 | The scene shall use procedural geometry, custom GLSL shaders and a GPU particle system. No stock imagery. | design review |
| NR-R03 | While reduced motion is requested (system setting or in-page toggle), the site shall show a static alternative with the same content. | NR-01 |
| NR-R04 | If WebGL is unavailable or the context is lost, the site shall show a non-WebGL presentation of the same content. | NR-02 |
| NR-R05 | The site shall be fully keyboard operable with a skip link and visible focus. | NR-03 |
| NR-R06 | Visuals shall be labeled illustrative, and the site shall call no operational API and show no operational metrics. | NR-04 |
| NR-R07 | The scene shall adapt quality to measured frame time and shall dispose GPU resources on unmount. | NR-05, NR-06 |
| NR-R08 | Every claim in copy shall match a capability's documented state (for example "planned" until verified). | G-07 |

## Narrative beats

1. **The problem:** agents as luminous particle flows with unbounded reach across a dark field of tools.
2. **The boundary:** a shader-driven surface forms; flows meet it.
3. **Authority:** authorized flows pass through narrow, time-limited apertures. Denied flows dissipate. Held flows pause at a gate (approval).
4. **Architecture:** camera moves through the stages gateway, policy, isolation, evidence. Each stage reveals its text with the module name and its documented limits.
5. **Evidence:** the path is recorded as a chain of linked, hashed forms; a verifier ray checks it.
6. **Capabilities:** the twelve modules as orbiting structures, each with its priority status as documented (planned, in progress, verified). Status text is sourced from `docs/product/capability-matrix.md` at build time, so the site cannot claim more than the repository states.
7. **Call to action:** link to the repository and the operational application login.

## Content rule

The status of each module on the page is generated from the capability matrix. This prevents the marketing surface from outrunning the verified state.

## Out of scope

Video, audio, third-party analytics, CMS, localization.

## Definition of done

NR-01..NR-06 pass in Playwright. The measured frame-time report is committed with device and method. No console errors. Visual review by the owner.
