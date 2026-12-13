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
4. In Dev, create the `OutfitterAnalytics` Direct Lake semantic model over
   `outfitter_metrics` and leave **Keep your Direct Lake data up to date**
   enabled in its refresh settings. Configure `OutfitterRefresh` to run all
   three dataflows, then run the notebook only after all three succeed.
   The model detects the Delta update independently; pipeline success does
   not mean the model has already picked up the new data. Once it does,
   compare the three model values with the README.

Pipeline execution connections and the model definition's live bindings are
workspace setup, not source artifacts in this scaffold. Test is not a
deployment target. Do not sync an existing workload to this repository.
