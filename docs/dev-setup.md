# Configure Dev

Use a capacity-backed workspace and connect GitHub, `develop`, and `/data/fabric`.
Review recovery and the update preview before replacing existing items.
Initialize from Git, never from an unrelated workspace's content.

## Tracked items and target bindings

Every application item is tracked under `data/fabric`, including the semantic
model, ontology, variable library, three domain notebooks and pipeline.
`scripts/build-fabric-definitions.mjs` regenerates those definitions from the
synthetic domain schemas without accessing Fabric.

Source definitions contain logical IDs and a zero workspace ID, not live tenant
credentials. The Direct Lake model and ontology default to the new Outfitter Dev
workspace/Lakehouse IDs. These nonsecret demo IDs are required for a valid
initial Direct Lake import: zero IDs or workspace/item names cannot be used,
and an invalid imported model can fail before a later definition update can
repair its source. Pipeline connection references are omitted for Git import
and injected by the renderer. Before execution, render the
target's library, model, ontology and pipeline with:

```powershell
node scripts\render-fabric.mjs OutfitterConfig.VariableLibrary C:\private\bindings.json
```

The private JSON file maps source UUIDs to real target UUIDs. Map the zero UUID
to the target workspace, the Lakehouse logical ID from its `.platform` to the
target Lakehouse, and every pipeline item logical ID to that target's item ID.
Also map the two Dev IDs in `definition/expressions.tmdl` to the target workspace
and Lakehouse. For another environment, render its model before the initial
import; don't import the Dev-bound model and assume a later rebind will work.
Map `11111111-1111-4111-8111-111111111111` to the Notebook/WorkspaceIdentity
connection and `22222222-2222-4222-8222-222222222222` to the separate
PowerBIDatasets/WorkspaceIdentity connection. The renderer rejects unresolved,
invalid or zero bindings. It preserves each item's `.platform` identity.
Post the resulting definition to the appropriate Fabric create/update endpoint;
check long-running operations and read back the definition. Do not duplicate
an existing item. Keep the bindings file and rendered definitions out of Git.

`parameter.yml` describes the library substitutions for a future reviewed
standard fabric-cicd publisher. Current workflow deployment steps remain
disabled placeholders; this file alone does not provision or deploy anything.

## Runtime setup

1. Give the organizational account used by Gen2 Lakehouse destinations
   Contributor access. Give the workspace's own identity Contributor for
   Notebook/model-refresh activities. These identities are separate from the
   GitHub deployment identity. Preserve the approved human Admin and existing
   connection-admin ownership grants.
2. Bind each Gen2 destination to its table in `OutfitterLakehouse`, with replace
   semantics and the existing organizational-account connection. Preserve OAuth
   credentials; do not substitute a new service principal. Source dataflows
   deliberately omit live connection and destination IDs.
3. Configure `OutfitterConfig` default values for the target workspace/Lakehouse.
   The `Test` value set is a deployment template, not authorization to run
   against Dev's Lakehouse. Bind both variables to Test before activating it.
   The three domain notebooks read the library and assert three rows, nonnull
   unique keys and the exact acceptance metric. They fail on any mismatch.
4. Bind the model and ontology to the same target Lakehouse. The model exposes
   all three domain tables and `outfitter_metrics`; the ontology exposes three
   independent entity types with their real string keys. No cross-domain
   relationships are invented. Neither model contains copied external data.
   After Git import, apply the complete ontology definition through its
   `updateDefinition` endpoint and read it back. A successful Git sync can
   create the ontology scaffold without retaining all its entities and backing
   tables; item existence or an updated workspace head is not sufficient.
5. Bind and run `OutfitterRefresh`. Its three dataflows start independently;
   each domain notebook requires its own dataflow's success. `ComputeMetrics`
   requires all domain notebooks, and `RefreshAnalytics` requires metrics
   success and waits for transactional model-refresh completion.

## Acceptance and repeat runs

Confirm all eight activities succeed. Each domain notebook must return
`rows: 3`; their metrics are 2, 11350 and 9500 respectively. Query
`OutfitterAnalytics` with DAX: domain row counts must each be three,
confirmed bookings two, line-sales cents 11350 and completed-maintenance cents
9500. Confirm its saved metrics table matches. Repeating the pipeline must
replace input data, not append duplicate rows.

Read the ontology definition back to verify its three keyed entities, backing
columns and actual Lakehouse binding. Its backing rows are the same Delta rows
validated by the notebooks and semantic model. Ontology's interactive preview
and agent consumption are distinct surfaces, not implied by pipeline success.

Dev must have the current `develop` workspace head and no remote conflicts.
Target-specific runtime definitions remain workspace modifications; don't
commit resolved bindings back into the public repository. Reapply them after
Git updates that replace those definitions. Main promotion uses the existing
required pull-request approval; never bypass it to claim parity.

Test is intentionally an empty, identity-and-permissions-only workspace.
Resume capacity before execution and pause it after verification when requested.
