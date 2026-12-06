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

The Bookworm refresh in workflow 47610492285 brought both Python images
down to 2 critical and 85 high findings each. The frontend retained one
medium finding and zero high or critical findings. The k6 2.4.0 binary
retained two medium and one unknown finding, with zero high or critical
findings. The database was the same December 6 snapshot.

Two critical rows in both Python images were mapped to SQLite and zlib.
Debian lists both issues as fixed in Trixie and unresolved in Bookworm.
The next rebuild uses a pinned Trixie base at the same Python minor and
removes unused install bootstrap wheels. It retains the repaired k6 and
frontend layers.

The high setuptools 70.3.0 record was traced to the pip installation
layer. The pinned pip distribution lists that version in its vendored
inventory. The runtime images now check dependencies during the build
and remove pip afterward. They need no runtime package installer.

[Debian SQLite disposition](https://security-tracker.debian.org/tracker/CVE-2025-7458) · [Debian zlib disposition](https://security-tracker.debian.org/tracker/CVE-2023-45853)

## Final isolated candidate

Workflow 47611431907 built and executed `61cb562418b3fc8eff3391fa6f10399edadcf342`,
then scanned all three images with Trivy 0.77.0 and the December 6
01:12:45 UTC database. Targeted Trixie OpenSSL and zstd upgrades cleared
the remaining high findings with a versioned fix in that database.

| Image | Critical | High | Medium | Low | Unknown |
|---|---:|---:|---:|---:|---:|
| Backend | 0 | 47 | 64 | 74 | 13 |
| Demo | 0 | 47 | 62 | 74 | 12 |
| Frontend | 0 | 0 | 1 | 0 | 0 |

None of the remaining high findings list a fixed Trixie package version
in this snapshot. The 47 rows per Python image include repeated source
advisories across util-linux binary packages, SQLite features the
application does not expose, and other OS libraries. Preserve these
records. Both Python services run as unprivileged users with dropped
capabilities, a read-only root filesystem, and only the trusted local demo
data and database. This disposition supports isolated engineering use.
Refresh the scanner database and independently review outstanding
findings before any broader deployment.

[Final scan and image IDs](evidence/phase6/workflow-47611431907-security.json) · [Ubuntu run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47611431907)

[First scan evidence](evidence/phase6/workflow-47609890307-security.json) · [Ubuntu run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47609890307) · [k6 option reference](https://grafana.com/docs/k6/latest/using-k6/k6-options/reference/)

[Trivy database documentation](https://trivy.dev/docs/v0.72/guide/configuration/db/)
