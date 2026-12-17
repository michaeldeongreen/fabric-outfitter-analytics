# Fabric release

The publisher uses standard, non-bulk `fabric-cicd` 1.4.0. The phase list in
[`deployment-config.yml`](../data/fabric/deployment-config.yml) deploys the
Lakehouse first, the workloads second, and the pipeline last. Each phase creates
a fresh library client so it can resolve IDs assigned by the previous phase.
It does not delete orphaned items or run dataflows, notebooks, or pipelines.

To add an item, commit its Fabric Git folder under `data/fabric`. If its type
is already in scope, no phase change is needed. For a new supported type, add
it to one phase after its prerequisites. Use
[`parameter.yml`](../data/fabric/parameter.yml) for deploy-time workspace and
item references. The `OutfitterConfig` library's `Test` value set overrides
`WorkspaceId` and inherits the Lakehouse ID resolved at deployment.

## Add a connection or activity

[`connections.json`](../data/fabric/connections.json) lists the eight bindings:
three Azure SQL sources, three Lakehouse destinations, one Notebook activity
connection, and one semantic-model refresh connection. Entries name environment
variables, not their values. Fabric definitions supply the item and activity
inventory, including nested activities and pipeline dependencies.

| Change | What to edit |
| --- | --- |
| Add a SQL-to-Lakehouse Gen2, e.g. `RentalReturns` | Commit the Gen2 definition and add a SQL `auto` and Lakehouse `existing` entry with `dataflow: RentalReturns` in the registry. Reuse `FABRIC_SQL_SERVER` and `FABRIC_SQL_DATABASE`, or point the new SQL entry to separate environment variables for a different database. Create and share its OAuth destination once. No Python or workflow edit is needed for this shape. |
| Add a Gen2 with a different Organizational OAuth source | Create and share that source in each target and add an `existing` / `OAuth2` entry. If it uses Gen2's `kind`, `path`, and `{ClusterId, DatasourceId}` binding and the query path stays the same, configure its `pathVariable` and connection ID with no code changes. A different query path or binding shape needs a reviewed adapter; the publisher won't guess how to rewrite it. |
| Add a pipeline activity | Edit the pipeline definition. Activities without a target need no registry entry. Supported runtime activities reuse the entry selected by `activityType`; add `pipeline` and `activity` to select a different connection for one named activity. An unregistered external connection or unfamiliar binding shape stops publication. |

Names use `<workspace-name-without-environment-suffix>-<registry-name>-<environment>`.
For example, `fabric-outfitter-ws-test` and `reservations-lakehouse-destination`
produce `fabric-outfitter-ws-reservations-lakehouse-destination-test`.

## Approval and first deployment

Tag pushes and manual runs with `deploy` off only check and package definitions.
The current release verifier requires a published `data-vX.Y.Z` tag reachable
from `main` and an exact commit SHA. The existing tag workflow's `GITHUB_TOKEN`
does not trigger a second workflow; use the manual workflow when authorized.
Manual publishing additionally requires `deploy: true` and approval through
the GitHub `test` environment. Keep `@michaeldeongreen` as the sole required
reviewer with administrator bypass disabled. The deploy job uses the checked-out
workflow's publisher, not scripts from the release artifact. Its connection
registry must match the one in the release package. `setup_connections` is
off by default and requires `deploy: true` and the same approval.

Before the first approved Test run:

- Set `FABRIC_WORKSPACE_ID`, `FABRIC_WORKSPACE_NAME`, `FABRIC_SQL_SERVER` and
  `FABRIC_SQL_DATABASE` in the GitHub `test` environment. For automatic setup,
  add `FABRIC_CONNECTION_ADMINS_GROUP_ID` (the approved Entra group's object ID).
  Save a fine-grained PAT as the `GH_ENV_VARIABLES_TOKEN` **environment secret**,
  not as a variable. Suggested PAT name: `Outfitter Test Environment Variables PAT`.
  Restrict it to this repository with **Environments: read/write** for setup.
  Fabric authentication uses OIDC, not this PAT.
- Create the three Test Lakehouse destination connections using **Organizational
  account** (OAuth), share them with the deployment identity, and save their ID
  variables from the registry. Workspace Identity is used for the SQL sources
  and pipeline activities, not for these Gen2 Lakehouse destinations. If the
  Fabric UI needs a Lakehouse first, arrange a separately approved bootstrap.
- Before setup, reconcile any saved IDs for previously provisioned Test
  connections with the registry naming and access rules. Incompatible IDs stop
  the run; automation does not rename, overwrite, elevate, or delete existing
  connections. Existing automatic connections must already grant the approved
  group the Owner role when setup is requested.
- Resume Fabric capacity and verify the Test deployment identity's OIDC
  federation, Fabric access, and connection creation permissions. The Test
  workspace identity needs SQL read access and Fabric access for its activities.
  SQL is seeded separately; that does not populate Test Lakehouse tables.
- Verify how the Direct Lake model and ontology import behaves before any
  tables exist. If import needs tables, use a separately approved dataflow
  bootstrap before publishing dependent items. A clean or repeat Test deployment
  and runtime refresh have not been verified.

On the first approved setup run, Actions validates saved IDs, looks up exact
names for missing IDs, and creates only missing supported Workspace Identity
connections. It verifies the approved group's Owner role on those connections.
Actions saves only absent connection ID variables, reads them back, and uses
the resolved IDs in the same run. If a create or readback fails, inspect the
target before retrying; setup is not rolled back. Later deployments leave
`setup_connections` off and reuse the connections. The three OAuth sign-ins are
not repeated unless the credentials require reauthentication or the connections
are replaced.

See [Dataflow Gen2 CI/CD](https://learn.microsoft.com/en-us/fabric/data-factory/dataflow-gen2-cicd-and-git-integration)
and [Fabric item-type guidance](https://microsoft.github.io/fabric-cicd/1.4.0/reference/item_types/).
