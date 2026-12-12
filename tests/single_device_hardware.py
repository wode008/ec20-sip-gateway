"""Validate Docker metadata without opening or initializing modem ports."""
import os


def check_mapping(container, expected_devices, serial_gid):
    devices = container["HostConfig"].get("Devices") or []
    actual = {item["PathInContainer"]: item for item in devices}
    expected = {item["target"]: item for item in expected_devices}
    required = {"/dev/ec20-at", "/dev/ec20-audio"}
    if set(expected) != required or set(actual) != required:
        raise ValueError("AT and audio device mappings are required")
    for target in required:
        if os.path.realpath(actual[target]["PathOnHost"]) != os.path.realpath(expected[target]["source"]):
            raise ValueError("Unexpected host device for " + target)
        if not {"r", "w"} <= set(actual[target]["CgroupPermissions"]):
            raise ValueError("Device needs read/write permission: " + target)
    if str(serial_gid) not in (container["HostConfig"].get("GroupAdd") or []):
        raise ValueError("Serial device group is missing")
    return {target: expected[target]["source"] for target in sorted(required)}
