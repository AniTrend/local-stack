import json
import os
from pathlib import Path

import pulumi
import pulumi_docker as docker

from adoption import load_inventory, register, validate

pulumi.Config("docker").require("host")
path = Path(os.environ["LOCAL_STACK_ADOPTION_CONFIG"]).expanduser().resolve(strict=True)
root = Path(__file__).resolve().parent.parent
if path.is_relative_to(root):
    raise ValueError("Adoption configuration must be outside the checkout")
with path.open() as file:
    config = json.load(file)
validate(config, load_inventory())
register(config, docker.Network, docker.Volume, pulumi.ResourceOptions)
