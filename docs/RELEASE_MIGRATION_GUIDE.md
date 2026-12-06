# Release migration guide

Proposed title **Performance Evaluator v2.0.0-rc.1 — Native real-k6 evaluator**.

`v2.0.0-rc.1` is an appropriate first prerelease for the architecture
and authentication changes. The owner chooses the final version and
publishes only after fresh dev verification and a separately authorized
main promotion. Preserve the existing `v1.0.0` annotated tag, the
archival branch, and historical evidence. Publishing source or release
notes grants no authorization to expose public workload execution.

## Proposed release notes

- Direct React to FastAPI evaluation for the controlled demo. Python
  validates and compiles plans and determines authoritative verdicts.
- Real k6 workloads with explicit server-enforced operator approval,
  cross-client replay handling, and a canonical measured result pipeline.
- Deterministic regression comparisons, validated evidence-backed analysis
  and bounded adaptive campaigns. Historical measurements remain intact.
- SQLite and retained raw artifacts in isolated local deployment. Backup
  and restore, restart recovery, quota enforcement and image scanning
  have runtime verification.
- Reconstructed Compose uses the checksum-verified k6 2.4.0 binary and
  pinned runtime bases. Public deployment and live AI remain outside
  the verified release scope.

## Breaking changes and migration

The active runtime moves from Freebuff, Convex and the external bridge to
a single FastAPI authority. Operators must enroll a literal local target,
configure an expiring operator verifier, and obtain server approval
before executing. Legacy public target URLs, workspace credentials and
cloud-backed histories cannot be carried over automatically. Preserve any
cloud data separately. Git history and tags preserve source and evidence,
while cloud data needs its own authorized export.

1. Record the previous source SHA, active image digests, schema and storage
   locations. Stop the old workload service, keep its evidence in place,
   and take an offline database-plus-artifact snapshot when it uses the
   compatible native SQLite schema.
2. Install the reviewed dependencies using the documented lockfiles
   and supported Python, Node and Docker versions. Verify final image
   digests or rebuild and rescan. Use the loopback deployment settings.
3. Generate a fresh operator token through the local tool. Pass its
   verifier and expiry to the backend. Keep credentials out of Git
   and front-end build environment.
4. Restore a compatible native snapshot into fresh volumes and verify
   original metrics, raw hashes, histories and comparisons. For legacy
   Freebuff or Convex state, begin with fresh native volumes and retain
   the legacy export separately pending a reviewed data migration.
5. Follow the demo script with the canonical local API. Show a measured
   healthy PASS, controlled degraded FAIL, deterministic comparison,
   and a bounded campaign. Keep demo modes normal when finished.

[Installation](DEPLOYMENT_GUIDE.md) · [Local demo](DEMO_SCRIPT.md) · [Recovery and operations](OPERATIONS_RUNBOOK.md)

## Evidence and release gates

Phase 7A prepares a local foundation commit only. The owner must
separately authorize its publication, the dev PR and merge, the main
promotion, and the tag and release.

Record the actual dev and main promotion SHAs and test their exact
trees. Include backend, demo, real browser, real-k6, dependency and
container scan results, versioned image digests and prior observed
resource measurements. The Phase 6 Windows and Ubuntu runs are
candidate evidence. Fresh integrated dev verification remains required.

Before publishing, verify the main tree is the accepted dev tree or
produce an explicit reviewed equivalence diff. Require owner approval
of the documented 47 unfixed high findings per Python image as assessed
for the isolated runtime, and rescan with the current database. No
critical findings or high findings with a compatible fix remained in
the Phase 6 final scan. Public deployment remains unauthorized. Live
provider testing remains BLOCKED and requires separate authorization.

[Candidate operational report](RECONSTRUCTION_PHASE6_REPORT.md) · [Container scan](CONTAINER_SECURITY_AUDIT.md) · [Provider acceptance guide](LIVE_AI_VERIFICATION_GUIDE.md)

## Proposed tag commands after publication approval

The owner supplies the reviewed main SHA. Check the remote tag namespace
and run these commands only after the separate release authorization.

```powershell
git fetch --no-tags origin
$approvedMain = '<owner-approved-main-commit>'
if ((git rev-parse origin/main) -ne $approvedMain) { throw 'Unexpected main tip' }
if (git ls-remote --tags origin refs/tags/v2.0.0-rc.1) { throw 'Release tag already exists' }
git tag -a v2.0.0-rc.1 $approvedMain -m "Native Performance Evaluator release candidate"
if ($LASTEXITCODE -ne 0) { throw 'Tag creation failed' }
git push origin refs/tags/v2.0.0-rc.1
```

Draft the GitHub release against that exact annotated tag and mark it
as a prerelease. Link measured evidence and document installation,
operator enrollment, the local-only boundary, vulnerability disposition
and restoration procedure. The owner reviews and publishes it later.

## Rollback

For a failed integration, follow the approved merge-revert procedure
on a new branch. For an operational rollback, stop the affected
deployment, preserve the failed native snapshot, and restore the last
compatible database and artifacts to fresh volumes. Verify one
authorized controlled run and historical retrieval. Keep the published
tag and release history stable. If a future release needs replacement,
publish a new version after owner review.
