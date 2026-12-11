# Supervised pilot: capabilities and remaining dependencies

## What is implemented

- The Python UI, CLI, import path and evaluator use `engine.py` as their business-logic source.
- Finite, bounded dimensions are checked in the engine, including bore depth. A near match raises an identity-review decision; only exact supported descriptors block creation automatically.
- Decision-critical summaries, visible live-tool traces and known review questions come from structured results. Model-authored price/status assertions are not rendered as facts.
- Proposal IDs are unique and stable through review. New SAP material numbers remain `null` with `PENDING_SAP_ALLOCATION` instead of a shared placeholder.
- The Streamlit app saves local SQLite workflows, audit events and immutable revision history. Optimistic concurrency rejects stale decisions; released snapshots cannot be overwritten through the store.
- Optional OIDC identity and separate answer/release allowlists are enforced in the approval methods. Default local demo mode explicitly labels typed names as unauthenticated.
- CSV/JSON imports, an evaluation runner, Python/UI/browser regressions, and CI configuration are included.
- Responses API conversations preserve provider call IDs and reasoning items. Per-call timeouts, bounded steps, and a time-budget check between calls fall back visibly to the offline planner.

These are foundations for a single-server pilot, not a claim of production certification or measured manufacturing accuracy.

## Start locally

Use Python 3.13 and the reviewed dependency snapshot:

```bash
python -m pip install -r requirements.lock
python -m streamlit run app.py --server.address 127.0.0.1
```

The default database is `.variantpilot/workflows.sqlite3`. Set the server environment variable `VP_DB_PATH` to choose another path. Database files, local secrets and the `.variantpilot` directory are ignored by Git. A local administrator with filesystem access can still alter the database: append-only revisions are not a tamper-proof external audit system.

Open **Saved workflows** to resume a run after restarting. Use **Reload saved workflow** when another session has saved a newer revision. Exported proposals always state `sap_sync_status: NOT_SENT`; release here means approval of a proposal, not a successful SAP transaction.

### Backup and recovery

```bash
python workflow_cli.py --list
python workflow_cli.py --history VP-YOUR-PROPOSAL-ID
python workflow_cli.py --backup /secure/backups/variantpilot-new.sqlite3
```

The backup command uses SQLite's backup API and refuses to overwrite a file. To restore, stop the app, copy the backup to a new protected location, point `VP_DB_PATH` there, and restart. Verify the saved revisions and decisions before reopening approval access. Backup/reload behavior is covered by the local tests; deployment operators must also test recovery on their own storage.

## Configure authenticated approvals

1. Register the application with an OIDC provider. Configure its exact redirect URL.
2. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and replace every placeholder. Use HTTPS and the deployed callback URL outside local development.
3. Configure the provider to include `iss`, `sub`, `email`, `email_verified: true` and a valid `exp` claim. The app fails closed if these are missing, unverified or expired. Providers whose default tokens omit verified email require an explicit claim configuration.
4. Set server environment variables before starting Streamlit:

```bash
export VP_AUTH_REQUIRED=true
export VP_REVIEWERS=planner@example.com
export VP_APPROVERS=approver@example.com
python -m streamlit run app.py
```

Use comma-separated email addresses for multiple members. Add an account to both lists only if it should have both permissions. When authentication is required, anonymous and unlisted accounts cannot access workflows, and typed names cannot authorize domain-level answers or releases. After identity expiry, sign out and sign in again.

These variables are deployment settings; unlike the model settings, they are not automatically read from `.env`. Never take identity claims or roles from an uploaded request or a browser-provided JSON field. `actor_from_claims` is only for the server-verified `st.user` object. The local CLI and database files are administrative access and must not be exposed as a network service.

