# Outfitter Analytics Lab

A Microsoft Fabric sample for a fictional equipment outfitter. The inputs are
invented, inline rows. No cloud credentials, external source, or paid Azure
SQL resource is needed to evaluate the sample data.

| Dataflow | Lakehouse table | Acceptance metric |
| --- | --- | --- |
| Reservations | `reservations` | 2 confirmed bookings |
| GearSales | `gear_sales` | 11,350 cents of line sales |
| EquipmentMaintenance | `equipment_maintenance` | 9,500 cents of completed work |

Run `node --test` to check the fixture totals and source layout offline.
The Fabric item folder is `data/fabric`. Connect the designated Dev workspace
to `develop` at `/data/fabric` only after reviewing the impact on any existing
items. See [Dev setup](docs/dev-setup.md) for private Lakehouse bindings and
the pipeline and semantic-model bootstrap definitions in `data/bootstrap`.

`main` is the release branch. CI uses no cloud credentials. A merged PR that
changes `data/fabric` and has exactly one of `major`, `minor`, or `patch`
is eligible for a `data-v*` tag, starting at `data-v0.1.0`. The tagger verifies
the commit reported by GitHub is on `main`; direct pushes aren't release
paths. From `main`, manually dispatch **Package Fabric release** with the tag
and its full commit SHA to produce a source archive. It never deploys.
