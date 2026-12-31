"""Read external declarations and perform a read-only Docker prerequisite check."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in result:
                raise ValueError("Duplicate YAML key")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def load_inventory(root=ROOT, selected=None, expected_directory=None):
    root = Path(root)
    config = yaml.load((root / ".stackctl").read_text(), Loader=UniqueLoader)
    stack = config["stack"]
    names = stack["names"]
    if not isinstance(names, list) or not names or any(
        not isinstance(n, str) or not NAME.fullmatch(n) for n in names
    ):
        raise ValueError("Invalid stack names")
    if selected is not None:
        if not selected or not set(selected) <= set(names):
            raise ValueError("Invalid selected stacks")
        names = selected
    directory = root / stack["directory"]
    if expected_directory is not None and directory.resolve() != Path(expected_directory).resolve():
        raise ValueError("Configured stack directory does not match deployment directory")
    result = {"networks": set(), "volumes": set()}
    for name in names:
        doc = yaml.load((directory / (name + ".yml")).read_text(), Loader=UniqueLoader)
        if not isinstance(doc, dict):
            raise ValueError("Invalid stack")
        for kind in result:
            declarations = doc.get(kind, {})
            if not isinstance(declarations, dict):
                raise ValueError("Invalid declarations")
            for key, declaration in declarations.items():
                if not isinstance(key, str) or not NAME.fullmatch(key):
                    raise ValueError("Invalid declaration key")
                if declaration is None:
                    continue
                if not isinstance(declaration, dict):
                    raise ValueError("Invalid declaration")
                external = declaration.get("external", False)
                if not isinstance(external, bool):
                    raise ValueError("Invalid external declaration")
                if not external:
                    continue
                if set(declaration) - {"external", "name"}:
                    raise ValueError("Unsupported external declaration")
                physical = declaration.get("name", key)
                if not isinstance(physical, str) or not NAME.fullmatch(physical):
                    raise ValueError("Invalid external name")
                if kind == "networks" and physical != "traefik-public":
                    raise ValueError("Unsupported external network")
                result[kind].add(physical)
    if result["networks"] != {"traefik-public"}:
        raise ValueError("Missing traefik-public declaration")
    return result


def docker_json(*args):
    proc = subprocess.run(["docker", *args], check=True, capture_output=True, text=True)
    return json.loads(proc.stdout)


def preflight(selected=None, expected_directory=None):
    inventory = load_inventory(selected=selected, expected_directory=expected_directory)
    info = docker_json("info", "--format", "{{json .}}")
    swarm = info["Swarm"]
    if (swarm["LocalNodeState"] != "active" or swarm["ControlAvailable"] is not True
            or type(swarm["Nodes"]) is not int or swarm["Nodes"] != 1):
        raise ValueError("Requires active single-node Swarm manager")
    proc = subprocess.run(["docker", "network", "ls", "--no-trunc", "--format", "{{json .}}"],
                          check=True, capture_output=True, text=True)
    networks = [json.loads(line) for line in proc.stdout.splitlines()]
    matches = [n for n in networks if n["Name"] == "traefik-public"]
    if len(matches) != 1 or not matches[0].get("ID"):
        raise ValueError("Network missing or ambiguous")
    network = docker_json("network", "inspect", matches[0]["ID"])
    if not isinstance(network, list) or len(network) != 1:
        raise ValueError("Invalid network inspection")
    n = network[0]
    if (n.get("Name") != "traefik-public" or n.get("Id") != matches[0]["ID"]
            or n.get("Driver") != "overlay" or n.get("Scope") != "swarm"
            or n.get("Attachable") is not True or n.get("Ingress") is not False):
        raise ValueError("Incompatible network")
    for name in sorted(inventory["volumes"]):
        volumes = docker_json("volume", "inspect", name)
        if not isinstance(volumes, list) or len(volumes) != 1 or volumes[0].get("Name") != name:
            raise ValueError("Invalid external volume")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stacks", help="Comma-separated canonical stack names")
    parser.add_argument("--stack-dir", help="Required deployment source directory")
    args = parser.parse_args()
    try:
        preflight(args.stacks.split(",") if args.stacks else None, args.stack_dir)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, yaml.YAMLError):
        print("Managed prerequisite verification failed", file=sys.stderr)
        return 1
    print("Managed prerequisites verified (presence only)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
