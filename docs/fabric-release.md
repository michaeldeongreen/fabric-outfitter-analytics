# Fabric release first pass

CI checks the tracked item types against `data/fabric/deployment-config.yml`
using `fabric-cicd` 1.4.0, without signing in. The ordered phases are a
proposed starting point: Lakehouse first, then the library, dataflows,
notebooks, model and ontology, then the pipeline. The library controls ordering
within a phase. This ordering has not been verified by a clean or repeat
deployment. Add each new supported item type to exactly one phase after
reviewing its dependencies; instances of an approved type need no config
change. Unknown types fail validation.

The tag workflow checks and packages the verified source revision, including
the phase configuration and publisher code.
Tags pushed by the existing release workflow's `GITHUB_TOKEN` do not start a
second push-triggered workflow; the existing manual package dispatch can select
an already published tag and exact commit. No automatic release chain is implied.
The planned release job downloads the checked package by artifact ID, checks its
source SHA and references the protected `test` environment before using the
configured OIDC identity. **Publishing remains blocked**: the job is disabled,
and its preflight independently fails even if all existing variables are present.
The non-bulk loop uses a fresh workspace per phase and has no orphan deletion
or workload execution. Neither the loop nor this job is deploy-ready.

## Blockers before publishing

- The `test` environment must keep **@michaeldeongreen as its only required
  reviewer**, disallow administrator bypass, and restrict eligible refs as
  appropriate. Configure self-review according to who initiates releases: preventing
  self-review means the sole reviewer cannot approve a run they initiated.
  Environment protection is configured on GitHub, not guaranteed by YAML. The
  disabled job does not currently request approval.
- Resolve and validate target-specific definitions before **any** write. The
  model and ontology still contain Dev Lakehouse bindings. The pipeline needs
  target item references and separate runtime connections. Dataflows contain
  Dev SQL and Lakehouse bindings that must be replaced with target-specific
  connections and destinations. Test has SQL connections but not the target
  Lakehouse or its destination OAuth connections. Dataflow metadata stores
  a composite `ClusterId`/`DatasourceId` string. The API's gateway and
  connection IDs worked for the Dev SQL bindings; the corresponding Test
  bindings have not been verified. Implement fail-closed substitution and
  connection access checks before removing the code-level stop.
  The Test variable-library value set must resolve to Test values. A fresh Test
  Lakehouse has no tables; determine the safe ordering for data creation and
  Direct Lake model/ontology import rather than assuming a definitions-only
  deployment can complete. Never fall back to Dev IDs or connections.
- Verify target capacity, tenant settings, workspace and connection permissions,
  runner reachability, an approved deployment identity and its token path.
  Deployment identity, workspace runtime identity, and dataflow connection
  ownership are separate. No credentials or identities are provisioned here.
- Verify the actual OIDC federation and Fabric token path, and complete and
  review binding preflight and parameterization;
  validate the exact packaged revision and dependency set, serialize by target
  workspace, and keep publishing behind the protected environment. Pin and hash
  the complete dependency graph before relying on reproducible releases:
  direct dependencies are pinned here, transitive dependencies are not. The
  preflight verifies UUID-shaped inputs, not resource existence, access or
  target correctness. It deliberately refuses even valid-looking inputs.
  Review the trust boundary before allowing artifact-supplied scripts to run
  in an OIDC-enabled job. Workflow concurrency does not lock out external
  operators and can replace a pending run.
- With separate authorization, verify a clean deployment and a repeat in an
  isolated workspace, read back definitions and bindings, then separately
  approve and verify execution/refresh. Inspect service state after failure or
  cancellation; deployment is not rollback of data or runtime effects.

The job reads `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`,
`FABRIC_WORKSPACE_ID`, `FABRIC_PIPELINE_NOTEBOOK_CONNECTION_ID`,
`FABRIC_SEMANTIC_MODEL_REFRESH_CONNECTION_ID` and the three
`FABRIC_*_SQL_SOURCE_CONNECTION_ID` variables from the `test` environment.
It does not create connections, identities or resources.

Dataflow Gen2 public APIs and Ontology are preview. Microsoft documents that
dataflow connections are not source controlled, and that initial deployment
may need a manual publish and refresh. Definition publication is not proof of
runtime readiness. See [item-type guidance](https://microsoft.github.io/fabric-cicd/1.4.0/reference/item_types/),
[Dataflow Gen2 CI/CD](https://learn.microsoft.com/en-us/fabric/data-factory/dataflow-gen2-cicd-and-git-integration),
[dataflow definitions](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/dataflow-definition),
[connection GET](https://learn.microsoft.com/en-us/rest/api/fabric/core/connections/get-connection),
and [environment protection](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments).
