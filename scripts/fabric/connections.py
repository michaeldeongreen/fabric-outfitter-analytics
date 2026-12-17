"""Resolve the reviewed Fabric connection registry without writing GitHub settings."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

FABRIC_URL = "https://api.fabric.microsoft.com"
WORKSPACE_SETTINGS = {"FABRIC_WORKSPACE_ID", "FABRIC_WORKSPACE_NAME"}
ADMIN_GROUP = "FABRIC_CONNECTION_ADMINS_GROUP_ID"
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
VARIABLE = r"FABRIC_[A-Z0-9_]+"
METHODS = {"SQL": "SQL", "Notebook": "Notebook.Actions", "PowerBIDatasets": "PowerBIDatasets.Actions"}


def guid(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[a-fA-F0-9-]{36}", value):
        raise ValueError(f"{field} must be a nonzero UUID")
    parsed = UUID(value)
    if not parsed.int or str(parsed) != value.lower():
        raise ValueError(f"{field} must be a nonzero UUID")
    return str(parsed)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def load_registry(path):
    config = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if not isinstance(config, dict) or set(config) != {"connections"}:
        raise ValueError("Connection registry must contain only connections")
    entries = config["connections"]
    if not isinstance(entries, list) or not entries:
        raise ValueError("Connection registry must contain a nonempty list")
    names, ids, bindings = set(), set(), set()
    common = {"name", "type", "authentication", "mode", "idVariable"}
    for entry in entries:
        if not isinstance(entry, dict) or any(not isinstance(value, str) or not value.strip()
                                              for value in entry.values()) or not common <= entry.keys():
            raise ValueError("Connection entries require nonempty string fields")
        kind, mode, auth = (entry[key] for key in ("type", "mode", "authentication"))
        fields = set(common)
        if "dataflow" in entry:
            fields.add("dataflow")
            binding = ("dataflow", entry["dataflow"], kind)
        elif "activityType" in entry:
            fields.add("activityType")
            if "pipeline" in entry or "activity" in entry:
                fields |= {"pipeline", "activity"}
            binding = ("activity", entry["activityType"], entry.get("pipeline"), entry.get("activity"))
        else:
            raise ValueError(f"{entry['name']}: expected a dataflow or activity binding")
        if kind == "SQL":
            fields |= {"serverVariable", "databaseVariable"}
        elif kind not in {"Lakehouse", "Notebook", "PowerBIDatasets"} or "pathVariable" in entry:
            fields.add("pathVariable")
        if (set(entry) != fields or not re.fullmatch(SLUG, entry["name"])
                or not all(re.fullmatch(VARIABLE, entry[key]) for key in fields if key.endswith("Variable"))
                or not ((mode == "auto" and auth == "WorkspaceIdentity" and kind in METHODS)
                        or (mode == "existing" and auth in {"OAuth2", "WorkspaceIdentity"}))):
            raise ValueError(f"{entry['name']}: unsupported connection settings")
        if entry["name"] in names or entry["idVariable"] in ids or binding in bindings:
            raise ValueError(f"{entry['name']}: duplicate name, variable, or binding")
        names.add(entry["name"])
        ids.add(entry["idVariable"])
        bindings.add(binding)
    inputs = {value for entry in entries for key, value in entry.items()
              if key != "idVariable" and key.endswith("Variable")}
    if ids & inputs or (ids | inputs) & (WORKSPACE_SETTINGS | {ADMIN_GROUP}):
        raise ValueError("Registry variables must not overlap connection IDs or reserved target settings")
    return entries


def variable_names(entries, setup=False):
    names = WORKSPACE_SETTINGS | {value for entry in entries for key, value in entry.items()
                                  if key.endswith("Variable")}
    return sorted(names | ({ADMIN_GROUP} if setup else set()))


def setting(settings, key):
    value = settings.get(key)
    if not isinstance(value, str) or not value or value != value.strip() or any(c in value for c in "\r\n"):
        raise ValueError(f"Set {key} in the target GitHub Environment")
    return value


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fabric_request(credential):
    opener = build_opener(NoRedirect())

    def request(method, path, body=None):
        token = credential.get_token(f"{FABRIC_URL}/.default").token
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = Request(f"{FABRIC_URL}/v1{path}", data=data, method=method, headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        })
        try:
            with opener.open(req, timeout=30) as response:
                if response.status != (201 if method == "POST" else 200):
                    raise RuntimeError(f"Unexpected Fabric {method} status {response.status}")
                return json.load(response)
        except (HTTPError, URLError, TimeoutError) as exc:
            status = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else "transport failure"
            advice = "; reconcile the resource before retrying" if method == "POST" else ""
            raise RuntimeError(f"Fabric {method} {path.split('?')[0]}: {status}{advice}") from None

    return request


def pages(request, collection):
    origin = urlsplit(FABRIC_URL + "/v1" + collection)
    query = parse_qs(origin.query)
    path, seen = collection, set()
    for _ in range(100):
        page = request("GET", path)
        if not isinstance(page.get("value"), list):
            raise ValueError("Malformed Fabric collection")
        yield from page["value"]
        token = page.get("continuationToken")
        if not token and page.get("continuationUri"):
            uri = urlsplit(page["continuationUri"])
            if (uri.scheme, uri.netloc, uri.path) != (origin.scheme, origin.netloc, origin.path):
                raise ValueError("Unexpected Fabric continuation URI")
            tokens = parse_qs(uri.query).get("continuationToken", [])
            if len(tokens) != 1:
                raise ValueError("Fabric continuation URI must provide exactly one token")
            token = tokens[0]
        elif isinstance(token, str):
            token = unquote(token)
        if token is None or token == "":
            return
        if not isinstance(token, str) or token in seen:
            raise ValueError("Invalid or repeated Fabric continuation token")
        seen.add(token)
        path = f"{origin.path.removeprefix('/v1')}?{urlencode({**query, 'continuationToken': token}, doseq=True)}"
    raise ValueError("Fabric collection exceeded 100 pages")


def connection_spec(entry, settings, environment):
    workspace_name = setting(settings, "FABRIC_WORKSPACE_NAME")
    stage = environment.lower()
    if not re.fullmatch(SLUG, stage) or not re.fullmatch(SLUG, workspace_name):
        raise ValueError("Expected lowercase slug naming for workspace and environment")
    stem = workspace_name.removesuffix(f"-{stage}")
    params, path = {}, None
    if entry["type"] == "SQL":
        params = {name: setting(settings, entry[f"{name}Variable"]) for name in ("server", "database")}
        if any(";" in value for value in params.values()):
            raise ValueError(f"{entry['name']}: SQL settings must not contain semicolons")
        path = f"{params['server']};{params['database']}"
    elif "pathVariable" in entry:
        path = setting(settings, entry["pathVariable"])
    elif entry["type"] == "Lakehouse":
        path = "Lakehouse"
    return f"{stem}-{entry['name']}-{stage}", path, params


def creation_body(entry, name, params, catalog):
    kind, auth = entry["type"], entry["authentication"]
    method = METHODS[kind]
    matches = [item for item in catalog if item["type"] == kind]
    if len(matches) != 1 or auth not in matches[0]["supportedCredentialTypes"]:
        raise ValueError(f"{kind} does not advertise {auth}")
    capability = matches[0]
    if kind == "SQL" and "Encrypted" not in capability["supportedConnectionEncryptionTypes"]:
        raise ValueError("SQL does not advertise encrypted connections")
    methods = [item for item in capability["creationMethods"] if item["name"] == method]
    if len(methods) != 1:
        raise ValueError(f"Fabric did not advertise {method}")
    advertised = {p["name"]: p for p in methods[0]["parameters"]}
    if (any(p["required"] and key not in params for key, p in advertised.items())
            or any(advertised.get(key, {}).get("dataType") != "Text" for key in params)):
        raise ValueError(f"Unexpected creation parameters for {method}")
    credentials = {"credentials": {"credentialType": auth}}
    if kind == "SQL":
        credentials.update(singleSignOnType="None", connectionEncryption="Encrypted", skipTestConnection=False)
    elif capability.get("supportsSkipTestConnection") is True:
        credentials["skipTestConnection"] = True
    return {
        "displayName": name, "connectivityType": "ShareableCloud", "allowUsageInUserControlledCode": False,
        "connectionDetails": {"type": kind, "creationMethod": method, "parameters": [
            {"name": key, "dataType": "Text", "value": value} for key, value in params.items()
        ]},
        "credentialDetails": credentials,
        **({"privacyLevel": "Organizational"} if kind == "SQL" else {}),
    }


def group_owner(request, cid, group, *, new=False):
    path = f"/connections/{cid}/roleAssignments"

    def roles():
        return [r for r in pages(request, path) if r["principal"]["id"].lower() == group]

    assignments = roles()
    if new and not assignments:
        request("POST", path, {"principal": {"id": group, "type": "Group"}, "role": "Owner"})
        assignments = roles()
    if (len(assignments) != 1 or assignments[0]["principal"]["type"] != "Group"
            or assignments[0]["role"] != "Owner"):
        raise ValueError(f"Connection {cid}: have its owner verify the approved group's Owner role")


def resolve(entries, settings, environment, request, *, allow_create=False, source_ids=()):
    workspace_id = guid(settings.get("FABRIC_WORKSPACE_ID"), "FABRIC_WORKSPACE_ID")
    workspace = request("GET", f"/workspaces/{workspace_id}")
    if (workspace["id"] != workspace_id or workspace["displayName"] != setting(settings, "FABRIC_WORKSPACE_NAME")
            or not workspace.get("capacityId")):
        raise ValueError("Fabric returned a different workspace or no capacity assignment")
    identity = workspace.get("workspaceIdentity") or {}
    if any(entry["authentication"] == "WorkspaceIdentity" for entry in entries):
        guid(identity.get("servicePrincipalId"), "Target Workspace Identity")
    group = guid(settings.get(ADMIN_GROUP), ADMIN_GROUP) if allow_create else None
    resolved, pending, inventory = {}, [], None

    def accept(entry, cid, name, path, *, new=False):
        key = entry["idVariable"]
        cid = guid(cid, key)
        if cid == workspace_id or cid in source_ids or any(r["id"] == cid for r in resolved.values()):
            raise ValueError(f"{key}: connection ID reuses a workspace, source, or another target binding")
        record = request("GET", f"/connections/{cid}")
        details = record["connectionDetails"]
        credentials = record["credentialDetails"]
        if (record["id"] != cid or record["displayName"] != name or record["connectivityType"] != "ShareableCloud"
                or details["type"].casefold() != entry["type"].casefold()
                or credentials["credentialType"] != entry["authentication"]
                or record.get("myRole") not in {"User", "UserWithReshare", "Owner"}
                or (path is not None and details.get("path") != path)
                or (entry["type"] == "SQL" and credentials.get("connectionEncryption") != "Encrypted")
                or (entry["authentication"] == "WorkspaceIdentity"
                    and record.get("allowUsageInUserControlledCode") is True)):
            raise ValueError(f"{key}: incompatible or inaccessible connection; expected {name}, no replacement created")
        binding = {"id": cid}
        if "dataflow" in entry:
            binding["gatewayId"] = guid(record.get("gatewayId"), f"{key} gateway ID")
        if path is not None:
            binding["path"] = path
        if group and entry["mode"] == "auto":
            group_owner(request, cid, group, new=new)
        resolved[key] = binding

    for entry in entries:
        key = entry["idVariable"]
        name, path, params = connection_spec(entry, settings, environment)
        if key in settings:
            accept(entry, settings[key], name, path)
            continue
        if inventory is None:
            inventory = list(pages(request, "/connections"))
        matches = [item for item in inventory if item["displayName"] == name]
        if len(matches) > 1:
            raise ValueError(f"{key}: multiple connections named {name}")
        if matches:
            accept(entry, matches[0]["id"], name, path)
        elif entry["mode"] == "existing":
            auth = entry["authentication"]
            raise ValueError(f"Create and share {name} in Fabric using {auth}, then set {key}")
        else:
            pending.append((entry, name, path, params))
    if pending and not allow_create:
        raise ValueError("Missing automatic connections; enable approved setup: "
                         + ", ".join(entry["idVariable"] for entry, *_ in pending))
    if pending:
        catalog = list(pages(request, "/connections/supportedConnectionTypes?showAllCreationMethods=true"))
        payloads = [creation_body(entry, name, params, catalog) for entry, name, _, params in pending]
        for (entry, name, path, _), body in zip(pending, payloads, strict=True):
            created = request("POST", "/connections", body)
            accept(entry, created["id"], name, path, new=True)
    return resolved
