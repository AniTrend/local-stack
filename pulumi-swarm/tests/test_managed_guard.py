"""Managed deployments must not invoke Docker mutation after failed preflight."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ManagedGuardTests(unittest.TestCase):
    def run_guard(self, *args, scenario="failure", mode="1"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "calls"
            docker = root / "docker"
            docker.write_text("""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["DOCKER_LOG"], "a") as log:
    log.write(" ".join(args) + "\\n")
if os.environ["SCENARIO"] == "failure":
    sys.exit(1)
if args[0] == "info":
    print(json.dumps({"Swarm": {"LocalNodeState": "active", "ControlAvailable": True,
                                "Nodes": 2 if os.environ["SCENARIO"] == "topology" else 1}}))
elif args[:2] == ["network", "ls"]:
    print(json.dumps({"Name": "traefik-public", "ID": "netid"}))
elif args[:2] == ["network", "inspect"]:
    print(json.dumps([{"Name": "traefik-public", "Id": "netid",
                       "Driver": "bridge" if os.environ["SCENARIO"] == "network" else "overlay",
                       "Scope": "swarm", "Attachable": True, "Ingress": False}]))
elif args[:2] == ["volume", "inspect"]:
    if os.environ["SCENARIO"] == "volume":
        sys.exit(1)
    print(json.dumps([{"Name": args[-1]}]))
elif args[:2] == ["stack", "deploy"] or args[:2] == ["stack", "services"]:
    pass
else:
    sys.exit(1)
""")
            docker.chmod(0o755)
            env = dict(os.environ, PATH=f"{tmp}:{os.environ['PATH']}",
                       DOCKER_LOG=str(log), RENDER_DIR=str(root / "rendered"),
                       LOCAL_STACK_MANAGED_EXTERNALS=mode, SCENARIO=scenario)
            env.pop("LOCAL_STACK_ADOPTION_CONFIG", None)
            result = subprocess.run(
                ["bash", str(ROOT / "stackctl.sh"), *args],
                env=env, capture_output=True, text=True,
            )
            return result, log.read_text() if log.exists() else ""

    def test_docker_failure_blocks_up_before_mutations(self):
        result, calls = self.run_guard("up", "--no-logs", "--skip-generate")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("network create", calls)
        self.assertNotIn("stack deploy", calls)

    def test_managed_doctor_rejects_fix_network_before_docker(self):
        result, calls = self.run_guard("doctor", "--fix-network")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, "")

    def test_managed_down_rejects_remove_network_before_docker(self):
        result, calls = self.run_guard("down", "--remove-network", "-y")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, "")

    def test_managed_doctor_rejects_fix_volumes_before_docker(self):
        result, calls = self.run_guard("doctor", "--fix-volumes")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, "")

    def test_valid_prerequisites_allow_deploy_without_adoption_config(self):
        result, calls = self.run_guard("up", "--no-logs", "--skip-generate",
                                       "--allow-unrendered", "-s", "platform",
                                       scenario="valid")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("stack deploy", calls)
        self.assertNotIn("network create", calls)

    def test_invalid_prerequisites_never_deploy(self):
        for scenario in ("volume", "network", "topology"):
            with self.subTest(scenario=scenario):
                result, calls = self.run_guard("up", "--no-logs", "--skip-generate",
                                               "--allow-unrendered", "-s", "platform",
                                               scenario=scenario)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("stack deploy", calls)
                self.assertNotIn("network create", calls)

    def test_invalid_managed_mode_rejected_before_docker(self):
        for mode in ("yes", ""):
            with self.subTest(mode=mode):
                result, calls = self.run_guard("up", "--skip-generate", mode=mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, "")

    def test_legacy_mode_keeps_network_creation_path(self):
        result, calls = self.run_guard("up", "--no-logs", "--skip-generate",
                                       "--allow-unrendered", "-s", "platform",
                                       scenario="valid", mode="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("network ls", calls)
        self.assertIn("stack deploy", calls)


if __name__ == "__main__":
    unittest.main()
