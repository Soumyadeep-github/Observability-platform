# Project overview for reviewers

30 November 2026 · Working draft for peers and managers

This page explains what the platform is for, what works now, how to try it safely, and where it is headed. For setup details and the API, see the [project README](../README.md). The design proposals live in [docs/design](design/).

## The problem

When a dashboard looks wrong, a team usually has to answer three questions by hand:

1. Did the upstream job run?
2. Did it actually publish the output on time?
3. Did the quality checks on that output pass?

The answers are spread across the scheduler (for example Airflow), the warehouse, the check framework and chat threads. Nobody has a single place that shows the answers side by side and records where each one came from.

## What this platform does

It collects **status evidence** from the systems that already run data work and shows it per asset and per data interval. Run status, publication and quality results appear as separate facts, so one cannot hide another. For example, if Airflow reports success but no publication has arrived, the board shows "Run succeeded", "No publication reported" and "No check result received", each with its source and timestamp.

What it deliberately does **not** do:

- It does not run pipelines or quality checks. The producing systems keep doing that.
- It does not scan or profile source data. It stores metadata about runs, publications, schemas, checks, lineage and incidents, not the data itself.
- It does not replace a data catalog. Catalog sync is an optional later step.

## What works today

**On `master` (v1.0.0, a seeded local demo):**

- Health overview, an asset catalog with filters, and a schema view for each dataset.
- Incident acknowledgement and resolution, with checked state transitions.
- Sample publication recording that rejects duplicates, flags conflicting events, and never lets late evidence overwrite newer state.
- A dataset → job → dataset lineage graph with column tracing. The graph reuses the Marquez layout, and a live Marquez server is optional.
- 44 backend tests and 35 frontend tests, run in GitHub Actions.

All data on `master` comes from fixtures, and the clock is fixed at 2026-11-01 12:00 UTC so the demo always shows the same picture.

**In open pull request #2 (`live-workspace-evidence`, under review):**

- An empty, token-protected workspace that producers fill through a versioned ingestion API. The API accepts assets, schemas, checks, results, publications, partitions, lineage, incidents and alerts.
- Idempotent writes: a retry with the same key has one effect, and reusing a key with different content returns 409.
- A delivery board that refreshes every 15 seconds and shows, for each asset, whether it published on time and which upstream partition is outstanding.
- Read-only MCP tools that return the same views as the browser.
- SQLite for local use, PostgreSQL for shared deployments, plus a Dockerfile and a Kubernetes manifest.
- A synthetic reference workload you can load over HTTP, so the board can be shown without any real system.

## How to try it

Use the README on the branch you are testing. In short:

- **Quickest look:** run the seeded demo from `master`. It needs no credentials and no connection to anything.
- **Live workspace:** check out the PR #2 branch, start the service with a locally generated token, then run `scripts/load_reference.py` to load the synthetic reference chain.

The local launcher listens on `127.0.0.1` by default. The container image on the PR branch listens on all interfaces, so bind its port to `127.0.0.1` when you run it, as the README shows.

## Data handling during evaluation

Evaluation is **pull-only**:

- Code moves one way. It is pulled from this repository onto the evaluation machine, and nothing from that machine is pushed back.
- Feedback comes back as verbal or written notes describing behaviour. Notes never include screenshots of internal systems, internal names or exported data.
- The platform stores metadata only, and by default it keeps that metadata on the evaluation machine (local SQLite).
- The demo and reference workloads are synthetic. No real data is needed to show the idea.

Before pointing it at internal systems, even read-only and metadata-only, check with your manager or IT. Many organisations have rules about running outside code on work laptops and about reading internal system APIs. Never commit tokens, connection strings or internal hostnames to this repository.

## Goals for a pilot

A pilot succeeds if a team can:

1. See, for each asset, run status, publication and quality as separate facts, each with its source and time.
2. Find the upstream cause of a late or failed asset through lineage, down to the column where it is known.
3. Acknowledge and resolve an incident without the incident rewriting the asset's evidence.
4. Send evidence from an existing scheduler with a small hook, not a rewrite.

## Roadmap

These items are proposals, not commitments.

| Stage | Focus |
|---|---|
| Now | Review and merge PR #2. Reorganize the repository: the API contract becomes the source of truth, the backend splits into api/domain/storage/ingest layers, fixtures are shared, and the large UI files are split up. |
| Next | Ingestion contract v1, role-based access (viewer, team operator, storage operator, admin, service account), and the `obsctl` CLI over the same API. See [production storage and administration](production-storage-and-administration.md). |
| Later | PostgreSQL sizing and retention at scale, embedded reporting views, and optional catalog sync. |
| Long term | Reimplement the backend in Rust, one piece at a time, once the contract is stable, validated against the same contract tests. |

## Open questions for reviewers

- Which scheduler and warehouse should a first pilot cover?
- What freshness target and history retention would your team expect?
- Which incident workflow does this need to fit, for example paging or chat alerts?
- Is a delivery board per team, or one shared board, more useful?

## How to give feedback

Comment on the pull request, open an issue, or pass notes to the project owner. Describe what you expected and what you saw. Leave out internal names and data.
