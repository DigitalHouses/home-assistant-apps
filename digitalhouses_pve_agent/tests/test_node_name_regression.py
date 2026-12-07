import json

from app.collectors.guests import parse_cluster_resources


def test_cluster_resource_node_filter_is_case_insensitive():
    payload = json.dumps([
        {"type": "qemu", "vmid": 501, "name": "plex-vm", "status": "running", "node": "pve"},
        {"type": "qemu", "vmid": 700, "name": "TrueNAS", "status": "running", "node": "pve"},
        {"type": "lxc", "vmid": 101, "name": "postgresql", "status": "running", "node": "pve"},
    ])

    vms, lxcs = parse_cluster_resources(payload, node_name="PVE")

    assert set(vms) == {"501", "700"}
    assert set(lxcs) == {"101"}
