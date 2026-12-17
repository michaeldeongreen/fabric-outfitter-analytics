import unittest
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from scripts.fabric import connections, publisher


class ResolverTests(unittest.TestCase):
    def setUp(self):
        registry = connections.load_registry(publisher.ROOT / "connections.json")
        self.entries = [registry[index] for index in (0, 1, 6, 7)]
        self.settings = {
            "FABRIC_WORKSPACE_ID": str(uuid4()),
            "FABRIC_WORKSPACE_NAME": "demo-ws-test",
            "FABRIC_SQL_SERVER": "test.example.com",
            "FABRIC_SQL_DATABASE": "sample",
            connections.ADMIN_GROUP: str(uuid4()),
        }
        self.manual = self.entries[1]["idVariable"]
        self.records, self.posts, self.roles = {}, [], {}
        self.settings[self.manual] = self.record("demo-ws-reservations-lakehouse-destination-test",
                                                  "Lakehouse", "OAuth2", "Lakehouse")

    def record(self, name, kind, auth, path):
        cid = str(uuid4())
        self.records[cid] = {
            "id": cid, "displayName": name, "connectivityType": "ShareableCloud", "myRole": "Owner",
            "gatewayId": str(uuid4()), "connectionDetails": {"type": kind, "path": path},
            "credentialDetails": {"credentialType": auth, "connectionEncryption": "Encrypted"},
        }
        self.roles[cid] = []
        return cid

    def request(self, method, path, body=None):
        parts = urlsplit(path)
        if method == "POST":
            self.posts.append((path, body))
            if path == "/connections":
                details = body["connectionDetails"]
                params = ";".join(p["value"] for p in details["parameters"])
                return {"id": self.record(body["displayName"], details["type"], "WorkspaceIdentity", params)}
            self.roles[path.split("/")[2]].append(body)
            return body
        if path == f"/workspaces/{self.settings['FABRIC_WORKSPACE_ID']}":
            return {"id": self.settings["FABRIC_WORKSPACE_ID"], "displayName": "demo-ws-test",
                    "capacityId": str(uuid4()), "workspaceIdentity": {"servicePrincipalId": str(uuid4())}}
        if parts.path == "/connections":
            records = list(self.records.values())
            if len(records) > 1 and not parts.query:
                return {"value": records[:1], "continuationToken": "A%3D"}
            if parts.query:
                self.assertEqual(parse_qs(parts.query), {"continuationToken": ["A="]})
                return {"value": records[1:]}
            return {"value": records}
        if path == "/connections/supportedConnectionTypes?showAllCreationMethods=true":
            return {"value": [
                {"type": kind, "supportedCredentialTypes": ["WorkspaceIdentity"],
                 "supportedConnectionEncryptionTypes": ["Encrypted"], "supportsSkipTestConnection": True,
                 "creationMethods": [{"name": creation, "parameters": [
                     {"name": name, "dataType": "Text", "required": True} for name in parameters
                 ]}]}
                for kind, creation, parameters in (("SQL", "SQL", ("server", "database")),
                                                   ("Notebook", "Notebook.Actions", ()),
                                                   ("PowerBIDatasets", "PowerBIDatasets.Actions", ()))
            ]}
        if path.endswith("/roleAssignments"):
            return {"value": self.roles[path.split("/")[2]]}
        return self.records[path.split("/")[2]]

    def resolve(self, setup=False):
        return connections.resolve(self.entries, self.settings, "test", self.request, allow_create=setup)

    def test_setup_creates_and_verifies_group_then_reuses_with_no_writes(self):
        with self.assertRaisesRegex(ValueError, "enable approved setup"):
            self.resolve()
        self.assertEqual(self.posts, [])
        resolved = self.resolve(setup=True)
        self.assertEqual(len(self.posts), 6)
        sql_path, sql_body = self.posts[0]
        self.assertEqual(sql_path, "/connections")
        self.assertEqual(sql_body["credentialDetails"], {
            "credentials": {"credentialType": "WorkspaceIdentity"}, "connectionEncryption": "Encrypted",
            "singleSignOnType": "None", "skipTestConnection": False,
        })
        self.assertEqual([body["connectionDetails"]["creationMethod"] for path, body in self.posts
                          if path == "/connections"], ["SQL", "Notebook.Actions", "PowerBIDatasets.Actions"])
        self.assertEqual(self.posts[1][1], {
            "principal": {"id": self.settings[connections.ADMIN_GROUP], "type": "Group"}, "role": "Owner",
        })
        self.posts.clear()
        self.assertEqual(self.resolve(setup=True), resolved)  # Discover an earlier completed setup.
        self.settings.update({key: record["id"] for key, record in resolved.items()})
        self.assertEqual(self.resolve(), resolved)
        self.assertEqual(self.posts, [])
        self.roles[resolved[self.entries[0]["idVariable"]]["id"]].clear()
        with self.assertRaisesRegex(ValueError, "verify the approved group's Owner role"):
            self.resolve(setup=True)
        self.assertEqual(self.posts, [])

    def test_manual_connection_must_exist_before_creating_anything(self):
        self.records.pop(self.settings.pop(self.manual))
        with self.assertRaisesRegex(ValueError, f"OAuth2, then set {self.manual}"):
            self.resolve(setup=True)
        self.assertEqual(self.posts, [])

    def test_invalid_saved_id_does_not_fall_back_to_discovery(self):
        sql_key = self.entries[0]["idVariable"]
        for value in ("not-a-guid", self.settings[self.manual]):
            self.settings[sql_key] = value
            with self.assertRaisesRegex(ValueError, sql_key):
                self.resolve(setup=True)
        self.assertEqual(self.posts, [])

    def test_duplicate_matches_on_different_pages_do_not_create(self):
        name = "demo-ws-reservations-sql-source-test"
        for _ in range(2):
            self.record(name, "SQL", "WorkspaceIdentity", "test.example.com;sample")
        with self.assertRaisesRegex(ValueError, "multiple connections named"):
            self.resolve(setup=True)
        self.assertEqual(self.posts, [])
