import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

from scripts.fabric import publisher


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "One.Lakehouse").mkdir()

    def load(self, text):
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
        with patch.object(publisher, "preflight"), \
             patch.object(publisher, "load_phases", return_value=phases):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                publisher._publish_phases("workspace", "Test", object(), self.root)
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
        with patch.object(publisher, "preflight"), \
             patch.object(publisher, "load_phases", return_value=phases):
            publisher._publish_phases("workspace", "Test", object(), self.root)
        self.assertEqual([call.args for call in publish.call_args_list], [("first",), ("second",)])

    @patch.object(publisher, "FabricWorkspace")
    def test_invalid_scope_fails_before_workspace_construction(self, workspace):
        (self.root / "deployment-config.yml").write_text("phases: []", encoding="utf-8")
        with self.assertRaises(ValueError):
            publisher._publish_phases("workspace", "Test", object(), self.root)
        workspace.assert_not_called()

    def test_preflight_fails_before_any_workspace_write(self):
        names = (
            "AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_SUBSCRIPTION_ID",
            "FABRIC_WORKSPACE_ID", "FABRIC_PIPELINE_NOTEBOOK_CONNECTION_ID",
            "FABRIC_SEMANTIC_MODEL_REFRESH_CONNECTION_ID",
            "FABRIC_RESERVATIONS_SQL_SOURCE_CONNECTION_ID",
            "FABRIC_GEAR_SALES_SQL_SOURCE_CONNECTION_ID",
            "FABRIC_EQUIPMENT_MAINTENANCE_SQL_SOURCE_CONNECTION_ID",
        )
        values = {name: str(uuid4()) for name in names}
        (self.root / "deployment-config.yml").write_text(
            "phases:\n- name: first\n  item_types: [Lakehouse]\n", encoding="utf-8"
        )
        with patch.object(publisher, "FabricWorkspace") as workspace, \
             patch.object(publisher, "publish_all_items") as publish:
            with self.assertRaisesRegex(ValueError, "FABRIC_WORKSPACE_ID"):
                publisher.preflight(self.root, {**values, "FABRIC_WORKSPACE_ID": ""})
            with self.assertRaisesRegex(ValueError, "FABRIC_WORKSPACE_ID"):
                publisher.preflight(self.root, {
                    **values, "FABRIC_WORKSPACE_ID": "00000000-0000-0000-0000-000000000000"
                })
            with self.assertRaisesRegex(RuntimeError, "target Lakehouse"):
                publisher.preflight(self.root, values)
            workspace.assert_not_called()
            publish.assert_not_called()

    def test_publish_cli_cannot_bypass_preflight(self):
        with patch("sys.argv", ["publisher.py", "--publish"]), \
             patch.object(publisher, "preflight", side_effect=RuntimeError("blocked")), \
             patch.object(publisher, "_publish_phases") as publish:
            with self.assertRaisesRegex(RuntimeError, "blocked"):
                publisher.main()
            publish.assert_not_called()

    def test_release_job_requires_test_gate_and_preflight(self):
        root = Path(__file__).resolve().parents[1]
        workflow = publisher.yaml.load(
            (root / ".github/workflows/cd-fabric-reusable.yml").read_text(encoding="utf-8"),
            Loader=publisher.yaml.BaseLoader,
        )
        job = workflow["jobs"]["deploy"]
        self.assertEqual(job["environment"], "test")
        self.assertEqual(job["if"], "${{ false }}")
        self.assertEqual(set(job["needs"]), {"check", "package"})
        steps = job["steps"]
        preflight = next(i for i, step in enumerate(steps) if "--preflight" in step.get("run", ""))
        login = next(i for i, step in enumerate(steps) if step.get("uses", "").startswith("azure/login@"))
        publish = next(i for i, step in enumerate(steps) if "--publish" in step.get("run", ""))
        self.assertLess(preflight, login)
        self.assertLess(login, publish)
        self.assertEqual(job["permissions"]["id-token"], "write")


if __name__ == "__main__":
    unittest.main()
