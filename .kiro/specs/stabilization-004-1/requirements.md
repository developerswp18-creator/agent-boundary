# Operational Stabilization (Phase 004.1): Requirements

Status: implemented on branch `fix/phase-004-1-operational-stabilization`. Criteria: ST-01..ST-08.

## Problem

Owner testing of the phase 004 build found defects that block normal use: the credential-rotation command failed under `docker compose exec`, the policy editor saved to the wrong key, navigation showed pages a role could not use, graphs overlapped, and several pages were hard to read or operate.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| ST-R01 | `ab-admin` shall run under `docker compose exec` using configuration declared on the container. | ST-01 |
| ST-R02 | The policy editor shall keep identity (source key and version) separate from the editable document and the save destination. | ST-02 |
| ST-R03 | The UI shall render permissions from the server's decisions. | ST-03 |
| ST-R04 | The composer and topology graphs shall be deterministic, free of node overlap and have accessible alternatives. | ST-04, ST-05 |
| ST-R05 | Approvals shall show the context a reviewer needs and shall handle concurrent decisions. | ST-06 |
| ST-R06 | The overview shall report labelled, validated time ranges. | ST-07 |
| ST-R07 | Operational pages shall be usable at the listed viewports. | ST-08 |

## Out of scope

LLM-driven agents, landing page redesign, a full dashboard redesign, new authorization roles.
