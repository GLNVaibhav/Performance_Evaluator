# Container security audit

The Ubuntu container workflow builds the pinned backend, frontend serving and demo images and runs `bash deploy/scan_images.sh`. The script authenticates the Trivy 0.77.0 archive against its release SHA-256, downloads the vulnerability database and records its metadata. It scans Docker images locally in offline mode after downloading the database. No image layers or credentials are sent to a scanning service. The workflow preserves the three scan reports with their image identifiers.

The scan covers package and binary findings supported by Trivy's vulnerability catalog. Bundled browser dependencies may lack runtime package metadata after bundling. Use npm audit against the frontend build lockfile alongside the image scan. Image scan results depend on scanner coverage and database freshness. If database acquisition fails, the script emits BLOCKED and returns a separate exit status.

## First scan and remediation

Workflow 47609890307 scanned commit `7975e325ee229fd38d556ef978647bc462ac1c73`
using Trivy 0.77.0 with the vulnerability database updated at
2026-12-06 01:12:45 UTC. Counts are scanner findings per package and advisory.

| Image | Critical | High | Medium | Low | Unknown |
|---|---:|---:|---:|---:|---:|
| Backend | 11 | 179 | 288 | 179 | 21 |
| Demo | 9 | 128 | 225 | 172 | 19 |
| Frontend | 0 | 7 | 5 | 6 | 0 |

The older Bookworm layers had fixes available for APT, OpenSSL, SQLite,
PCRE2 and other installed packages. Both Python images carried a high
setuptools advisory, and the k6 binary carried severe Go runtime and library
findings. The backend and demo move to a current pinned Python 3.12 Bookworm
digest and remove unused setuptools. The packaged k6 moves from 0.57.0 to
official 2.4.0 using verified architecture-specific SHA-256 hashes. The
frontend upgrades the named BusyBox and TLS packages from its Alpine stable
repository at build time and returns to UID 101. Rebuilds can therefore
select newer compatible patches. Retain the exact scanned image IDs.

Functional container CI passed on the initial images. Release clearance
depends on the rescan and disposition of remaining severe findings.

[First scan evidence](evidence/phase6/workflow-47609890307-security.json) · [Ubuntu run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47609890307) · [k6 option reference](https://grafana.com/docs/k6/latest/using-k6/k6-options/reference/)

[Trivy database documentation](https://trivy.dev/docs/v0.72/guide/configuration/db/)
