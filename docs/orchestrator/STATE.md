# Orchestrator State — osp-logbook

## Mission

Drive osp-logbook (t91a60/osp-logbook) to a finished, safe, public v1.0 release. Backlog: docs/ROADMAP.md (PR #64).

## Current Phase

**Phase 0 — "must fix before real use"** (findings: F-01, F-02, F-03, F-04, F-05, F-12, F-16, F-17, F-22, F-51, F-55, F-56)

## Backlog Items

| ID   | Area        | Title                                                                           | Severity | Type     | Status    | PR                            |
| ---- | ----------- | ------------------------------------------------------------------------------- | -------- | -------- | --------- | ----------------------------- |
| F-01 | Database    | Vehicle hard-delete destroys soft-deleted history + equipment                   | Critical | bug      | in review | fix/vehicle-soft-delete (#65) |
| F-02 | Security    | Login lockout counter per-worker; fails closed on Redis outage                  | High     | security | todo      | —                             |
| F-03 | Security    | Audit logging non-atomic, silently dropped                                      | High     | bug      | todo      | —                             |
| F-04 | Database    | Money/volume stored as REAL; report totals drift                                | High     | bug      | todo      | —                             |
| F-05 | Security    | Backup dump has plaintext password hashes/TOTP secrets; not encrypted/scheduled | High     | security | todo      | —                             |
| F-12 | Frontend    | Cold-start offline impossible                                                   | High     | UX       | todo      | —                             |
| F-16 | Quality/Ops | CI tests Python 3.12 but Docker image runs 3.15                                 | High     | risk     | todo      | —                             |
| F-17 | Quality/Ops | CI uses pinned lock; Docker builds loose ranges                                 | High     | risk     | todo      | —                             |
| F-22 | Quality/Ops | No backup automation/scheduling/alerting                                        | Medium   | risk     | todo      | —                             |
| F-51 | Security    | Retention/erasure gaps; usernames retained after user deletion                  | Medium   | privacy  | todo      | —                             |
| F-55 | Security    | CSP missing form-action/object-src                                              | Low      | security | todo      | —                             |
| F-56 | Security    | /api/history login-only while /logs admin-only; LIKE leaks PII                  | High     | security | todo      | —                             |

## Open PRs

| PR  | Title                                                   | Base | Head                    | Status |
| --- | ------------------------------------------------------- | ---- | ----------------------- | ------ |
| #64 | docs: project roadmap                                   | main | roadmap/analysis        | draft  |
| #65 | fix: soft-delete vehicles instead of hard delete (F-01) | main | fix/vehicle-soft-delete | draft  |

## Unmerged Branches

| Branch                  | Notes                                                                                                    |
| ----------------------- | -------------------------------------------------------------------------------------------------------- |
| fix/antislop            | Waiting for rebase and review (17 of 24 items done; items 6, 7, 15, 19, 20, 21, 23 deliberately skipped) |
| roadmap/analysis        | Contains docs/ROADMAP.md; PR #64 is draft from this branch                                               |
| fix/vehicle-soft-delete | F-01: soft-delete vehicles instead of hard delete; PR #65 opened, draft, awaiting review                 |
| orchestrator/state      | This branch (state file)                                                                                 |

## Decisions Made

- F-01: Use migration version 21 (not 20, which was taken by 0013)
- F-01: Add `get_retired()` method instead of calling `get_all(include_retired=True)` twice
- F-01: Block retiring a vehicle with an ACTIVE trip — raises `ForbiddenError` with Polish message
- F-01: Reverted all cosmetic formatting changes; kept only functional changes

## Decisions Awaiting Owner

- Is cold-start offline (app shell) in scope, or should PRODUCT_SCOPE.md:140-142 be narrowed? (ROADMAP.md scope question #1)
- Who owns backup scheduling/alerting/encryption — app team or platform/infra team? (ROADMAP.md scope question #4)
- Should TOTP secrets be encrypted at rest, and who manages the encryption key? (ROADMAP.md scope question #6)

## Dated Log

- 2026-12-20: Created STATE.md and docs/RELEASE_CHECKLIST.md on orchestrator/state branch.
- 2026-12-20: Started F-01 cycle on branch fix/vehicle-soft-delete. Plan: add active+retired_at columns, change delete() to soft-delete.
- 2026-12-20: F-01 implemented and pushed to fix/vehicle-soft-delete. PR #64 (docs PR) is draft. F-01 PR #65 opened as draft.
- 2026-12-20: F-01 fixes applied: migration version 21, include_retired param, same-active-trip block, restore button, removed cosmetic changes, tests updated, all 842 tests pass, ruff/pyright pass. PR #65 opened as draft.
