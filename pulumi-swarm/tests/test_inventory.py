import importlib.util
from pathlib import Path
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("inventory", PROJECT / "inventory.py")
inventory = importlib.util.module_from_spec(spec)


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec.loader.exec_module(inventory)

    def test_committed_inventory(self):
        names = inventory.load_inventory(PROJECT.parent)
        self.assertEqual(names["networks"], {"traefik-public"})
        self.assertEqual(names["volumes"], {
            "cache", "etcd-data", "mongo-data", "portainer-data", "traefik-ssl-certs",
            "beszel-data", "beszel-socket", "grafana-data", "loki-data",
            "prometheus-data", "tempo-data", "uploads",
        })

    def test_names_and_deduplication(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "stacks").mkdir()
            (root / ".stackctl").write_text("stack:\n  directory: stacks\n  names: [a, b]\n")
            a = "networks:\n  default: {external: true, name: traefik-public}\nvolumes:\n"
            (root / "stacks/a.yml").write_text(a + "  alias: {external: true, name: real}\n")
            (root / "stacks/b.yml").write_text(a + "  real: {external: true}\n")
            self.assertEqual(inventory.load_inventory(root)["volumes"], {"real"})
            (root / "stacks/b.yml").write_text(a + "  real: {external: true, name: '${MISSING}'}\n")
            with self.assertRaises(ValueError):
                inventory.load_inventory(root)

    def test_unsupported_network_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "stacks").mkdir()
            (root / ".stackctl").write_text("stack:\n  directory: stacks\n  names: [a]\n")
            (root / "stacks/a.yml").write_text(
                "networks:\n  evil: {external: true}\nvolumes: {}\n")
            with self.assertRaises(ValueError):
                inventory.load_inventory(root)

    def test_duplicate_declarations_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "stacks").mkdir()
            (root / ".stackctl").write_text("stack:\n  directory: stacks\n  names: [a]\n")
            (root / "stacks/a.yml").write_text(
                "networks:\n  default: {external: true, name: traefik-public}\n"
                "volumes:\n  data: {external: true}\n  data: {external: false}\n")
            with self.assertRaises(ValueError):
                inventory.load_inventory(root)
