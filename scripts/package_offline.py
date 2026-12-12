#!/usr/bin/env python3
"""Export an already built/tested single-platform image into a customer kit."""
import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import tarfile
import tempfile

SOURCE = pathlib.Path(__file__).resolve().parents[1]


def package(image, output, validation):
    meta = json.loads(subprocess.check_output(["docker", "image", "inspect", image], text=True))[0]
    arch = meta["Architecture"]
    if meta["Os"] != "linux" or arch not in ("amd64", "arm64"):
        raise ValueError("Only linux/amd64 and linux/arm64 are supported")
    revision = meta["Config"].get("Labels", {}).get("org.opencontainers.image.revision")
    if not revision or len(revision) != 40:
        raise ValueError("Image must declare its exact source revision")
    name = "cellar-single-" + revision[:7] + "-linux-" + arch
    output.mkdir(parents=True, exist_ok=True)
    target = output / (name + ".tar.gz")
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=output) as directory:
        root = pathlib.Path(directory) / name
        root.mkdir()
        tag = "cellar/gateway:single-" + revision[:7] + "-" + arch
        subprocess.run(["docker", "tag", image, tag], check=True)
        subprocess.run(["docker", "image", "save", "-o", str(root / "gateway-image.tar"), tag], check=True)
        with tarfile.open(root / "gateway-image.tar") as archive:
            saved = json.load(archive.extractfile("manifest.json"))[0]
            config_digest = "sha256:" + hashlib.sha256(archive.extractfile(saved["Config"]).read()).hexdigest()
        for filename in ("install.py", "compose.yaml"):
            shutil.copyfile(SOURCE / "deploy/offline" / filename, root / filename)
        instructions = (SOURCE / "docs/OFFLINE_INSTALL.md").read_text()
        (root / "安装说明.md").write_text(instructions.replace("RELEASE_VERSION", revision[:7]))
        manifest = {"product": "Cellar single-device gateway", "source_revision": revision,
                    "architecture": arch, "os": "linux", "image_tag": tag,
                    "image_id": meta["Id"], "image_config_digest": config_digest,
                    "rootfs_layers": meta["RootFS"]["Layers"], "validation": validation,
                    "prerequisites": ["Linux Docker Engine", "Docker Compose v2", "Python >=3.8", "EC20 USB serial host driver"]}
        (root / "VERSION.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        checksums = []
        for path in sorted(root.iterdir()):
            digest = hashlib.sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
            checksums.append(digest.hexdigest() + "  " + path.name)
        (root / "SHA256SUMS").write_text("\n".join(checksums) + "\n")
        # Customer kits are constructed from a whitelist, never from live data.
        with tarfile.open(target, "w:gz") as archive:
            archive.add(root, arcname=name)
    digest = hashlib.sha256()
    with target.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    target.with_suffix(target.suffix + ".sha256").write_text(digest.hexdigest() + "  " + target.name + "\n")
    print(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--validation", choices=["native-smoke", "emulated-smoke"], required=True)
    args = parser.parse_args()
    package(args.image, args.output.resolve(), args.validation)
