# Production storage and administration

Working design proposal. The current FastAPI and React proof of concept persists publications in SQLite. This brief describes the proposed production system and its acceptance criteria.

## Operating model

A small deployment runs one application service and PostgreSQL. A deployment spanning 10–30 teams uses the same ingestion and administration APIs. Stable asset IDs preserve schema, quality results, incidents and upstream/downstream lineage across ownership changes. Teams can share visibility into an asset independently of permission to operate its infrastructure.

Batch jobs report publications, runs, schema changes and check results through one versioned ingestion contract. Streaming connectors summarize progress per asset at a configured interval and emit failures immediately. Each event carries a stable ID, asset ID, occurrence time and applicable data interval. Acknowledgment means durable acceptance. Retries with the same payload have one effect; conflicting reuse of an ID produces a diagnostic. Record ingestion time separately so late backfills cannot regress current state. Provide APIs for registering assets, schemas and checks and recording results independently of demo fixtures.

Keep the catalog, current asset state and incident lifecycle queryable in PostgreSQL. Retain detailed event history for a configurable period, initially 30 days. The dashboard reads indexed current state and uses time-bounded history queries. The initial processor can run alongside the API. Where bursts or outage buffering justify the cost, put Kafka behind the ingestion API and scale workers independently. Measure oldest unprocessed event age and time from producer failure to dashboard visibility.

## Reporting scope and compute budget

Source systems execute jobs and evaluate the quality of their datasets. The platform accepts status evidence from senders such as Airflow, streaming jobs and cloud logging sinks. It validates and deduplicates the metadata it stores, records its source and timing, and exposes ingestion delays. Source-data scans, profiling and quality-check execution belong to the producing system.

For each asset and data interval, display run status, publication evidence and externally reported quality-check results independently. For example, if Airflow reports success and no publication or check result has arrived, show “Run succeeded,” “No publication reported” and “No check result received.” A later check result updates its own field. Show its source and timestamp so users can trace the claim.

Embedded Apache Superset charts should use read-only reporting views with bounded queries over stored metadata. Counting reported failures by hour and selecting the latest publication are in scope. Size compute using metadata event volume, retention and dashboard query load. A source job scanning ten terabytes can produce just a few status events.

## Sizing, availability and cost

The storage planner accepts peak and average events per second, event size, asset skew, retention, dashboard concurrency, lineage depth, visibility targets, recovery targets and budget. Before deployment it estimates demand; after deployment it can use observed traffic. Replay burst writes, retries and backfills alongside current-state, history and cross-team lineage queries. Report the smallest tested setup meeting the targets, assumptions, headroom, cost per million retained events for the specified retention period, monthly compute/storage/replica/backup costs, and retest triggers. For example, 100,000 runs per hour at ten events per run average about 278 events per second; a synchronized one-minute burst reaches about 16,700 per second.

Choose transaction boundaries to keep related writes consistent. Select replication, failover and backups against the deployment’s allowed data loss and recovery time. Document write availability during standby loss and verify restore and failover. A small installation may require high availability from day one. Partition history by time when supported by query and expiry patterns. Recommend additional shards only after measuring a single writer’s limits and the cost of queries crossing shards.

## Administration and storage changes

The UI, CLI and direct HTTP clients use the same role-checked control API. Admins configure sources, connectors, storage, budgets and which tuning actions may execute automatically. A controller previews the affected scope, reason, cost, effective boundary and recovery options, applies the selected plan and verifies the outcome. Persist operation progress so a restart or retry can resume safely. Revalidate permissions and plan preconditions before applying.

For a change from daily to six-hour history partitions, schedule the new layout at the next daily boundary. Route writes according to the recorded partition policy and timestamp semantics. Preserve old partitions until expiration. Query across the boundary and account for late events. If the writer is saturated, offer capacity changes with their cost estimates.

Each backend adapter declares its supported operations, routing, transactional guarantees and administrative capabilities. Validate each against shared contract tests. A future Cassandra or DynamoDB history adapter may coexist with a PostgreSQL catalog. For migration, compare backfill cost with keeping two stores until the old history expires. Persist the routing boundary, define placement for late events and retries, validate completeness and deduplication, and retain a recovery path before retiring the old store.

## Role-based access control

Proposed default grants are scoped to organization, team/project and environment as applicable. Check permissions server-side for every entry point, including log reads. Deny ungranted actions. Apply the same scope to service accounts and background operations.

| Role | Proposed scope and permissions |
|---|---|
| Viewer | Read authorized assets, lineage, history and incidents. |
| Team operator | Manage assigned sources and connectors, acknowledge or resolve team incidents, and read related operation logs. |
| Storage operator | Inspect and preview changes for assigned environments. Applying plans and modifying auto-tuning policy require explicit grants for the target environment. |
| Platform administrator | Configure backend providers, budgets and role assignments. Grant production script execution separately. |
| Connector service account | Submit permitted event types for assigned sources and assets. |

Small teams may assign several roles to one person. Larger installations can separate plan authors from production operators. Scope cross-team lineage and operation logs to the caller’s authorized resources.

## CLI, scripts and diagnostic logs

Proposed command names use `obsctl`. The same operations are available through the UI and HTTP API, including curl clients.

| Command | Purpose |
|---|---|
| `obsctl storage status` | Inspect backend, capacity and active policy. |
| `obsctl apply -f connector.yaml` | Configure a source or connector from version-controlled configuration. |
| `obsctl storage plan --history-partition 6h` | Preview a layout change and obtain a plan ID. |
| `obsctl storage apply PLAN_ID` | Apply the reviewed plan and obtain an operation ID. |
| `obsctl tuning policy apply -f policy.yaml` | Set bounds, budget and permitted automatic actions. |
| `obsctl scripts run ./tune.sh --target production` | Submit an explicitly authorized tuning script. |
| `obsctl operations logs OP_ID --follow` | Follow execution, verification and errors. |

Local Bash and CI scripts may call the CLI or API. Platform-submitted scripts run as tracked jobs with scoped credentials, isolation, timeouts and resource limits. Record the script version or digest, actor, target and outcome. Restrict log access and redact secrets. Expose structured error codes, failed step, changes already applied and retry guidance. Support JSON output and human-readable logs. A command waiting for a failed operation exits nonzero.

## First end-to-end acceptance test

1. Ingest live events, including retries and a late publication, while reading asset history.
2. Have a storage operator preview a daily-to-six-hour change. Verify the plan explains timing, expected impact and cost. Verify a preview-only identity cannot apply it through either CLI or HTTP.
3. Apply the plan with a production-scoped identity. Follow its operation ID in the CLI and UI. Confirm writes continue and a query across the boundary returns complete, deduplicated history.
4. Interrupt processing during a separate test run. Verify logs identify partial progress, a retry safely resumes, and audit history records the actor and result.
5. Confirm unauthorized teams cannot inspect the operation’s logs or submit production scripts.

Deployment-specific choices remain open: retention, freshness target, acceptable data loss and downtime, budget, default role assignments and supported secondary stores. Publish benchmark results before making capacity or comparative cost claims.
