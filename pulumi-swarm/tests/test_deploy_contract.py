import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class DeployContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        for directory in ("stacks", "other", "tools", "pulumi-swarm", "app", "second", "third", "bin"):
            (self.root / directory).mkdir()
        shutil.copy(ROOT / "stackctl.sh", self.root)
        shutil.copy(ROOT / "pulumi-swarm/inventory.py", self.root / "pulumi-swarm")
        (self.root / ".stackctl").write_text(
            "stack:\n  directory: stacks\n  names: [infrastructure, observability, platform]\n")
        for name, service, volume in (
            ("infrastructure", "app", "vol-a"),
            ("observability", "second", "vol-b"),
            ("platform", "third", "vol-c"),
        ):
            (self.root / "stacks" / f"{name}.yml").write_text(
                f"services:\n  {service}:\n    env_file: ./{service}/.env\n"
                f"networks:\n  default: {{external: true, name: traefik-public}}\n"
                f"volumes:\n  {volume}: {{external: true}}\n")
        for service in ("app", "second", "third"):
            (self.root / service / ".env.example").write_text("EXAMPLE=1\n")
        (self.root / "tools/generate_stacks.py").write_text("pass\n")
        (self.root / "tools/render_compose.py").write_text(
            "import shutil,sys\n"
            "shutil.copyfile(sys.argv[sys.argv.index('-i')+1],sys.argv[sys.argv.index('-o')+1])\n")
        self.log = self.root / "docker.log"
        docker = self.root / "bin/docker"
        docker.write_text("""#!/usr/bin/env python3
import json,os,sys
a=sys.argv[1:]
with open(os.environ["DOCKER_LOG"],"a") as f: f.write(" ".join(a)+"\\n")
if a[0]=="info":
 print("active" if "--format" in a and "{{.Swarm.LocalNodeState}}" in a else json.dumps({"Swarm":{"LocalNodeState":"active","ControlAvailable":True,"Nodes":1}}))
elif a[:2]==["network","ls"]:
 if "{{json .}}" in a: print(json.dumps({"Name":"traefik-public","ID":"netid"}))
 elif os.environ.get("MISSING_NETWORK") != "1": print("traefik-public")
elif a[:2]==["network","inspect"]: print(json.dumps([{"Name":"traefik-public","Id":"netid","Driver":"overlay","Scope":"swarm","Attachable":True,"Ingress":False}]))
elif a[:2]==["volume","inspect"]:
 if a[-1]==os.environ.get("MISSING_VOLUME"): sys.exit(1)
 print(json.dumps([{"Name":a[-1]}]))
elif a[:2] in (["compose","version"],["network","create"],["stack","deploy"],["stack","services"]): pass
elif a[0]=="compose" and "config" in a: print("validated")
else: sys.exit(1)
""")
        docker.chmod(0o755)
        for name in ("sops", "age"):
            tool = self.root / "bin" / name
            tool.write_text("#!/bin/sh\nexit 0\n")
            tool.chmod(0o755)

    def run_command(self, *args, **extra):
        env = dict(os.environ, PATH=f"{self.root / 'bin'}:{os.environ['PATH']}",
                   LOCAL_STACK_MANAGED_EXTERNALS="1", DOCKER_LOG=str(self.log),
                   RENDER_DIR=str(self.root / "rendered"))
        env.update(extra)
        result = subprocess.run(["bash", str(self.root / "stackctl.sh"), *args],
                                capture_output=True, text=True, env=env)
        return result, self.log.read_text() if self.log.exists() else ""

    def test_managed_dry_run_renders_validates_and_plans(self):
        result, calls = self.run_command("up", "--dry-run", "--no-logs",
                                         "--skip-generate", "--allow-unrendered", "-s", "platform")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "rendered/platform.rendered.yml").exists())
        self.assertIn("compose --project-directory", calls)
        self.assertIn(" config", calls)
        self.assertIn("would run: docker stack deploy", result.stderr)
        self.assertNotIn("stack deploy", calls)
        self.assertNotIn("network create", calls)

    def test_mismatched_config_directory_cannot_deploy(self):
        config = self.root / ".stackctl"
        config.write_text(config.read_text().replace("directory: stacks", "directory: other"))
        shutil.copy(self.root / "stacks/platform.yml", self.root / "other/platform.yml")
        result, calls = self.run_command("up", "--no-logs", "--skip-generate",
                                         "--allow-unrendered", "-s", "platform")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("stack deploy", calls)

    def test_secrets_subset_ignores_unrelated_missing_volume(self):
        result, calls = self.run_command("secrets", "deploy", "second", MISSING_VOLUME="vol-a")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("volume inspect vol-b", calls)
        self.assertNotIn("volume inspect vol-a", calls)
        self.assertIn("stack deploy", calls)

    def test_secrets_subset_missing_selected_volume_blocks(self):
        result, calls = self.run_command("secrets", "deploy", "second", MISSING_VOLUME="vol-b")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("stack deploy", calls)
        self.assertNotIn("network create", calls)

    def test_managed_up_does_not_fall_back_to_legacy_file(self):
        (self.root / "stacks/platform.yml").unlink()
        (self.root / "docker-compose.platform.yml").write_text(
            "networks:\n  default: {external: true, name: traefik-public}\n")
        result, calls = self.run_command("up", "--no-logs", "--skip-generate",
                                         "--allow-unrendered", "-s", "platform")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("stack deploy", calls)

    def test_doco_default_secrets_rejects_missing_volume(self):
        result, calls = self.run_command("secrets", "deploy", MISSING_VOLUME="vol-b")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("stack deploy", calls)

    def test_doco_default_secrets_deploys_all_selected(self):
        result, calls = self.run_command("secrets", "deploy")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls.count("stack deploy"), 3)

    def test_legacy_missing_network_is_created(self):
        result, calls = self.run_command("up", "--skip-generate", "--allow-unrendered",
                                         "--no-logs", "-s", "platform",
                                         MISSING_NETWORK="1", LOCAL_STACK_MANAGED_EXTERNALS="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("network create --driver=overlay --attachable traefik-public", calls)
