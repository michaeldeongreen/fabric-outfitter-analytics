# Configure Dev

1. Use a capacity-backed Dev workspace. If repurposing a populated workspace,
   verify recovery of the current items and data and review the impact of
   replacing them before disconnecting its existing Git integration. Follow
   [Fabric Git integration](https://learn.microsoft.com/en-us/fabric/cicd/git-integration/git-get-started)
   to connect GitHub, `develop`, and `/data/fabric`. Initialize from Git only
   after approving any replacement; never initialize from workspace content.
   Store the repo-scoped credential in Fabric, not in Actions.
2. In each Gen2 dataflow, set the destination to its table in
   `OutfitterLakehouse`, with **replace** semantics. Save and refresh. The
   checked-in definitions deliberately omit live connections. Never commit
   the workspace's resolved definitions to Git without a separate review.
3. Attach `OutfitterLakehouse` as the default Lakehouse in `OutfitterMetrics`.
   Run the notebook and compare its metrics with the README. It writes one
   row per metric to `outfitter_metrics`, whose `metric_value` is a count or
   integer cents as indicated by `metric`.
4. In Dev, create a semantic model over `outfitter_metrics` and a pipeline
   that runs all three dataflows, then the notebook on success, then the
   semantic model refresh on notebook success. Run it and confirm all
   activities succeeded and all three model values match the README.

Pipeline execution connections and the model definition's live bindings are
workspace setup, not source artifacts in this scaffold. Test is not a
deployment target. Do not sync an existing workload to this repository.
