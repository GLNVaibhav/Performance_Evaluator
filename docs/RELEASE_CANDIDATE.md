# Release candidate notes

The candidate retains the approved native app, pinned HTTPS baseline, controlled stress and short soak, adaptive campaign leases, request accounting, regression comparison and validated provider analysis. The runtime is unchanged from the verified deployment-preparation commit `bbe0fcabc629f38d1e59be4db32269a49b603921`.

The controlled HTTPS campaign observed a passing 1-VU probe and a failing 2-VU probe under its frozen thresholds. Independent live interpretation and evidence validation passed on the free Nemotron model. The raw-run, SQLite and backup evidence remains authoritative. Private-path and hosted CI acceptance are separate checks.

The static showcase lives in `portfolio/`. Build from the repository root with `node portfolio/build.mjs`. In a separately authorized Vercel Hobby project, set the project root to `portfolio` and use its checked-in configuration. Verify Standard Protection before any hosted preview. Public release of the portfolio requires owner approval and does not authorize public operator ingress.

Review the draft PR and exact-head checks before approving a merge commit into `dev`. Reverify the resulting tree and hosted checks. Promote into `main` only by a separate reviewed merge commit after owner approval. Preserve prior refs and deployable images. Recover from a bad integration with a reviewed revert or an isolated restore of the previous artifact set and verified backup. Release tags and publication require separate approval.