See the [Streamlit OIDC configuration reference](https://docs.streamlit.io/develop/api-reference/user/st.login). Provider login itself needs your client configuration and has not been certified against your identity provider by unit tests.

## Imports and evaluation

Use **Import requests** in Streamlit, or:

```bash
python agent_cli.py --file examples/requests.csv --offline --json --db .variantpilot/workflows.sqlite3
python agent_cli.py --file incoming.json --catalogue historical.csv --offline --json
python evaluate.py examples/evaluation.synthetic.json
python evaluate.py held-out.json --catalogue historical.csv
```

Request CSV columns are `request_id`, `title`, `length_mm`, `width_mm`, `height_mm`, `bore_diameter_mm`, `bore_depth_mm`, `material_grade`, and `tolerance_class`. JSON accepts a list of those flat records or a `requests` list containing objects with `request_id`, `title`, and a nested `part` object. Numeric JSON fields must be numbers. Missing IDs are generated within the import; supplied IDs must be unique within the file. IDs are labels, not authorization or SAP idempotency keys.

A historical catalogue needs the seven part fields plus `material_id`, `description`, `preferred_vendor`, `procurement_type` (`E`, `F`, `X`), `mrp_type` (`PD`, `VB`), `lot_size` (`EX`, `FX`, `MB`), `base_price_eur`, `annual_demand`, `actual_lead_time_days`, `demand_cv`, and `safety_stock`. JSON accepts a list or a `catalogue` collection. Supported grades and tolerances are defined in `engine.py`; there is no automatic mapping of unknown manufacturer codes. Files are UTF-8, at most 10 MB, with at most 1,000 requests or 10,000 catalogue rows. The entire file is validated before processing. A catalogue is snapshotted with each saved run so later changes do not silently alter earlier decisions; size batches appropriately for the pilot server.

The supplied evaluation file is a **public synthetic regression fixture**, not a held-out benchmark. Its passing results do not establish real-world accuracy. It deliberately has no actual-price labels, so price accuracy is reported as `null`, not zero error.

For an actual evaluation:

1. Freeze a historical catalogue and reserve independently labelled cases not used to tune thresholds.
2. Record `expected` as `DUPLICATE_BLOCKED`, `VARIANT_MATCHED`, `NEW_DESIGN_REQUIRED`, or `INVALID`.
3. Add `expected_parent` where lineage is known and `actual_price_eur` only where the comparable cost/price basis is documented.
4. Run the evaluator and inspect every mismatch. It reports classification accuracy, duplicate precision/recall and false positives/negatives, labelled parent accuracy, price MAE and coverage, and measured latency. Price MAE covers only cases with both a price label and a price prediction; inspect coverage too.
5. Agree acceptance criteria with engineers and planners before enabling automatic duplicate blocking or expanding the pilot.

The supported descriptors omit drawing revision, thread/feature topology, finish, and many manufacturing constraints. Even an exact descriptor match requires checking the actual drawing before reusing a material number. The importer does not read native CAD files. Pricing and planning are heuristic models that still need calibration against actual production history.

## External work still needed before operational deployment

- **SAP:** choose the target system/client, plants, material types, units, number ranges, and required custom fields. Implement and sandbox-test the actual adapter, transactional behavior, return-message handling, permission checks, idempotent retries and reconciliation. The exported shape is not a drop-in executable BAPI request.
- **Identity:** complete and exercise the OIDC configuration, role assignment and revocation processes with the deployment's real provider.
- **Data:** obtain permission to use actual catalogue and production history, label held-out cases, calibrate thresholds, and document the supported part families.
- **Operations:** deploy on protected storage with backups, monitoring and log retention; test real catalogue sizes, concurrent reviewers and recovery. SQLite is a single-server pilot store, not a horizontally scalable workflow service.
- **Live model:** run an approved provider integration check with a synthetic part. Record model version, elapsed time, tool failures and fallback behavior; mock-server tests cannot establish provider compatibility or real-model quality.

The self-contained HTML demonstration retains its illustrative JavaScript engine and different synthetic catalogue. It is explicitly labelled a demo, has browser regression coverage, and is not the operational source of truth. Imported or persisted workflows use the shared Python engine. A future production web frontend should call that engine rather than reuse the standalone demo's calculations.
