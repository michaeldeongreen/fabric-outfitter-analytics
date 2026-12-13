"""Validate the scope and publish through the standard, non-bulk API."""

import argparse
import os
from pathlib import Path
from uuid import UUID

import yaml
from fabric_cicd import FabricWorkspace, ItemType, publish_all_items

ROOT = Path(__file__).resolve().parents[2] / "data" / "fabric"


class UniqueKeyLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str) or key in result:
            raise ValueError(f"Invalid or duplicate config key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping
)


def load_phases(root=ROOT):
    config = yaml.load((root / "deployment-config.yml").read_text(encoding="utf-8"),
                       Loader=UniqueKeyLoader)
    if not isinstance(config, dict) or set(config) != {"phases"}:
        raise ValueError("Config must contain only phases")
    phases = config["phases"]
    if not isinstance(phases, list) or not phases:
        raise ValueError("At least one phase is required")
    names, types = set(), set()
    supported = {item.value for item in ItemType}
    for phase in phases:
        if not isinstance(phase, dict) or set(phase) != {"name", "item_types"}:
            raise ValueError("Each phase requires only name and item_types")
        name, scope = phase["name"], phase["item_types"]
        if not isinstance(name, str) or not name.strip() or name != name.strip() or name in names:
            raise ValueError("Phase names must be nonempty and unique")
        names.add(name)
        if not isinstance(scope, list) or not scope:
            raise ValueError(f"Phase {name} requires a nonempty item scope")
        for item_type in scope:
            if not isinstance(item_type, str) or item_type not in supported or item_type in types:
                raise ValueError(f"Unsupported or duplicate item type: {item_type!r}")
            types.add(item_type)

    # Every item directory must be explicitly classified; never silently omit one.
    for item in root.iterdir():
        if item.is_dir() and not item.name.startswith("."):
            if "." not in item.name or item.name.rsplit(".", 1)[1] not in types:
                raise ValueError(f"Unapproved Fabric item: {item.name}")
    return phases


def _publish_phases(workspace_id, environment, credential, root=ROOT):
    """Validate before writes; use a fresh workspace per barrier, with no deletion."""
    preflight(root)
    phases = load_phases(root)
    for phase in phases:
        workspace = FabricWorkspace(
            workspace_id=workspace_id,
            environment=environment,
            repository_directory=str(root),
            item_type_in_scope=phase["item_types"],
            token_credential=credential,
        )
        publish_all_items(workspace)


def preflight(root=ROOT, environ=None):
    """Reject incomplete Test releases before authentication or any Fabric write."""
    load_phases(root)
    environ = os.environ if environ is None else environ
    names = (
        "AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_SUBSCRIPTION_ID",
        "FABRIC_WORKSPACE_ID", "FABRIC_PIPELINE_NOTEBOOK_CONNECTION_ID",
        "FABRIC_SEMANTIC_MODEL_REFRESH_CONNECTION_ID",
        "FABRIC_RESERVATIONS_SQL_SOURCE_CONNECTION_ID",
        "FABRIC_GEAR_SALES_SQL_SOURCE_CONNECTION_ID",
        "FABRIC_EQUIPMENT_MAINTENANCE_SQL_SOURCE_CONNECTION_ID",
    )
    for name in names:
        try:
            value = UUID(environ.get(name, ""))
            if not value.int:
                raise ValueError
        except (ValueError, AttributeError, TypeError):
            raise ValueError(f"{name} must be a nonzero UUID") from None

    # The tracked definitions still contain Dev SQL, Lakehouse and connection
    # references. There is no validated Test rewrite/read-back contract yet.
    # This is intentionally not controlled by an input or environment flag.
    raise RuntimeError(
        "Test publication blocked: target Lakehouse and destination OAuth bindings "
        "must exist, and dataflow, model, ontology and pipeline rebinding must be "
        "implemented and verified."
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.preflight or args.publish:
        preflight()
        if args.publish:
            from azure.identity import AzureCliCredential

            _publish_phases(os.environ["FABRIC_WORKSPACE_ID"], "Test", AzureCliCredential())
    else:
        phases = load_phases()
        print("Validated Fabric phase scope: " + ", ".join(phase["name"] for phase in phases))
        print("No Fabric connection or deployment was attempted.")


if __name__ == "__main__":
    main()
