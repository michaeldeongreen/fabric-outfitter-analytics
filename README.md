# Outfitter Analytics Lab

A Microsoft Fabric sample for a fictional equipment outfitter. Its invented
rows are seeded into Azure SQL and read by three Dataflow Gen2 items.
The SQL seed and acceptance metrics can also be checked offline.

| Dataflow | Lakehouse table | Acceptance metric |
| --- | --- | --- |
| Reservations | `reservations` | 2 confirmed bookings |
| GearSales | `gear_sales` | 11,350 cents of line sales |
| EquipmentMaintenance | `equipment_maintenance` | 9,500 cents of completed work |

Run `node --test` to check the seed totals and source layout offline.
The Fabric item folder is `data/fabric`. Connect the designated Dev workspace
to `develop` at `/data/fabric` only after reviewing the impact on any existing
items. See [Dev setup](docs/dev-setup.md) for target-specific bindings.

The tracked workload includes three Gen2 dataflows, their three validation
notebooks, a shared Lakehouse, `OutfitterConfig` variable library, the
`OutfitterAnalytics` Direct Lake semantic model, `OutfitterOntology` with three
keyed entity types, and the `OutfitterRefresh` pipeline. An additional metrics
notebook persists the acceptance totals. The eight-activity pipeline refreshes
each input, validates its rows and unique keys, computes metrics, then waits for
a transactional semantic-model refresh. All model and ontology tables read the
same synthetic Delta data; no relationships are inferred between unrelated keys.

`main` is the release branch. CI uses no cloud credentials. A merged PR that
changes `data/fabric` needs exactly one `major`, `minor`, or `patch` label.
The release workflow verifies merge history and creates a `data-v*` tag,
starting at `data-v0.1.0`. The Fabric package workflow verifies the tag and
commit, validates the configured publication scope offline, and packages the
source. Test publication and optional Workspace Identity connection setup
require explicit opt-in and environment approval. See [Fabric release](docs/fabric-release.md)
for prerequisites and connection onboarding.
