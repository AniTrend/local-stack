import importlib.util
from pathlib import Path
import sys
import unittest

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
spec = importlib.util.spec_from_file_location("adoption", PROJECT / "adoption.py")
adoption = importlib.util.module_from_spec(spec)


class AdoptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec.loader.exec_module(adoption)

    def config(self):
        return {
            "engine_id": "engine", "swarm_id": "swarm", "node_id": "node",
            "network": {"name": "traefik-public", "id": "a" * 64,
                        "inputs": {"driver": "overlay", "attachable": True,
                                   "ingress": False, "internal": False, "ipv6": False,
                                   "labels": [], "options": {}, "ipam_driver": "default",
                                   "ipam_options": {}, "ipam_configs": []}},
            "volumes": {name: {"driver": "local", "labels": [], "driver_opts": {}}
                        for name in adoption.load_inventory()["volumes"]},
        }

    def test_mismatch_fails_before_any_registration(self):
        config = self.config()
        config["volumes"].pop(next(iter(config["volumes"])))
        with self.assertRaises(ValueError):
            adoption.validate(config, adoption.load_inventory())

    def test_resources_are_protected_and_retained(self):
        config = self.config()
        adoption.validate(config, adoption.load_inventory())
        resources = []

        def factory(kind):
            def create(logical, **kwargs):
                resources.append((kind, logical, kwargs))
            return create

        def opts(**kwargs):
            return kwargs

        adoption.register(config, factory("network"), factory("volume"), opts)
        self.assertEqual(len(resources), 13)
        for _, _, kwargs in resources:
            self.assertEqual(kwargs["opts"], {"protect": True, "retain_on_delete": True})

    def test_bad_inputs_rejected(self):
        config = self.config()
        config["network"]["inputs"]["ingress"] = True
        with self.assertRaises(ValueError):
            adoption.validate(config, adoption.load_inventory())
