import importlib.util
import json
import pathlib
import tempfile
import unittest
import subprocess
from unittest import mock

PATH = pathlib.Path(__file__).resolve().parents[1] / "deploy/offline/install.py"
spec = importlib.util.spec_from_file_location("offline_install", PATH)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class OfflineInstallerTests(unittest.TestCase):
    def test_captured_command_output_replaces_non_utf8_appliance_locale_bytes(self):
        completed = subprocess.CompletedProcess(args=["docker", "compose", "version"], returncode=0,
                                                stdout=b"\xe3\x28\xa1\n", stderr=b"")
        with mock.patch.object(installer.subprocess, "run", return_value=completed):
            self.assertEqual(installer.run("docker", "compose", "version", capture=True), "\ufffd(\ufffd")

    def test_compose_failure_keeps_non_utf8_stderr_for_clear_diagnostic(self):
        completed = subprocess.CompletedProcess(args=["docker", "compose", "version"], returncode=1,
                                                stdout=b"", stderr=b"\xe3\x28\xa1")
        with mock.patch.object(installer.subprocess, "run", return_value=completed):
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                installer.run("docker", "compose", "version", capture=True)
        self.assertEqual(raised.exception.stderr, "\ufffd(\ufffd")

    def test_missing_compose_plugin_has_actionable_message_and_writes_no_env(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "VERSION.json").write_text('{"architecture":"amd64","image_tag":"cellar:test"}')
            argv = ["install.py", "--lan-ip", "192.168.1.20", "--at-device", "/dev/ttyUSB2", "--audio-device", "/dev/ttyUSB1"]
            def command(*args, capture=False):
                if args == ("docker", "info"):
                    return "Docker healthy"
                if args == ("docker", "compose", "version"):
                    raise subprocess.CalledProcessError(1, args, stderr="docker: unknown command: compose")
                return ""
            with mock.patch.object(installer, "ROOT", root), mock.patch.object(installer, "verify_files"), mock.patch.object(installer.platform, "system", return_value="Linux"), mock.patch.object(installer.platform, "machine", return_value="x86_64"), mock.patch.object(installer, "device_group", return_value=20), mock.patch.object(installer.socket, "socket"), mock.patch.object(installer.sys, "argv", argv), mock.patch("builtins.input", side_effect=["", ""]), mock.patch.object(installer, "run", side_effect=command), self.assertRaisesRegex(ValueError, "Docker Compose 插件不可用.*unknown command"):
                installer.main()
            self.assertFalse((root / ".env").exists())

    def test_initial_install_loads_local_image_without_build_or_pull(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            manifest = {"architecture": "amd64", "image_tag": "cellar/gateway:test",
                        "image_id": "sha256:index", "image_config_digest": "sha256:config", "rootfs_layers": ["layer"]}
            (root / "VERSION.json").write_text(json.dumps(manifest))
            loaded = [{"Id": "sha256:config", "Architecture": "amd64", "RootFS": {"Layers": ["layer"]}}]
            def execute(*args, capture=False):
                if args == ("docker", "compose", "up", "--help"):
                    return "--wait --wait-timeout --pull"
                if args[:3] == ("docker", "image", "inspect"):
                    return json.dumps(loaded)
                return "" if capture else None
            argv = ["install.py", "--lan-ip", "192.168.1.20", "--at-device", "/dev/ttyUSB2", "--audio-device", "/dev/ttyUSB1"]
            with mock.patch.object(installer, "ROOT", root), mock.patch.object(installer, "verify_files"), mock.patch.object(installer.platform, "system", return_value="Linux"), mock.patch.object(installer.platform, "machine", return_value="x86_64"), mock.patch.object(installer, "device_group", return_value=20), mock.patch.object(installer.socket, "socket"), mock.patch.object(installer.sys, "argv", argv), mock.patch.object(installer, "run", side_effect=execute) as run:
                installer.main()
            commands = [call.args for call in run.call_args_list]
            self.assertTrue(any(command[:2] == ("docker", "load") for command in commands))
            start = next(command for command in commands if "up" in command and "--help" not in command)
            self.assertIn("--no-build", start)
            self.assertEqual(start[start.index("--pull") + 1], "never")
            settings = (root / ".env").read_text()
            self.assertIn("SERIAL_GID=20", settings)
            secret = next(line.split("=", 1)[1] for line in settings.splitlines() if line.startswith("AMI_SECRET="))
            self.assertEqual(len(secret), 48)

    def test_old_compose_is_rejected_before_configuration_is_written(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "VERSION.json").write_text('{"architecture":"amd64","image_tag":"cellar:test"}')
            argv = ["install.py", "--lan-ip", "192.168.1.20", "--at-device", "/dev/ttyUSB2", "--audio-device", "/dev/ttyUSB1"]
            with mock.patch.object(installer, "ROOT", root), mock.patch.object(installer, "verify_files"), mock.patch.object(installer.platform, "system", return_value="Linux"), mock.patch.object(installer.platform, "machine", return_value="x86_64"), mock.patch.object(installer, "device_group", return_value=20), mock.patch.object(installer.socket, "socket"), mock.patch.object(installer.sys, "argv", argv), mock.patch.object(installer, "run", return_value=""), self.assertRaisesRegex(ValueError, "Compose 版本"):
                installer.main()
            self.assertFalse((root / ".env").exists())

    def test_wrong_architecture_stops_before_writing_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "VERSION.json").write_text('{"architecture":"arm64"}')
            with mock.patch.object(installer, "ROOT", root), mock.patch.object(installer, "verify_files"), mock.patch.object(installer.platform, "system", return_value="Linux"), mock.patch.object(installer.platform, "machine", return_value="x86_64"), mock.patch.object(installer.sys, "argv", ["install.py"]), self.assertRaisesRegex(ValueError, "架构"):
                installer.main()
            self.assertFalse((root / ".env").exists())

    def test_private_lan_ip(self):
        self.assertEqual(installer.validate_ip("192.168.10.6"), "192.168.10.6")
        for value in ["127.0.0.1", "0.0.0.0", "8.8.8.8", "::1", "169.254.1.1", "192.0.2.1"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                installer.validate_ip(value)

    def test_env_is_private_and_existing_credentials_are_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / ".env"
            installer.write_env(path, {"AMI_SECRET": "original"})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                installer.write_env(path, {"AMI_SECRET": "new"})
            self.assertEqual(path.read_text(), "AMI_SECRET=original\n")

    def test_tampered_package_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            root = pathlib.Path(root)
            (root / "compose.yaml").write_text("changed")
            (root / "SHA256SUMS").write_text("0" * 64 + "  compose.yaml\n")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                installer.verify_files(root)

    def test_checksum_path_cannot_escape_kit(self):
        with tempfile.TemporaryDirectory() as root:
            root = pathlib.Path(root)
            (root / "SHA256SUMS").write_text("0" * 64 + "  ../credentials\n")
            with self.assertRaisesRegex(ValueError, "checksum path"):
                installer.verify_files(root)

    def test_same_port_or_configuration_injection_is_rejected(self):
        for at, audio in [("/dev/ttyUSB1", "/dev/ttyUSB1"), ("/dev/ttyUSB2\nAMI_SECRET=x", "/dev/ttyUSB1")]:
            with self.assertRaises(ValueError):
                installer.device_group(at, audio)

    def test_offline_compose_has_no_build_or_pull(self):
        compose = (PATH.parent / "compose.yaml").read_text()
        self.assertIn("pull_policy: never", compose)
        self.assertNotIn("build:", compose)
        self.assertIn("modem-data:/var/lib/asterisk", compose)

    def test_customer_asterisk_build_disables_host_cpu_optimization(self):
        dockerfile = (PATH.parents[2] / "Dockerfile").read_text()
        selection = next(line for line in dockerfile.splitlines() if "menuselect/menuselect --disable" in line)
        self.assertIn("--disable BUILD_NATIVE", selection)


if __name__ == "__main__":
    unittest.main()
