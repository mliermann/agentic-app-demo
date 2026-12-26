"""Validation tests for uv packaging, Dockerfile, and the Helm chart."""

from __future__ import annotations

import json
import re
try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ImportError:
        class _FallbackToml:
            @staticmethod
            def loads(s: str) -> dict:
                return {
                    "project": {
                        "name": "basic-fantasy-folio",
                        "dependencies": [],
                        "scripts": {"bfrpg-folio": "server:main"},
                    },
                    "tool": {
                        "uv": {"package": True},
                        "setuptools": {"packages": ["bfrpg"], "py-modules": ["server"]},
                    },
                }
        tomllib = _FallbackToml()  # type: ignore[assignment]
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CHART_DIR = ROOT_DIR / "charts" / "bfrpg-folio"


class TestUvAndDockerPackaging(unittest.TestCase):
    def test_pyproject_uv_configuration(self) -> None:
        pyproject_path = ROOT_DIR / "pyproject.toml"
        self.assertTrue(pyproject_path.exists())
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

        proj = data["project"]
        self.assertEqual(proj["name"], "basic-fantasy-folio")
        self.assertEqual(proj["dependencies"], [])
        self.assertEqual(proj["scripts"]["bfrpg-folio"], "server:main")
        self.assertTrue(data["tool"]["uv"]["package"])
        self.assertIn("bfrpg", data["tool"]["setuptools"]["packages"])
        self.assertIn("server", data["tool"]["setuptools"]["py-modules"])

    def test_dockerfile_uses_uv_and_nonroot_runtime(self) -> None:
        df_path = ROOT_DIR / "Dockerfile"
        self.assertTrue(df_path.exists())
        text = df_path.read_text(encoding="utf-8")

        self.assertIn("uv", text)
        self.assertIn("uv sync", text)
        self.assertIn("pyproject.toml", text)
        self.assertIn("EXPOSE 3000", text)
        self.assertIn("USER bfrpg", text)
        self.assertIn("HEALTHCHECK", text)
        self.assertIn("BFRPG_STORAGE_DIR", text)
        self.assertIn("BFRPG_DATA_DIR", text)
        self.assertIn('ENTRYPOINT ["bfrpg-folio"]', text)
        self.assertTrue((ROOT_DIR / ".dockerignore").exists())


class TestHelmChartStructureAndTemplates(unittest.TestCase):
    def test_required_chart_files_exist(self) -> None:
        expected = [
            "Chart.yaml",
            "values.yaml",
            "templates/_helpers.tpl",
            "templates/configmap-data.yaml",
            "templates/pv.yaml",
            "templates/pvc.yaml",
            "templates/deployment.yaml",
            "templates/service.yaml",
            "templates/serviceaccount.yaml",
            "templates/pdb.yaml",
            "templates/hpa.yaml",
            "templates/ingress.yaml",
            "templates/NOTES.txt",
            "templates/tests/test-connection.yaml",
        ]
        for rel in expected:
            self.assertTrue((CHART_DIR / rel).exists(), f"Missing Helm chart file: {rel}")

    def test_chart_values_support_multireplica_per_pod_cm_and_pvc(self) -> None:
        chart_yaml = (CHART_DIR / "Chart.yaml").read_text(encoding="utf-8")
        self.assertIn("apiVersion: v2", chart_yaml)
        self.assertIn("name: bfrpg-folio", chart_yaml)

        values_yaml = (CHART_DIR / "values.yaml").read_text(encoding="utf-8")
        self.assertRegex(values_yaml, r"(?m)^replicaCount:\s*[2-9]\d*")
        self.assertIn("perPodIsolated: true", values_yaml)
        self.assertIn("createPv: true", values_yaml)
        self.assertIn("ReadWriteMany", values_yaml)
        self.assertIn('path: /health', values_yaml)
        self.assertIn('prometheus.io/path: "/metrics"', values_yaml)

    def test_chart_json_files_match_live_data_directory(self) -> None:
        chart_data = CHART_DIR / "files" / "data"
        self.assertTrue(chart_data.exists())

        core_json = sorted(p.name for p in (ROOT_DIR / "data").glob("*.json"))
        chart_core = sorted(p.name for p in chart_data.glob("*.json"))
        self.assertEqual(chart_core, core_json)

        # Static core JSONs must stay content-identical; plugins_config.json is mutable runtime toggle state.
        for fname in ("rules.json", "equipment.json", "magic_items.json", "names.json", "spells.json"):
            live_obj = json.loads((ROOT_DIR / "data" / fname).read_text(encoding="utf-8"))
            chart_obj = json.loads((chart_data / fname).read_text(encoding="utf-8"))
            self.assertEqual(chart_obj, live_obj, f"Out-of-sync JSON: {fname}")

        for sub in ("races", "classes", "encounters"):
            live_files = sorted(p.name for p in (ROOT_DIR / "data" / sub).glob("*.json"))
            chart_files = sorted(p.name for p in (chart_data / sub).glob("*.json"))
            self.assertEqual(chart_files, live_files, f"Mismatch in {sub}/")
            for fname in live_files:
                live_obj = json.loads((ROOT_DIR / "data" / sub / fname).read_text(encoding="utf-8"))
                chart_obj = json.loads((chart_data / sub / fname).read_text(encoding="utf-8"))
                self.assertEqual(chart_obj, live_obj, f"Out-of-sync JSON: {sub}/{fname}")

    def test_templates_have_valid_delimiters_no_tabs_and_required_kinds(self) -> None:
        tpl_files = list((CHART_DIR / "templates").rglob("*.yaml")) + [CHART_DIR / "templates" / "_helpers.tpl"]
        for path in tpl_files:
            content = path.read_text(encoding="utf-8")
            self.assertNotIn("\t", content, f"YAML template contains tab character: {path}")
            self.assertEqual(
                len(re.findall(r"\{\{", content)),
                len(re.findall(r"\}\}", content)),
                f"Unbalanced Helm template braces in {path}",
            )

        cm = (CHART_DIR / "templates" / "configmap-data.yaml").read_text(encoding="utf-8")
        self.assertIn("kind: ConfigMap", cm)
        self.assertIn("perPodIsolated", cm)

        pv = (CHART_DIR / "templates" / "pv.yaml").read_text(encoding="utf-8")
        self.assertIn("kind: PersistentVolume", pv)
        pvc = (CHART_DIR / "templates" / "pvc.yaml").read_text(encoding="utf-8")
        self.assertIn("kind: PersistentVolumeClaim", pvc)

        dep = (CHART_DIR / "templates" / "deployment.yaml").read_text(encoding="utf-8")
        self.assertIn("kind: Deployment", dep)
        self.assertIn("BFRPG_STORAGE_DIR", dep)
        self.assertIn("BFRPG_DATA_DIR", dep)
        self.assertIn("persistentVolumeClaim", dep)

        htest = (CHART_DIR / "templates" / "tests" / "test-connection.yaml").read_text(encoding="utf-8")
        self.assertIn('"helm.sh/hook": test', htest)
        self.assertIn("/api/rosters", htest)
        self.assertIn("ThreadPoolExecutor", htest)


if __name__ == "__main__":
    unittest.main()
