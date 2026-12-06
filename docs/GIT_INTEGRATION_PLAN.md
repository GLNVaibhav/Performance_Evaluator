# Controlled Git integration plan

Phase 7A authorizes local preparation and testing. Publishing the branch,
opening pull requests, merging, tagging and releasing require separate
owner authorization.

## Verified inputs

| Ref or evidence | Value |
|---|---|
| Phase 6 final source and evidence | `e1917eb03c2c99a33fde978c72960ddea2f1e21f` |
| Phase 6 tested runtime, with identical non-documentation files | `61cb562418b3fc8eff3391fa6f10399edadcf342` |
| Current dev and archive tip | `bc30be7de544474e26ccbfbdd4fd1a4af4306b01` |
| Current main | `75c0ee955438589a35c46eb83806b9ae8bbfa280` |
| Common dev/native ancestor | `2f300f90d674f3ab2b67fc3a6c42d1f071778d48` |
| Unmerged QA branch | `1a2e4f3d7b581c9d2ea7cdefe208665059d41dcb` |
| v1.0.0 annotated tag object | `ea88fae4fa8f83282b477e7d310ad76f69f8af90`, peeled to the archive tip |

At the Phase 6 anchor, the divergence was one dev-only commit and 26
native-only commits. Phase 7A adds a documentation commit. Main is the bootstrap ancestor of both. GitHub returned merged
PRs #1–#7 for the original backend, demo, engine, intent and target work,
and frontend. The active QA branch has one additional test commit outside
dev. Other historical feature refs remain available. GitHub's public
branch endpoint reported `protected=false` for dev and main, and its
effective rule endpoint returned empty lists. Recheck owner-visible
settings and use PR review regardless of those observations.
The visible GitHub release list was empty. The annotated `v1.0.0` tag
exists, and the proposed `v2.0.0-rc.1` tag was absent.

Phase 6 passed the Windows regression and Ubuntu container gates on the
tested runtime. Live provider verification remains BLOCKED. The final
image scan has zero critical findings and zero high findings with a fix
available in the scanned database. Each Python image retains 47 high
rows without a listed fix. The disposition permits isolated engineering
use. [Windows run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47611431888) · [Ubuntu run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47611431907)

The evidence-only completion commit also passed both workflows.
[Completion-commit Windows run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47611865136) · [Completion-commit Ubuntu run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47611865113)

## Strategy and conflict evidence

Use one foundational branch, `feature/native-platform-integration`, from
the exact current dev tip. Create a reviewed two-parent integration
commit whose tree matches the verified reconstruction. The first parent
retains dev and the archived Freebuff commit. The second parent retains
the original reconstruction commits and their authors. Using a reviewed
candidate tree preserves the tested authorization and engine behavior
as a unit. Cherry-picking each phase onto the parallel implementation
would require resolving the same contracts repeatedly. A patch-only
transfer would make reconstruction provenance harder to trace.

`git merge-tree --write-tree --name-only --messages <dev> <native>`
returned exit 1 and nine conflict paths.

- README.md
- backend/app/api/routes_runs.py
- backend/app/main.py
- backend/app/services/k6_engine/script_renderer.py
- backend/app/services/run_service.py
- backend/app/storage/repository.py
- backend/tests/k6_engine/test_redirect_security.py
- demo-api/Dockerfile
- demo-api/requirements.txt

The reviewed candidate tree adds 334 files, removes 120 files, and
modifies 59 files relative to dev. An ordinary merge leaves unrelated
Freebuff paths in the resulting tree unless the reviewer explicitly
removes them. The exact snapshot removes the parallel Convex execution
and compiler, probes, bridge, root TypeScript app and old Compose
configuration from active dev. Their commit remains in history and on
the archive branch. Native redirect enforcement, the existing demo API,
operator approval, regression and evidence analysis, campaign logic,
artifact quotas, tests, documentation and prior raw evidence all remain
in the candidate tree.

## Rehearsal

The detached worktree staged the tested candidate over the dev parent,
with the original dev tip still at HEAD and the Phase 6 completion
commit at MERGE_HEAD. Its staged tree and Phase 6 tree both hashed to
`9b6f41002183c35950a607e29df423126d9918a7`. An empty working-tree diff
against that index verified the staged overlay. The rehearsal used fresh
isolated Python dependencies, a clean npm lockfile installation,
TypeScript checks and a production build. The fresh tests used k6 2.4.0.

| Rehearsal command | Observed outcome |
|---|---|
| Fresh Python venv, `python -m pip install -r backend/requirements.txt -r demo-api/requirements.txt -c requirements-local.lock.txt`, then `python -m pip check` | Exit 0, no dependency conflicts |
| `npm ci`, `npx tsc -b --noEmit` and `npm run build` | All exit 0 |
| `python -m pytest -q -ra --junitxml=../../phase7-backend.xml` from backend using only the loopback demo on port 8084 | 624 passed, zero failures, one Windows symlink case skipped for workstation privileges, four dependency deprecation warnings, exit 0 |
| `python -m pytest -q -ra` from demo-api | 23 passed, zero failures or skips, exit 0 |
| `node node_modules/@playwright/test/cli.js test --grep "real k6 browser scenario: normal"` | 1 actual-service browser test passed, zero failures or skips, exit 0 |
| `git diff --cached --check` | Exit 0 |

The Phase 6 candidate tree stayed unchanged by rehearsal verification.
Phase 7A integrates the reconstruction tip after adding these three
reviewed documents and repeats verification on the resulting tree.

