# Container security audit

The Ubuntu container workflow builds the pinned backend, frontend serving and demo images and runs `bash deploy/scan_images.sh`. The script authenticates the Trivy 0.77.0 archive against its release SHA-256, downloads the vulnerability database and records its metadata. It scans Docker images locally in offline mode after downloading the database. No image layers or credentials are sent to a scanning service. The workflow preserves the three scan reports with their image identifiers.

The scan covers package and binary findings supported by Trivy's vulnerability catalog. Bundled browser dependencies may lack runtime package metadata after bundling. Use npm audit against the frontend build lockfile alongside the image scan. Image scan results depend on scanner coverage and database freshness. If database acquisition fails, the script emits BLOCKED and returns a separate exit status.

Findings and disposition are pending the first Phase 6 scan. A successful scanner invocation proves that evidence was collected. Review severity, package exposure and compatible fixes separately.

[Trivy database documentation](https://trivy.dev/docs/v0.72/guide/configuration/db/)
