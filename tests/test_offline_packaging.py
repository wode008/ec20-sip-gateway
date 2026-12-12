import hashlib
import importlib.util
import io
import json
import pathlib
import tarfile
import tempfile
import unittest
from unittest import mock

PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts/package_offline.py"
spec = importlib.util.spec_from_file_location("offline_packaging", PATH)
packager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packager)


class OfflinePackagingTests(unittest.TestCase):
    def test_customer_archive_excludes_live_data_and_identifies_saved_image(self):
        meta = {"Architecture": "arm64", "Os": "linux", "Id": "sha256:index",
                "Config": {"Labels": {"org.opencontainers.image.revision": "a" * 40}},
                "RootFS": {"Layers": ["sha256:layer"]}}
        config = b'{"architecture":"arm64"}'

        def docker(*args, **kwargs):
            command = args[0]
            if command[:3] == ["docker", "image", "save"]:
                with tarfile.open(command[4], "w") as archive:
                    for name, data in [("manifest.json", b'[{"Config":"config.json"}]'), ("config.json", config)]:
                        member = tarfile.TarInfo(name)
                        member.size = len(data)
                        archive.addfile(member, io.BytesIO(data))

        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            for name in ("deploy/offline/install.py", "deploy/offline/compose.yaml", "docs/OFFLINE_INSTALL.md", ".env", "data/private.sqlite"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("private" if name in (".env", "data/private.sqlite") else "delivery RELEASE_VERSION")
            with mock.patch.object(packager, "SOURCE", root), mock.patch.object(packager.subprocess, "check_output", return_value=json.dumps([meta])), mock.patch.object(packager.subprocess, "run", side_effect=docker):
                result = packager.package("tested:image", root / "output", "emulated-smoke")
            self.assertEqual(hashlib.sha256(result.read_bytes()).hexdigest(), result.with_suffix(".gz.sha256").read_text().split()[0])
            with tarfile.open(result) as archive:
                files = {pathlib.PurePosixPath(m.name).name: m for m in archive.getmembers() if m.isfile()}
                self.assertEqual(set(files), {"install.py", "compose.yaml", "安装说明.md", "VERSION.json", "SHA256SUMS", "gateway-image.tar"})
                manifest = json.load(archive.extractfile(files["VERSION.json"]))
                self.assertEqual(manifest["image_config_digest"], "sha256:" + hashlib.sha256(config).hexdigest())
                self.assertEqual(manifest["rootfs_layers"], meta["RootFS"]["Layers"])
                self.assertEqual(manifest["architecture"], "arm64")
                self.assertEqual(manifest["validation"], "emulated-smoke")
                self.assertEqual(archive.extractfile(files["安装说明.md"]).read().decode(), "delivery aaaaaaa")
                for line in archive.extractfile(files["SHA256SUMS"]).read().decode().splitlines():
                    digest, name = line.split("  ", 1)
                    self.assertEqual(hashlib.sha256(archive.extractfile(files[name]).read()).hexdigest(), digest)

    def test_unsupported_platform_cannot_be_exported(self):
        meta = {"Architecture": "arm", "Os": "linux"}
        with mock.patch.object(packager.subprocess, "check_output", return_value=json.dumps([meta])), mock.patch.object(packager.subprocess, "run") as docker, self.assertRaisesRegex(ValueError, "supported"):
            packager.package("wrong:image", pathlib.Path("unused"), "native-smoke")
        docker.assert_not_called()


if __name__ == "__main__":
    unittest.main()
