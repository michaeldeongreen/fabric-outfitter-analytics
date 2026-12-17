"""Validate the scope and publish through the standard, non-bulk API."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import yaml
from fabric_cicd import FabricWorkspace, ItemType, publish_all_items
from fabric_cicd._parameter._utils import validate_parameter_file

if __package__:
    from . import connections
else:
    import connections

ROOT = Path(__file__).resolve().parents[2] / "data" / "fabric"
ZERO = str(UUID(int=0))
ACTIVITY_LISTS = {"activities", "ifTrueActivities", "ifFalseActivities", "defaultActivities"}
ITEM_REFERENCES = {"dataflowId": "Dataflow", "notebookId": "Notebook", "datasetId": "SemanticModel"}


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

    encountered, logical_ids = set(), {}
    for item in root.iterdir():
        if not item.is_dir():
            continue
        if "." not in item.name or item.name.rsplit(".", 1)[1] not in types:
            raise ValueError(f"Unapproved Fabric item: {item.name}")
        platform = read_json(item / ".platform")
        metadata = platform["metadata"]
        if item.name != f"{metadata['displayName']}.{metadata['type']}":
            raise ValueError(f"Fabric item metadata does not match {item.name}")
        logical_id = connections.guid(platform["config"].get("logicalId"), f"{item.name} logicalId")
        if logical_id in logical_ids or any(item.glob("**/*/.platform")):
            raise ValueError(f"Duplicate logical ID or nested item in {item.name}")
        logical_ids[logical_id] = metadata["type"]
        encountered.add(metadata["type"])
    if encountered != types:
        raise ValueError(f"Configured Fabric item types not present: {sorted(types - encountered)}")
    phase_index = {kind: i for i, phase in enumerate(phases) for kind in phase["item_types"]}
    dependencies = {
        "VariableLibrary": {"Lakehouse"}, "Dataflow": {"Lakehouse"},
        "SemanticModel": {"Lakehouse"}, "Ontology": {"Lakehouse"},
    }
    for kind, prerequisites in dependencies.items():
        for prerequisite in prerequisites & encountered:
            if kind in phase_index and phase_index[prerequisite] >= phase_index[kind]:
                raise ValueError(f"{prerequisite} must be in an earlier phase than {kind}")
    for folder in root.glob("*.DataPipeline"):
        for activity in activities(read_json(folder / "pipeline-content.json")["properties"]):
            props = activity.get("typeProperties", {})
            for field, expected in ITEM_REFERENCES.items():
                if field in props and logical_ids.get(str(props[field]).lower()) != expected:
                    raise ValueError(f"{folder.name}/{activity['name']}: {field} must reference a tracked {expected}")
            for value in props.values():
                kind = logical_ids.get(value.lower()) if isinstance(value, str) else None
                if kind and phase_index[kind] >= phase_index["DataPipeline"]:
                    raise ValueError(f"{folder.name}/{activity['name']}: {kind} must be in an earlier phase")
    return phases


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def check_value_set(root, workspace_id, environment):
    for library in root.glob("*.VariableLibrary"):
        if not any(v["name"] == "WorkspaceId" for v in read_json(library / "variables.json")["variables"]):
            continue
        matching = [value_set for value_set in map(read_json, (library / "valueSets").glob("*.json"))
                    if value_set["name"].casefold() == environment.casefold()]
        overrides = matching[0]["variableOverrides"] if len(matching) == 1 else []
        if ([v["value"] for v in overrides if v["name"] == "WorkspaceId"] != [workspace_id]
                or any(v["name"] == "LakehouseId" for v in overrides)):
            raise ValueError(f"{library.name} {environment} value set must match FABRIC_WORKSPACE_ID "
                             "and inherit the deployed Lakehouse")


def activities(container):
    for key in sorted(ACTIVITY_LISTS & container.keys()):
        for activity in container[key]:
            yield activity
            yield from activities(activity.get("typeProperties", {}))
    for case in container.get("cases", []):
        yield from activities(case)


def has_nested_binding(value):
    if isinstance(value, dict):
        return (bool({"externalReferences", "connection", "connectionId", "workspaceId", "groupId"} & value.keys())
                or any(has_nested_binding(child) for child in value.values()))
    return isinstance(value, list) and any(has_nested_binding(child) for child in value)


def sql_call(path):
    server, database = path.split(";")
    literals = [value.replace("#", "#(#)").replace('"', '""') for value in (server, database)]
    return f'Sql.Database("{literals[0]}", "{literals[1]}")'


def prepare_bindings(root, entries, *, workspace_id=None, settings=None, environment=None, resolved=None):
    """Validate all tracked bindings, or apply them to the publisher's temporary copy."""
    dataflows = {(e["dataflow"], e["type"]): e for e in entries if "dataflow" in e}
    runtime = {(e["activityType"], e.get("pipeline"), e.get("activity")): e
               for e in entries if "activityType" in e}
    used, source_ids = set(), set()
    for folder in sorted(root.glob("*.Dataflow")):
        path = folder / "queryMetadata.json"
        metadata = read_json(path)
        bindings = metadata["connections"]
        kinds = {b["kind"] for b in bindings}
        if len(kinds) != len(bindings) or kinds != {kind for name, kind in dataflows if name == folder.stem}:
            raise ValueError(f"{folder.name}: register each connector exactly once in connections.json")
        for binding in bindings:
            kind = binding["kind"]
            entry = dataflows[(folder.stem, kind)]
            key = entry["idVariable"]
            used.add(key)
            tracked = json.loads(binding["connectionId"])
            source_ids.add(connections.guid(tracked["DatasourceId"], str(path)))
            connections.guid(tracked["ClusterId"], str(path))
            source_path = binding["path"]
            if kind == "SQL":
                mashup = folder / "mashup.pq"
                text = mashup.read_text(encoding="utf-8")
                before = sql_call(source_path)
                if text.count(before) != 1:
                    raise ValueError(f"{folder.name}: cannot uniquely identify the SQL source in mashup.pq")
            if settings is not None:
                _, target_path, _ = connections.connection_spec(entry, settings, environment)
                if kind != "SQL" and target_path != source_path:
                    raise ValueError(f"{folder.name}: {kind} path differs; add support for rebinding its query")
            if resolved is None:
                continue
            selected = resolved[key]
            binding["connectionId"] = json.dumps({
                "ClusterId": selected["gatewayId"], "DatasourceId": selected["id"],
            }, separators=(",", ":"))
            if kind == "SQL":
                binding["path"] = target_path
                mashup.write_text(text.replace(before, sql_call(target_path), 1), encoding="utf-8")
        if resolved is not None:
            write_json(path, metadata)

    for folder in sorted(root.glob("*.DataPipeline")):
        path = folder / "pipeline-content.json"
        definition = read_json(path)
        for activity in activities(definition["properties"]):
            name, kind = activity["name"], activity["type"]
            label = f"{folder.name}/{name}"
            entry = runtime.get((kind, folder.stem, name), runtime.get((kind, None, None)))
            references = activity.get("externalReferences", {})
            if not isinstance(references, dict) or references.keys() - {"connection"}:
                raise ValueError(f"{label}: unsupported external reference")
            if "connection" in references and entry is None:
                raise ValueError(f"{label}: register the external connection in connections.json")
            if "connection" in references:
                source_ids.add(connections.guid(references["connection"], label))
            props = activity.get("typeProperties", {})
            if ({"connection", "connectionId", "externalReferences"} & props.keys()
                    or any(has_nested_binding(value) for key, value in props.items()
                           if key not in ACTIVITY_LISTS | {"cases"})):
                raise ValueError(f"{label}: unsupported nested connection or workspace reference")
            for field in {"workspaceId", "groupId"} & props.keys():
                if workspace_id and props[field] not in (ZERO, workspace_id):
                    raise ValueError(f"{label}: unsupported target reference in {field}")
                if resolved is not None:
                    props[field] = workspace_id
            if entry is not None:
                key = entry["idVariable"]
                if entry.get("activity") and key in used:
                    raise ValueError(f"{label}: scoped connection selector matches multiple activities")
                used.add(key)
                if resolved is not None:
                    activity.setdefault("externalReferences", {})["connection"] = resolved[key]["id"]
        if resolved is not None:
            write_json(path, definition)
    unused = {e["idVariable"] for e in entries} - used
    if unused:
        raise ValueError(f"Unused connection bindings: {', '.join(sorted(unused))}")
    return source_ids


