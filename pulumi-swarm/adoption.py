"""Validate reviewed adoption inputs before constructing Pulumi resources."""

import hashlib

from inventory import load_inventory


def string(value):
    return isinstance(value, str) and bool(value.strip())


def string_map(value):
    return isinstance(value, dict) and all(string(k) and isinstance(v, str) for k, v in value.items())


def labels(value):
    return isinstance(value, list) and all(
        isinstance(item, dict) and set(item) == {"label", "value"}
        and string(item["label"]) and isinstance(item["value"], str) for item in value
    )


def validate(config, inventory):
    if not isinstance(config, dict) or set(config) != {
        "engine_id", "swarm_id", "node_id", "network", "volumes"
    } or not all(string(config[x]) for x in ("engine_id", "swarm_id", "node_id")):
        raise ValueError("Incomplete target configuration")
    network = config["network"]
    if not isinstance(network, dict) or set(network) != {"name", "id", "inputs"}:
        raise ValueError("Invalid network configuration")
    if network["name"] != "traefik-public" or inventory["networks"] != {network["name"]}:
        raise ValueError("Network inventory mismatch")
    if not string(network["id"]) or len(network["id"]) < 20 or not network["id"].isalnum():
        raise ValueError("Full network ID required")
    inputs = network["inputs"]
    required = {"driver", "attachable", "ingress", "internal", "ipv6", "labels", "options"}
    allowed = required | {"ipam_driver", "ipam_options", "ipam_configs"}
    if not isinstance(inputs, dict) or not required <= inputs.keys() or inputs.keys() - allowed:
        raise ValueError("Incomplete network inputs")
    if inputs["driver"] != "overlay" or inputs["attachable"] is not True or inputs["ingress"] is not False:
        raise ValueError("Network must be an ordinary attachable overlay")
    if type(inputs["internal"]) is not bool or type(inputs["ipv6"]) is not bool:
        raise ValueError("Invalid network booleans")
    if not labels(inputs["labels"]) or not string_map(inputs["options"]):
        raise ValueError("Invalid network settings")
    if "ipam_driver" in inputs and not string(inputs["ipam_driver"]):
        raise ValueError("Invalid IPAM driver")
    if "ipam_options" in inputs and not string_map(inputs["ipam_options"]):
        raise ValueError("Invalid IPAM options")
    if "ipam_configs" in inputs:
        ipam = inputs["ipam_configs"]
        if not isinstance(ipam, list):
            raise ValueError("Invalid IPAM configuration")
        for item in ipam:
            if not isinstance(item, dict) or set(item) - {"subnet", "gateway", "ip_range", "aux_address"}:
                raise ValueError("Invalid IPAM entry")
            for key, value in item.items():
                if not (string_map(value) if key == "aux_address" else string(value)):
                    raise ValueError("Invalid IPAM entry")
    volumes = config["volumes"]
    if not isinstance(volumes, dict) or set(volumes) != inventory["volumes"]:
        raise ValueError("Volume inventory mismatch")
    for inputs in volumes.values():
        if (not isinstance(inputs, dict) or set(inputs) != {"driver", "labels", "driver_opts"}
                or not string(inputs["driver"]) or not labels(inputs["labels"])
                or not string_map(inputs["driver_opts"])):
            raise ValueError("Invalid volume settings")


def register(config, network_factory, volume_factory, options_factory):
    opts = lambda: options_factory(protect=True, retain_on_delete=True)
    network_factory("network-traefik-public", name=config["network"]["name"],
                    opts=opts(), **config["network"]["inputs"])
    for physical, inputs in sorted(config["volumes"].items()):
        logical = "volume-" + hashlib.sha256(physical.encode()).hexdigest()[:24]
        volume_factory(logical, name=physical, opts=opts(), **inputs)