The actual browser smoke used authenticated approval, local k6 2.4.0,
and the canonical demo. Run `7655e2df132b493b89fcdc6e8762fd09` completed
with 125 requests, 2.055 ms p95 and PASS. Raw summary, API and displayed
measurements matched. The detached worktree remains available for review.

## Proposed owner commands

Run in a new clean worktree from the repository root after authorization.
Stop and repeat the audit if either remote input changes. The two-parent
merge initially preserves dev's tree so both histories are available.
The explicit restore selects the reviewed native tree. Review the
staged paths and prove equality before committing.

```powershell
git fetch --no-tags origin
$dev = 'bc30be7de544474e26ccbfbdd4fd1a4af4306b01'
$anchor = 'e1917eb03c2c99a33fde978c72960ddea2f1e21f'
$native = '<reviewed Phase 7A documentation commit>'
if ((git rev-parse origin/dev) -ne $dev) { throw 'Unexpected dev tip' }
if ((git rev-parse origin/rebuild/codex-native) -ne $native) { throw 'Unexpected reconstruction tip' }
if ((git rev-parse "$native^") -ne $anchor) { throw 'Unexpected documentation parent' }
git diff --exit-code $anchor $native -- . ':!docs/GIT_INTEGRATION_PLAN.md' ':!docs/FEATURE_BRANCH_DEPENDENCIES.md' ':!docs/RELEASE_MIGRATION_GUIDE.md'
if ($LASTEXITCODE -ne 0) { throw 'Changes outside the three reviewed documents' }
git worktree add -b feature/native-platform-integration ../native-integration $dev
if ($LASTEXITCODE -ne 0) { throw 'Cannot create isolated integration worktree' }
Set-Location ../native-integration
git merge --no-ff --no-commit -s ours $native
if ($LASTEXITCODE -ne 0) { throw 'Integration ancestry merge failed' }
git restore --source=$native --staged --worktree -- .
if ($LASTEXITCODE -ne 0) { throw 'Candidate tree could not be selected' }
if ((git write-tree) -ne (git rev-parse "$native^{tree}")) { throw 'Tree differs from candidate' }
git diff --cached --check
if ($LASTEXITCODE -ne 0) { throw 'Staged diff check failed' }
git diff --cached --stat
git diff --cached --name-status
```

Record the integration commit locally. The owner reviews the tested
result before authorizing publication.

```powershell
git commit -m "Integrate the verified native evaluator into dev history"
if ($LASTEXITCODE -ne 0) { throw 'Integration commit failed' }
git rev-list --parents -1 HEAD
git diff --exit-code $native HEAD -- .
if ($LASTEXITCODE -ne 0) { throw 'Integration commit tree differs' }
```

After separate owner authorization, push the feature branch and open
the PR to dev using the draft below. Use a merge commit to preserve
ancestry. Do not squash or rebase away either parent. The existing CI
workflows trigger on reconstruction-branch pushes. Arrange an authorized
PR trigger or run the documented checks against the exact proposed dev
merge and retain results. Recheck the tree if dev moved.

## Draft PR to dev

**Integrate the verified native Performance Evaluator**

Integrate the release-reviewed FastAPI, React and real-k6 evaluator
while preserving both Git histories. The reconstruction phase map
identifies the source commits. The result matches the reviewed Phase 7A reconstruction tree. Its
runtime matches Phase 6. The active architecture has one authoritative
execution engine and deterministic Python compilation, secured by
operator authorization and server-side workload approval. It retains
SQLite persistence, evidence-backed analysis, adaptive campaigns,
artifact quotas and isolated Compose deployment.

Review both parents, the removal of the parallel Freebuff runtime and
the unchanged archive tag. Require fresh backend, demo, browser,
container, quota and backup verification on the proposed dev merge.
The documented high image findings remain open without a scanner-listed
fix. Provider and public deployment acceptance remain separate.
Rollback is a reviewed merge revert and an independently restored
compatible offline data snapshot.

## Draft PR from dev to main

**Promote verified native evaluator to the release-candidate baseline**

Promote the newly verified dev merge after the foundation PR and any
explicitly approved follow-ups. Record exact dev and expected main
merge references, fresh dev workflow links and image digests. Review
the full promotion diff from the bootstrap main branch, schema and
configuration migration, data restoration, current image scan, and
release notes. Use the release migration guide and require owner
acceptance before merging, tagging or publishing.

## Integrated dev acceptance and rollback

Record exact PR merge SHA and post-merge tree. Reverify Python and npm
dependency installation, the full backend/demo/browser suites,
TypeScript and production build, and controlled real-k6 execution.
Exercise unauthenticated rejection, approval binding, concurrent replay,
regression and analysis, adaptive campaigns, quota denial, artifact
retrieval, interruption, restart and backup restoration. Rebuild the
images, check digest and reachability restrictions, rerun package and
image audits, and scan the proposed tree for secrets. Open the app to
verify documentation and the demo flow. Record exit codes and scope,
including Windows symlink privilege skips and blocked live AI.

For a failed unpublished integration, leave the foundational PR open
or close it. If a merged integration must be reversed, prepare a
reviewed `git revert -m 1 <merge-sha>` on a rollback branch from the
affected target. The owner reviews the selected merge parent, staged
inverse and any later dependent commits. Restore data separately
from a pre-migration snapshot into new storage if required. Do not
rewrite refs or move a release tag.

[Phase dependency map](FEATURE_BRANCH_DEPENDENCIES.md) · [Release migration](RELEASE_MIGRATION_GUIDE.md)
