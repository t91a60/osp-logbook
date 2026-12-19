# Release Checklist — v1.0

Do not call the project release-ready until all of the following hold, each verified and listed with evidence below.

## 1. ROADMAP.md Phase 0 and Phase 1 Items

| ID   | Area        | Title                                                                           | Severity | Status   | Evidence |
| ---- | ----------- | ------------------------------------------------------------------------------- | -------- | -------- | -------- |
| F-01 | Database    | Vehicle hard-delete destroys soft-deleted history + equipment                   | Critical | todo     | —        |
| F-02 | Security    | Login lockout counter per-worker; fails closed on Redis outage                  | High     | todo     | —        |
| F-03 | Security    | Audit logging non-atomic, silently dropped                                      | High     | todo     | —        |
| F-04 | Database    | Money/volume stored as REAL; report totals drift                                | High     | bug      | todo     | —   |
| F-05 | Security    | Backup dump has plaintext password hashes/TOTP secrets; not encrypted/scheduled | High     | security | todo     | —   |
| F-12 | Frontend    | Cold-start offline impossible                                                   | High     | UX       | todo     | —   |
| F-16 | Quality/Ops | CI tests Python 3.12; Docker image runs 3.15                                    | High     | risk     | todo     | —   |
| F-17 | Quality/Ops | CI uses pinned lock; Docker uses loose ranges                                   | High     | risk     | todo     | —   |
| F-22 | Quality/Ops | No backup automation/scheduling/alerting                                        | Medium   | risk     | todo     | —   |
| F-51 | Security    | Retention/erasure gaps; usernames retained after user deletion                  | Medium   | privacy  | todo     | —   |
| F-55 | Security    | CSP missing form-action/object-src                                              | Low      | security | todo     | —   |
| F-56 | Security    | /api/history login-only while /logs admin-only; LIKE leaks PII                  | High     | security | todo     | —   |

## 2. Security

| Item                                        | Status | Evidence |
| ------------------------------------------- | ------ | -------- |
| No known high-severity findings open        | todo   | —        |
| pip-audit clean                             | todo   | —        |
| Secrets only from environment               | todo   | —        |
| CSP and headers hardened                    | todo   | —        |
| Auth reviewed                               | todo   | —        |
| TOTP reviewed                               | todo   | —        |
| Lockout reviewed                            | todo   | —        |
| Rate limits reviewed                        | todo   | —        |
| SECURITY.md with working disclosure channel | todo   | —        |

## 3. Data Safety

| Item                                     | Status | Evidence |
| ---------------------------------------- | ------ | -------- |
| Scheduled, encrypted, restorable backups | todo   | —        |
| Documented and tested restore            | todo   | —        |
| Migrations tested up and down on a copy  | todo   | —        |
| Money stored as exact decimals           | todo   | —        |

## 4. Privacy

| Item                                                                | Status | Evidence |
| ------------------------------------------------------------------- | ------ | -------- |
| Personal data inventory                                             | todo   | —        |
| Retention and erasure policy                                        | todo   | —        |
| No real personal data in repo, git history, fixtures or screenshots | todo   | —        |
| Demo seed data is fictional                                         | todo   | —        |

## 5. Quality

| Item                                                                      | Status | Evidence |
| ------------------------------------------------------------------------- | ------ | -------- |
| CI green on same Python version as Docker image                           | todo   | —        |
| Coverage gate kept                                                        | todo   | —        |
| Browser/e2e smoke tests: login                                            | todo   | —        |
| Browser/e2e smoke tests: quick trip                                       | todo   | —        |
| Browser/e2e smoke tests: offline queue                                    | todo   | —        |
| Browser/e2e smoke tests: report                                           | todo   | —        |
| Service worker and offline behaviour tested on real iPhone (owner action) | todo   | —        |

## 6. UX and Accessibility

| Item                                                 | Status | Evidence |
| ---------------------------------------------------- | ------ | -------- |
| No regressions against RAPORT.md and anti-slop audit | todo   | —        |
| WCAG AA contrast                                     | todo   | —        |
| Works at 390 px width                                | todo   | —        |
| Works in installed PWA                               | todo   | —        |

## 7. Operations

| Item                                    | Status | Evidence |
| --------------------------------------- | ------ | -------- |
| Reproducible Docker build               | todo   | —        |
| Health/readiness endpoints              | todo   | —        |
| Logging                                 | todo   | —        |
| Documented deployment and configuration | todo   | —        |
| Runbook for restore and incident        | todo   | —        |

## 8. Open-Source Readiness

| Item                          | Status | Evidence |
| ----------------------------- | ------ | -------- |
| LICENSE (owner decides which) | todo   | —        |
| README with screenshots       | todo   | —        |
| CONTRIBUTING                  | todo   | —        |
| CODE_OF_CONDUCT               | todo   | —        |
| Issue and PR templates        | todo   | —        |
| Changelog                     | todo   | —        |
| Versioning                    | todo   | —        |
| Release notes drafted         | todo   | —        |

## 9. Final Audit

| Item                           | Status | Evidence |
| ------------------------------ | ------ | -------- |
| Fresh security sub-agent audit | todo   | —        |
| Fresh data sub-agent audit     | todo   | —        |
| Fresh offline sub-agent audit  | todo   | —        |
| Fresh frontend sub-agent audit | todo   | —        |
| Fresh docs sub-agent audit     | todo   | —        |
| All findings fixed or accepted | todo   | —        |
