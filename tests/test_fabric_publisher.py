import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch

from fabric_cicd._parameter._utils import validate_parameter_file

from scripts.fabric import connections, publisher


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "One.Lakehouse").mkdir()

    def load(self, text):
        for folder in self.root.glob("*.Lakehouse"):
            (folder / ".platform").write_text(json.dumps({
                "metadata": {"displayName": folder.stem, "type": "Lakehouse"},
                "config": {"logicalId": str(uuid4())},
            }), encoding="utf-8")
        (self.root / "deployment-config.yml").write_text(text, encoding="utf-8")
        return publisher.load_phases(self.root)

    def test_explicit_scope_and_new_instance(self):
        (self.root / "Two.Lakehouse").mkdir()
        self.assertEqual(self.load("phases:\n- name: first\n  item_types: [Lakehouse]\n"),
                         [{"name": "first", "item_types": ["Lakehouse"]}])

    def test_invalid_configuration(self):
        for text in (
            "phases: []",
            "phases: []\nphases: []",
            "phases:\n- name: first\n  item_types: []",
            "phases:\n- name: first\n  item_types: [Unsupported]",
            "phases:\n- name: first\n  item_types: [Lakehouse, Lakehouse]",
            "phases:\n- name: first\n  item_types: [Lakehouse]\n- name: first\n  item_types: [Notebook]",
            "phases:\n- name: first\n  item_types: [Notebook]",
            "phases:\n- name: first\n  item_types: [Lakehouse]\n  extra: true",
        ):
            with self.subTest(text=text), self.assertRaises((ValueError, publisher.yaml.YAMLError)):
                self.load(text)

    def test_missing_file_and_unknown_item_are_rejected(self):
        with self.assertRaises(FileNotFoundError):
            publisher.load_phases(self.root)
        (self.root / "New.Unknown").mkdir()
        with self.assertRaisesRegex(ValueError, "New.Unknown"):
            self.load("phases:\n- name: first\n  item_types: [Lakehouse]\n")

    @patch.object(publisher, "publish_all_items")
    @patch.object(publisher, "FabricWorkspace")
    def test_phase_barriers_and_failure(self, workspace, publish):
        phases = [
            {"name": "one", "item_types": ["Lakehouse"]},
            {"name": "two", "item_types": ["Notebook"]},
            {"name": "three", "item_types": ["DataPipeline"]},
        ]
        workspace.side_effect = ["first", "second", "third"]
        publish.side_effect = [None, RuntimeError("failed")]
        with self.assertRaisesRegex(RuntimeError, "failed"):
            publisher._publish_phases("workspace", object(), self.root, phases, "test")
        self.assertEqual(workspace.call_count, 2)
        self.assertEqual(publish.call_count, 2)
        self.assertEqual([call.kwargs["item_type_in_scope"] for call in workspace.call_args_list],
                         [["Lakehouse"], ["Notebook"]])
        self.assertEqual([call.args for call in publish.call_args_list], [("first",), ("second",)])

    @patch.object(publisher, "publish_all_items")
    @patch.object(publisher, "FabricWorkspace")
    def test_all_phases_complete_in_order(self, workspace, publish):
        phases = [
            {"name": "one", "item_types": ["Lakehouse"]},
            {"name": "two", "item_types": ["Dataflow"]},
        ]
        workspace.side_effect = ["first", "second"]
        publisher._publish_phases("workspace", object(), self.root, phases, "test")
        self.assertEqual([call.args for call in publish.call_args_list], [("first",), ("second",)])

    def test_publish_cli_rejects_wrong_workspace_before_publishing(self):
        settings = self.root / "settings.json"
        publisher.write_json(settings, {"FABRIC_WORKSPACE_ID": str(uuid4())})
        args = ["publisher.py", "--publish", "--environment", "test",
                "--settings", str(settings), "--bindings", str(self.root / "bindings.json")]
        with patch("sys.argv", args), patch.object(publisher, "_publish_phases") as publish:
            with self.assertRaisesRegex(ValueError, "test value set"):
                publisher.main()
            publish.assert_not_called()

    def test_native_parameters_bind_workspace_and_lakehouse(self):
        root = publisher.ROOT
        self.assertTrue(validate_parameter_file(str(root), environment="test"))
        workspace_id, lakehouse_id = str(uuid4()), str(uuid4())
        workspace = SimpleNamespace(
            repository_directory=root, environment="test", bulk_publish_enabled=False,
            workspace_id=workspace_id,
            workspace_items={"Lakehouse": {"OutfitterLakehouse": {"id": lakehouse_id}}},
            _refresh_deployed_items=lambda: None,
            environment_parameter=publisher.yaml.safe_load((root / "parameter.yml").read_text(encoding="utf-8")),
        )
        for folder, name in (
            ("Reservations.Dataflow", "mashup.pq"),
            ("OutfitterAnalytics.SemanticModel", "definition/expressions.tmdl"),
            ("OutfitterOntology.Ontology", "expressions.tmdl"),
            ("OutfitterConfig.VariableLibrary", "variables.json"),
        ):
            with self.subTest(folder=folder):
                path = root / folder / name
                item_name, item_type = folder.rsplit(".", 1)
                file = SimpleNamespace(file_path=path, contents=path.read_text(encoding="utf-8"))
                item = SimpleNamespace(name=item_name, type=item_type)
                rendered = publisher.FabricWorkspace._replace_parameters(workspace, file, item)
                self.assertIn(workspace_id, rendered)
                self.assertIn(lakehouse_id, rendered)

    def test_render_uses_registry_for_a_new_dataflow_and_nested_activities(self):
        root = self.root / "definitions"
        shutil.copytree(publisher.ROOT, root)
        path = root / "connections.json"
        entries = connections.load_registry(path)
        self.assertEqual(len(entries), 8)
        new_flow = root / "RentalReturns.Dataflow"
        shutil.copytree(root / "Reservations.Dataflow", new_flow)
        platform = publisher.read_json(new_flow / ".platform")
        platform["metadata"]["displayName"] = "RentalReturns"
        platform["config"]["logicalId"] = str(uuid4())
        publisher.write_json(new_flow / ".platform", platform)
        for entry in entries[:2]:
            entries.append(dict(entry, dataflow="RentalReturns",
                                name=entry["name"].replace("reservations", "rental-returns"),
                                idVariable=entry["idVariable"].replace("RESERVATIONS", "RENTAL_RETURNS")))
        pipeline_path = root / "OutfitterRefresh.DataPipeline" / "pipeline-content.json"
        definition = publisher.read_json(pipeline_path)
        sequence = definition["properties"]["activities"]
        refresh, notebook = sequence[0], sequence[3]
        wait = {"name": "Wait", "type": "Wait", "typeProperties": {"waitTimeInSeconds": 1}}
        sequence.append({"name": "NewBranch", "type": "Switch", "typeProperties": {
            "cases": [{"value": "one", "activities": [
                dict(refresh, name="RefreshRentalReturns", typeProperties=dict(
                    refresh["typeProperties"], dataflowId=platform["config"]["logicalId"])),
                dict(notebook, name="ProcessRentalReturns", externalReferences={"connection": str(uuid4())}),
            ]}], "defaultActivities": [wait],
        }})
        entries.append(dict(entries[6], name="rental-notebook", idVariable="FABRIC_RENTAL_NOTEBOOK_ID",
                            pipeline="OutfitterRefresh", activity="ProcessRentalReturns"))
        publisher.write_json(path, {"connections": entries})
        entries = connections.load_registry(path)
        publisher.write_json(pipeline_path, definition)
        self.assertEqual(publisher.load_phases(root), publisher.load_phases())

        settings = {"FABRIC_WORKSPACE_NAME": "demo-ws-test", "FABRIC_SQL_SERVER": "test.example.com",
                    "FABRIC_SQL_DATABASE": "sample"}
        workspace = str(uuid4())
        target = {"workspace_id": workspace, "settings": settings, "environment": "test"}
        with self.assertRaisesRegex(ValueError, "ProcessRentalReturns: register"):
            publisher.prepare_bindings(root, [e for e in entries if e["type"] != "Notebook"], **target)
        source_ids = publisher.prepare_bindings(root, entries, **target)
        resolved = {}
        for entry in entries:
            _, target_path, _ = connections.connection_spec(entry, settings, "test")
            resolved[entry["idVariable"]] = {"id": str(uuid4()), "gatewayId": str(uuid4()), "path": target_path}
        publisher.check_resolved(resolved, entries, settings, "test", workspace, source_ids)
        publisher.prepare_bindings(root, entries, resolved=resolved, **target)
        self.assertIn('Sql.Database("test.example.com", "sample")', (new_flow / "mashup.pq").read_text(encoding="utf-8"))
        bindings = publisher.read_json(new_flow / "queryMetadata.json")["connections"]
        new_entries = {entry["type"]: entry for entry in entries if entry.get("dataflow") == "RentalReturns"}
        for binding in bindings:
            entry = new_entries[binding["kind"]]
            selected = resolved[entry["idVariable"]]
            self.assertEqual(binding["path"], selected["path"])
            self.assertEqual(json.loads(binding["connectionId"]), {
                "DatasourceId": selected["id"], "ClusterId": selected["gatewayId"],
            })
        rendered = {a["name"]: a for a in publisher.activities(publisher.read_json(pipeline_path)["properties"])}
        self.assertEqual(rendered["Wait"], wait)
        self.assertEqual(rendered["ProcessRentalReturns"]["externalReferences"]["connection"],
                         resolved["FABRIC_RENTAL_NOTEBOOK_ID"]["id"])
        self.assertEqual(rendered["RefreshRentalReturns"]["typeProperties"]["workspaceId"], workspace)
        self.assertEqual(rendered["RefreshAnalytics"]["typeProperties"]["groupId"], workspace)
        self.assertEqual(rendered["RefreshRentalReturns"]["typeProperties"]["dataflowId"],
                         platform["config"]["logicalId"])

    def test_existing_oauth_connector_requires_a_matching_path(self):
        flow = self.root / "Example.Dataflow"
        flow.mkdir()
        publisher.write_json(flow / "queryMetadata.json", {"connections": [{
            "kind": "Web", "path": "https://example.com", "connectionId": json.dumps({
                "ClusterId": str(uuid4()), "DatasourceId": str(uuid4()),
            }),
        }]})
        path = self.root / "connections.json"
        publisher.write_json(path, {"connections": [{
            "name": "sample", "type": "Web", "authentication": "OAuth2", "mode": "existing",
            "idVariable": "FABRIC_WEB_CONNECTION_ID", "pathVariable": "FABRIC_WEB_PATH", "dataflow": "Example",
        }]})
        entries = connections.load_registry(path)
        settings = {"FABRIC_WORKSPACE_NAME": "demo-ws-test", "FABRIC_WEB_PATH": "https://example.com"}
        publisher.prepare_bindings(self.root, entries, settings=settings, environment="test")
        settings["FABRIC_WEB_PATH"] = "https://other.example.com"
        with self.assertRaisesRegex(ValueError, "add support for rebinding its query"):
            publisher.prepare_bindings(self.root, entries, settings=settings, environment="test")

    def test_release_job_requires_test_gate_and_preflight(self):
        root = Path(__file__).resolve().parents[1]
        workflow = publisher.yaml.load(
            (root / ".github/workflows/cd-fabric-reusable.yml").read_text(encoding="utf-8"),
            Loader=publisher.yaml.BaseLoader,
        )
        job = workflow["jobs"]["deploy"]
        self.assertEqual(job["environment"], "test")
        self.assertEqual(job["if"], "${{ github.event_name == 'workflow_dispatch' && inputs.deploy == true }}")
        self.assertEqual(workflow["on"]["workflow_call"]["inputs"]["deploy"]["default"], "false")
        caller = publisher.yaml.load(
            (root / ".github/workflows/cd-fabric.yml").read_text(encoding="utf-8"),
            Loader=publisher.yaml.BaseLoader,
        )
        self.assertEqual(caller["on"]["workflow_dispatch"]["inputs"]["deploy"]["default"], "false")
        self.assertEqual(caller["on"]["workflow_dispatch"]["inputs"]["setup_connections"]["default"], "false")
        self.assertEqual(set(job["needs"]), {"check", "package"})
        steps = job["steps"]
        preflight = next(i for i, step in enumerate(steps) if "--preflight" in step.get("run", ""))
        login = next(i for i, step in enumerate(steps) if step.get("uses", "").startswith("azure/login@"))
        publish = next(i for i, step in enumerate(steps) if "--publish" in step.get("run", ""))
        self.assertLess(preflight, login)
        self.assertLess(login, publish)
        self.assertEqual(job["permissions"]["id-token"], "write")
        scoped = [step for step in steps if "GH_TOKEN" in step.get("env", {})]
        self.assertEqual(len(scoped), 2)
        reader, writer = scoped
        self.assertNotIn("python", reader["run"])
        self.assertEqual(writer["if"], "inputs.setup_connections")
        self.assertIn("--method POST", writer["run"])
        self.assertNotIn("PATCH", writer["run"])
        self.assertLess(steps.index(writer), publish)


if __name__ == "__main__":
    unittest.main()
