# Swarm prerequisite adoption

Live adoption is **BLOCKED** until the checkpoint round trip described below
is verified on a disposable local backend with the installed supported CLI.
This evidence is not yet available. It declares only the shared external
network and external volumes from the canonical generated stacks. Stackctl and
Doco-CD remain responsible for service deployment. Pulumi does not manage
services, secrets, or bind mounts.

## Prepare the reviewed target

Use `umask 077` before creating any sensitive file. Use one Pulumi stack per
target and an explicit `docker:host` stack setting, for example set the
`docker:host` key with `pulumi config set` for the selected stack.
For example, set `pulumi config set docker:host <reviewed-endpoint>` without
placing credentials in the command line or shell history.
Select the same Docker endpoint for manual import and the program. Keep
endpoints, credentials, backend state, import manifests, adoption JSON, and
checkpoint exports outside the repository. Never commit sensitive config.
Stack settings files matching `Pulumi.*.yaml` are ignored as a precaution,
not as a replacement for keeping sensitive artifacts outside the repository. Use
only provider inputs approved for storage in both that file and Pulumi state;
if any inputs contain credentials or cannot be faithfully represented, stop.

Before import inspect the endpoint's Docker engine ID, Swarm ID, and node ID
and compare them to the reviewed file. Verify the existing network's **full
ID**, exact name, Swarm scope, overlay driver, attachability, ingress state,
labels, options, IPv6 and IPAM. Inspect every volume's exact name, driver,
driver options and labels, and trace existing service mounts to their actual
data. Verify manager placement and every consumer's node placement.

This project supports a single data daemon on the sole Swarm manager. Docker
local volumes are node-local: the same name on another daemon can mean
different data. Stop if consumers may run on another node, if node or Swarm
identity is ambiguous, or if any prerequisite is missing. Never create an
empty replacement. Confirm independently recoverable backups of all data and
back up Pulumi state before adoption or later changes.

Set `LOCAL_STACK_ADOPTION_CONFIG` to an operator-owned JSON file **outside this
checkout**. The file must have exactly `engine_id`, `swarm_id`, `node_id`,
`network`, and `volumes`. `network` contains `name`, `id`, and `inputs`;
`volumes` maps every physical name to its observed settings. Inventory must
match the generated stacks exactly. The file must be reviewed anew whenever
that inventory changes.

The network `inputs` use the Pulumi Docker 5.3.0 Python SDK fields: required
`driver`, `attachable`, `ingress`, `internal`, `ipv6`, `labels`, `options`;
optional `ipam_driver`, `ipam_options`, `ipam_configs` only when observed.
Use `driver: "overlay"`, `attachable: true`, `ingress: false`. Labels are lists
of `{"label": "...", "value": "..."}`. IPAM configs are lists of objects
using `subnet`, `gateway`, `ip_range`, and/or `aux_address`. Each volume must
provide `driver`, `labels`, and `driver_opts`; maps and lists may be empty
only when inspection confirms that they are empty. Do not assume `local` or
empty settings. Stop if the provider cannot faithfully represent the live
configuration. Values below are placeholders, not a usable adoption file.

```json
{
  "engine_id": "<inspected engine ID>",
  "swarm_id": "<inspected swarm ID>",
  "node_id": "<inspected node ID>",
  "network": {
    "name": "traefik-public",
    "id": "<full inspected network ID>",
    "inputs": {
      "driver": "overlay", "attachable": true, "ingress": false,
      "internal": false, "ipv6": false, "labels": [], "options": {}
    }
  },
  "volumes": {}
}
```

The example intentionally fails validation until all actual settings and all
volumes have been inspected and recorded. `engine_id`, `swarm_id`, and `node_id`
are operator-reviewed identity records, not automatic endpoint checks. Check
them manually against the exact configured endpoint immediately before import.

## Later manual adoption

This section describes a potential later approach, **not an approved
operational procedure**. First verify the complete workflow on a disposable
local backend, including a checkpoint export/import round trip with the
installed supported CLI. No such verification has been performed here.

After that evidence and separate authorization, install the pinned Python
requirements in a virtual environment, initialize the target Pulumi stack and
set `docker:host` explicitly. After the inspections and backups above, use
native **manual protected imports** with a reviewed manifest and Docker
provider version 5.3.0:
network type `docker:index/network:Network`, logical name
`network-traefik-public`, ID the full Docker network ID; volume type
`docker:index/volume:Volume`, logical name `volume-` followed by the first 24
hex digits of SHA-256 of its exact physical name, ID that exact volume name.
Do not automate import. Pulumi CLI 3.269.0's native importer sets
`retainOnDelete` to false on imported state, even when the program declares
retention. Do not assume imports preserve the retention flag.

A possible state-only step following protected imports is to hold exclusive
stack access, export the checkpoint to an owner-only path without
`--show-secrets`, and reject any pending operations or wrong, missing, or
unexpected Docker URNs, types, IDs, or protection. Edit **only**
`retainOnDelete` to `true` on the 13 reviewed resources in a candidate
checkpoint. Import that candidate with `pulumi stack import` without
`--force`; export again and verify both flags and all other state unchanged.
Then require `pulumi preview --refresh --expect-no-changes`. The code research
indicates local-backend stack import does not call the provider, but the
required round trip and installed-CLI behavior remain **unverified**. Do not
use this potential step until that verification and separate approval. Never
run `pulumi up` to reconcile retention.

Finish with `pulumi preview --refresh --expect-no-changes`. Any create, update,
replacement or delete means adoption is not complete. Do not run `pulumi up`,
apply, destroy, or deploy on the basis of this project until adoption has a
zero-change refreshed preview and verified recoverable backups. Protection
blocks deletion; retention alone only retains an object when removing it from
state. Neither proves the data is healthy or replaces backups.

## Deployment after adoption

For a later authorized rollout, set literal `LOCAL_STACK_MANAGED_EXTERNALS=1`
in the Doco runner Compose service environment. It is not enabled here.
Unset or `0` retains legacy behavior; all other values fail. In managed mode,
the compatibility path checks the selected generated stacks after generation
and before deployment: a single active manager/node, one matching non-ingress
attachable Swarm overlay, and exact-name existence of external volumes. It
does not check Pulumi drift, identity, volume contents, or backups. It rejects
`doctor --fix-network`, `doctor --fix-volumes`, and `down --remove-network`.
Doco has no Pulumi configuration, state, or credentials.

For the standalone CLI, run `python3 pulumi-swarm/inventory.py` against the
same Docker endpoint immediately before deploying, with `--stacks` if
deploying a subset. Do not use network or volume fix/create/remove flags.
The standalone CLI's deploy behavior must be verified against the exact
pinned version before managed use; this project does not enforce that path.
