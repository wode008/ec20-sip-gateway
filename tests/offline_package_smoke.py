#!/usr/bin/env python3
"""Validate a release kit without network, real USB devices or production volumes."""
import argparse
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import tarfile
import tempfile
import uuid


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def smoke(kit, output):
    spec = importlib.util.spec_from_file_location("offline", kit / "install.py")
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    installer.verify_files(kit)
    assert not (kit / ".env").exists(), "Customer kit contains configuration"
    manifest = json.loads((kit / "VERSION.json").read_text())
    run("docker", "load", "-i", str(kit / "gateway-image.tar"))
    meta = json.loads(run("docker", "image", "inspect", manifest["image_tag"]))[0]
    assert meta["Id"] in (manifest["image_id"], manifest["image_config_digest"])
    assert meta["Architecture"] == manifest["architecture"]
    assert meta["RootFS"]["Layers"] == manifest["rootfs_layers"]
    project = "cellar-offline-qa-" + uuid.uuid4().hex[:12]
    installer.write_env(kit / ".env", {
        "COMPOSE_PROJECT_NAME": project, "CELLAR_IMAGE": manifest["image_tag"],
        "LAN_IP": "127.0.0.1", "AMI_SECRET": "isolated-test-only",
        "EC20_AT_DEVICE": "/dev/null", "EC20_AUDIO_DEVICE": "/dev/zero", "SERIAL_GID": 0,
    })
    # Avoid inherited deployment values when resolving the actual shipped file.
    env = os.environ.copy()
    for key in ("COMPOSE_PROJECT_NAME", "CELLAR_IMAGE", "LAN_IP", "AMI_SECRET",
                "EC20_AT_DEVICE", "EC20_AUDIO_DEVICE", "SERIAL_GID", "WEB_PORT", "AMI_PORT"):
        os.environ.pop(key, None)
    try:
        config = json.loads(run("docker", "compose", "--project-directory", str(kit),
                                "-f", str(kit / "compose.yaml"), "config", "--format", "json"))
    finally:
        os.environ.clear()
        os.environ.update(env)
    service = config["services"]["gateway"]
    assert "build" not in service and service["pull_policy"] == "never"
    service["network_mode"] = "none"
    service.pop("devices", None)
    service.pop("group_add", None)
    service["restart"] = "no"
    # These are newly created disposable QA volumes, never resolved customer names.
    for name, volume in config["volumes"].items():
        assert not volume.get("external")
        volume["name"] = project + "_" + name
    with tempfile.TemporaryDirectory(prefix="cellar-offline-qa-") as directory:
        compose = pathlib.Path(directory) / "compose.json"
        compose.write_text(json.dumps(config))
        command = ["docker", "compose", "-p", project, "-f", str(compose)]
        try:
            run(*command, "up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "180")
            cid = run(*command, "ps", "-q", "gateway")
            state = json.loads(run("docker", "inspect", cid))[0]
            assert state["State"]["Health"]["Status"] == "healthy"
            bootstrap = json.loads(run("docker", "exec", cid, "curl", "-fsS", "http://127.0.0.1:8080/api/bootstrap"))
            assert bootstrap["configured"] is False
            modules = run("docker", "exec", cid, "asterisk", "-rx", "module show like chan_quectel.so")
            assert "Running" in modules
            machines = {}
            for path in ("/usr/local/bin/gateway", "/usr/sbin/asterisk", "/usr/lib/asterisk/modules/chan_quectel.so"):
                data = subprocess.check_output(["docker", "cp", cid + ":" + path, "-"])
                with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                    header = archive.extractfile(archive.getmembers()[0]).read(20)
                assert header[:4] == b"\x7fELF"
                machine = int.from_bytes(header[18:20], "little")
                assert machine == {"amd64": 62, "arm64": 183}[manifest["architecture"]]
                machines[path] = machine
            report = {"architecture": manifest["architecture"], "image_id": meta["Id"],
                      "source_revision": manifest["source_revision"], "validation": manifest["validation"],
                      "health": "healthy", "fresh_setup": True, "driver": "Running",
                      "network": "none", "usb_devices": [], "elf_machines": machines}
            output.write_text(json.dumps(report, indent=2) + "\n")
            print(json.dumps(report))
        except Exception:
            print(run(*command, "logs", "--tail", "100"))
            raise
        finally:
            run(*command, "down", "-v")
            (kit / ".env").unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=pathlib.Path)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    smoke(args.kit.resolve(), args.output.resolve())
