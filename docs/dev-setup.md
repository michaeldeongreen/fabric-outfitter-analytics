# Configure Dev

1. Use a capacity-backed Dev workspace. If repurposing a populated workspace,
   verify recovery of the current items and data and review the impact of
   replacing them before disconnecting its existing Git integration. Follow
   [Fabric Git integration](https://learn.microsoft.com/en-us/fabric/cicd/git-integration/git-get-started)
   to connect GitHub, `develop`, and `/data/fabric`. Initialize from Git only
   after approving any replacement; never initialize from workspace content.
   Store the repo-scoped credential in Fabric, not in Actions.
2. In each Gen2 dataflow, use a Lakehouse connection authorized for Dev and
   set the destination to its table in `OutfitterLakehouse`, with **replace**
   semantics. Save and refresh, then confirm all three tables exist. The
   checked-in definitions omit live connections and destination IDs. Keep
   those changes in Dev; don't commit the resolved definitions back to Git.
   Reapply the bindings if a Git update replaces a dataflow definition.
3. Run `OutfitterMetrics` after the three dataflows finish. It locates
   `OutfitterLakehouse` in the current workspace without a default Lakehouse
   attachment. It writes one row per metric to `outfitter_metrics` and
   returns the saved values to callers as JSON. Compare them with the README.
4. Create `OutfitterRefresh` and `OutfitterAnalytics` from the bootstrap
   definitions described below. Leave **Keep your Direct Lake data up to date**
   enabled in the model's refresh settings. The model detects the Delta update
   independently; pipeline success does not mean the model has already picked
   up the new data. Once it does, compare the three model values with the README.

## Pipeline and model bootstrap

Their portable source definitions are in `data/bootstrap`, outside the
Fabric-synced directory because their workspace and connection bindings must
be supplied per environment. They are not created by Git sync.

After syncing the five Fabric items and configuring the dataflow destinations,
set the following environment variables to the target IDs, not credentials:
`FABRIC_WORKSPACE_ID`, `FABRIC_LAKEHOUSE_ID`, `FABRIC_RESERVATIONS_ID`,
`FABRIC_GEAR_SALES_ID`, `FABRIC_MAINTENANCE_ID`, `FABRIC_NOTEBOOK_ID`, and
`FABRIC_NOTEBOOK_CONNECTION_ID`. The notebook connection must be authorized
to execute in the target workspace.

`node scripts/render-bootstrap.mjs pipeline` produces a Create Data Pipeline
request body, and `node scripts/render-bootstrap.mjs model` produces a Create
Semantic Model request body. Post them to the respective Fabric REST create
endpoints in that workspace using an authorized caller. These commands do not
call Fabric or store credentials. Do not create duplicates if an item already
exists; reconcile it deliberately instead. Run the pipeline, then verify the
model can query the resulting `outfitter_metrics` table.

Test is not a deployment target. Do not sync an existing workload to this
repository without first reviewing its contents and recovery.