def check_resolved(resolved, entries, settings, environment, workspace_id, source_ids):
    if set(resolved) != {entry["idVariable"] for entry in entries}:
        raise ValueError("Resolved connections do not match the registry")
    seen = {*source_ids, workspace_id}
    for entry in entries:
        key = entry["idVariable"]
        record = resolved[key]
        cid = connections.guid(record.get("id"), key)
        if cid in seen or (key in settings and cid != connections.guid(settings[key], key)):
            raise ValueError(f"{key}: resolved connection conflicts with the configured or source bindings")
        seen.add(cid)
        if "dataflow" in entry:
            connections.guid(record.get("gatewayId"), f"{key} gateway ID")
        _, target_path, _ = connections.connection_spec(entry, settings, environment)
        if record.get("path") != target_path:
            raise ValueError(f"{key}: resolved connection path does not match the configured target")


def _publish_phases(workspace_id, credential, root, phases, environment):
    for phase in phases:
        workspace = FabricWorkspace(
            workspace_id=workspace_id,
            environment=environment,
            repository_directory=str(root),
            item_type_in_scope=phase["item_types"],
            token_credential=credential,
        )
        publish_all_items(workspace)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--environment")
    parser.add_argument("--settings", type=Path)
    parser.add_argument("--bindings", type=Path)
    parser.add_argument("--setup-connections", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--variable-names", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--resolve", action="store_true")
    mode.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    entries = connections.load_registry(args.root / "connections.json")
    if args.variable_names:
        print("\n".join(connections.variable_names(entries, args.setup_connections)))
        return
    phases = load_phases(args.root)
    if not (args.preflight or args.resolve or args.publish):
        prepare_bindings(args.root, entries)
        print("Validated Fabric scope and connection bindings: " + ", ".join(p["name"] for p in phases))
        return
    if not args.environment or not args.settings or ((args.resolve or args.publish) and not args.bindings):
        parser.error("Target operations require --environment and --settings; resolution and publishing also require --bindings")
    settings = read_json(args.settings)
    workspace_id = connections.guid(settings.get("FABRIC_WORKSPACE_ID"), "FABRIC_WORKSPACE_ID")
    check_value_set(args.root, workspace_id, args.environment)
    if not validate_parameter_file(str(args.root), environment=args.environment):
        raise ValueError("Invalid native Fabric parameter.yml")
    for entry in entries:
        connections.connection_spec(entry, settings, args.environment)
        key = entry["idVariable"]
        if key in settings:
            connections.guid(settings[key], key)
    if args.setup_connections:
        connections.guid(settings.get(connections.ADMIN_GROUP), connections.ADMIN_GROUP)
    target = {"workspace_id": workspace_id, "settings": settings, "environment": args.environment}
    source_ids = prepare_bindings(args.root, entries, **target)
    saved = [connections.guid(settings[e["idVariable"]], e["idVariable"])
             for e in entries if e["idVariable"] in settings]
    if len(set(saved)) != len(saved) or set(saved) & (source_ids | {workspace_id}):
        raise ValueError("Saved connection IDs must be distinct and must not reuse source bindings")
    if args.preflight:
        return
    from azure.identity import AzureCliCredential

    credential = AzureCliCredential()
    if args.resolve:
        resolved = connections.resolve(entries, settings, args.environment, connections.fabric_request(credential),
                                       allow_create=args.setup_connections, source_ids=source_ids)
        check_resolved(resolved, entries, settings, args.environment, workspace_id, source_ids)
        write_json(args.bindings, {"workspaceId": workspace_id, "environment": args.environment,
                                  "connections": resolved})
        return
    bindings = read_json(args.bindings)
    if bindings["workspaceId"] != workspace_id or bindings["environment"] != args.environment:
        raise ValueError("Resolved connections do not match the target")
    check_resolved(bindings["connections"], entries, settings, args.environment, workspace_id, source_ids)
    with TemporaryDirectory(prefix="outfitter-fabric-") as directory:
        root = Path(directory) / "fabric"
        shutil.copytree(args.root, root)
        prepare_bindings(root, entries, resolved=bindings["connections"], **target)
        _publish_phases(workspace_id, credential, root, phases, args.environment)


if __name__ == "__main__":
    main()
