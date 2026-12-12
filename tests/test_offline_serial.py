import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from test_offline_install import installer


def port(number, role="", usb="module-a"):
    path = "/dev/ttyUSB" + str(number)
    return dict(path=path, device=path, role=role, usb_id=usb,
                label="Quectel EC20", vendor="2c7c", product_id="0125", interface="")


class SerialSelectionTests(unittest.TestCase):
    def setUp(self):
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)

    def test_scan_prefers_stable_id_and_deduplicates_aliases(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            dev, sys_root = root / "dev", root / "sys/class/tty"
            usb = root / "usb/1-1"
            usb.mkdir(parents=True)
            for name, text in {"idVendor": "2c7c", "idProduct": "0125", "manufacturer": "Quectel", "product": "EC20"}.items():
                (usb / name).write_text(text)
            for number in (1, 2):
                interface = usb / ("1-1:1." + str(number))
                (interface / ("ttyUSB" + str(number))).mkdir(parents=True)
                (interface / "bInterfaceNumber").write_text("0" + str(number))
                tty = sys_root / ("ttyUSB" + str(number))
                tty.mkdir(parents=True)
                (tty / "device").symlink_to(interface / tty.name)
                dev.mkdir(exist_ok=True)
                (dev / tty.name).touch()
                for alias in ("by-id", "by-path"):
                    parent = dev / "serial" / alias
                    parent.mkdir(parents=True, exist_ok=True)
                    (parent / ("module-if0" + str(number))).symlink_to("../../" + tty.name)
            (dev / "serial/by-id/disconnected").symlink_to("../../ttyUSB9")
            with mock.patch.object(installer.stat, "S_ISCHR", return_value=True):
                ports = installer.scan_serial_ports(dev, sys_root)
            self.assertEqual(len(ports), 2)
            self.assertTrue(all("/by-id/" in p["path"] for p in ports))
            self.assertEqual([p["role"] for p in ports], ["音频", "AT"])
            self.assertEqual(ports[0]["usb_id"], ports[1]["usb_id"])
            self.assertEqual(ports[0]["label"], "Quectel EC20")
            # Ordinary files are never offered as serial devices.
            self.assertEqual(installer.scan_serial_ports(dev, sys_root), [])

    def test_raw_acm_port_is_listed_when_stable_aliases_and_metadata_are_absent(self):
        with tempfile.TemporaryDirectory() as directory:
            dev = pathlib.Path(directory)
            (dev / "ttyACM0").touch()
            with mock.patch.object(installer.stat, "S_ISCHR", return_value=True):
                ports = installer.scan_serial_ports(dev, dev / "missing-sys")
            self.assertEqual(ports[0]["path"], str(dev / "ttyACM0"))
            self.assertEqual(ports[0]["role"], "")

    def test_unknown_product_does_not_inherit_ec20_recommendation(self):
        with tempfile.TemporaryDirectory() as directory:
            usb = pathlib.Path(directory)
            for name, value in {"idVendor": "2c7c", "idProduct": "9999", "bInterfaceNumber": "02"}.items():
                (usb / name).write_text(value)
            (usb / "ttyUSB2").mkdir()
            (usb / "ttyUSB2/device").symlink_to(usb)
            self.assertEqual(installer.usb_info("ttyUSB2", usb)["role"], "")

    def test_usb_metadata_with_invalid_utf8_does_not_abort_scanning(self):
        with tempfile.TemporaryDirectory() as directory:
            usb = pathlib.Path(directory)
            (usb / "idVendor").write_bytes(b"2c7c\n")
            (usb / "idProduct").write_bytes(b"0125\n")
            (usb / "manufacturer").write_bytes(b"\xe3\x28\xa1")
            (usb / "product").write_text("EC20")
            (usb / "bInterfaceNumber").write_text("02")
            (usb / "ttyUSB2").mkdir()
            (usb / "ttyUSB2/device").symlink_to(usb)
            info = installer.usb_info("ttyUSB2", usb)
            self.assertEqual(info["role"], "AT")
            self.assertEqual(info["label"], "\ufffd(\ufffd EC20")

    def test_enter_confirms_recommended_pair(self):
        with mock.patch.object(installer, "scan_serial_ports", return_value=[port(1, "音频"), port(2, "AT")]), mock.patch("builtins.input", side_effect=[""]) as ask:
            self.assertEqual(installer.select_devices(), ("/dev/ttyUSB2", "/dev/ttyUSB1"))
        self.assertEqual(ask.call_count, 1)

    def test_multiple_modules_require_choice_and_audio_is_filtered_to_selected_module(self):
        ports = [port(2, "AT"), port(1, "音频"), port(6, "AT", "module-b"), port(5, "音频", "module-b")]
        with mock.patch.object(installer, "scan_serial_ports", return_value=ports), mock.patch("builtins.input", side_effect=["", "2"]) as ask:
            self.assertEqual(installer.select_devices(), ("/dev/ttyUSB6", "/dev/ttyUSB5"))
            self.assertEqual(ask.call_count, 2)

    def test_unknown_ports_require_explicit_choice_and_invalid_input_retries(self):
        ports = [port(1), port(2)]
        with mock.patch.object(installer, "scan_serial_ports", return_value=ports), mock.patch("builtins.input", side_effect=["m", "", "99", "oops", "2", "1"]):
            self.assertEqual(installer.select_devices(), ("/dev/ttyUSB2", "/dev/ttyUSB1"))

    def test_no_devices_can_be_rescanned_after_plugin(self):
        with mock.patch.object(installer, "scan_serial_ports", side_effect=[[], [port(1, "音频"), port(2, "AT")]]), mock.patch("builtins.input", side_effect=["r", ""]):
            self.assertEqual(installer.select_devices(), ("/dev/ttyUSB2", "/dev/ttyUSB1"))

    def test_manual_selection_cannot_reuse_at_device(self):
        with mock.patch("builtins.input", side_effect=["m", "/dev/ttyUSB2", "m", "/dev/ttyUSB1"]):
            selected, _ = installer.select_serial_port("音频", [], exclude="/dev/ttyUSB2")
        self.assertEqual(selected, "/dev/ttyUSB1")

    def test_partially_explicit_paths_cannot_cross_usb_modules(self):
        ports = [port(2, "AT"), port(5, "音频", "module-b")]
        with mock.patch.object(installer, "scan_serial_ports", return_value=ports), mock.patch("builtins.input", return_value="/dev/ttyUSB5"), self.assertRaisesRegex(ValueError, "不同的 USB 模块"):
            installer.select_devices(at="/dev/ttyUSB2")

    def test_both_explicit_paths_preserve_unattended_installation(self):
        with mock.patch.object(installer, "scan_serial_ports") as scan, mock.patch("builtins.input") as ask:
            self.assertEqual(installer.select_devices("/dev/ttyUSB2", "/dev/ttyUSB1"), ("/dev/ttyUSB2", "/dev/ttyUSB1"))
        scan.assert_not_called()
        ask.assert_not_called()

    def test_wizard_writes_selected_ports_to_configuration_without_starting_docker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "VERSION.json").write_text(json.dumps({"architecture": "amd64", "image_tag": "cellar:test"}))
            argv = ["install.py", "--configure-only", "--lan-ip", "192.168.1.20"]
            with mock.patch.object(installer, "ROOT", root), mock.patch.object(installer, "verify_files"), mock.patch.object(installer.platform, "system", return_value="Linux"), mock.patch.object(installer.platform, "machine", return_value="x86_64"), mock.patch.object(installer, "scan_serial_ports", return_value=[port(1, "音频"), port(2, "AT")]), mock.patch.object(installer, "device_group", return_value=20), mock.patch.object(installer.socket, "socket"), mock.patch.object(installer.sys, "argv", argv), mock.patch("builtins.input", side_effect=[""]), mock.patch.object(installer, "run") as docker:
                installer.main()
            settings = (root / ".env").read_text()
            self.assertIn("EC20_AT_DEVICE=/dev/ttyUSB2\n", settings)
            self.assertIn("EC20_AUDIO_DEVICE=/dev/ttyUSB1\n", settings)
            docker.assert_not_called()

    def test_unrelated_devices_and_android_descriptors_are_hidden_in_normal_flow(self):
        ports = [port(0), port(1, "音频"), port(2, "AT"), port(3),
                 dict(port(8, usb="unrelated"), vendor="04e2", product_id="1412")]
        for p in ports:
            p["label"] = "Android Android"
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(installer, "scan_serial_ports", return_value=ports), mock.patch("builtins.input", return_value=""):
            self.assertEqual(installer.select_devices(), ("/dev/ttyUSB2", "/dev/ttyUSB1"))
        self.assertIn("发现 1 个", output.getvalue())
        for detail in ("Android", "04e2", "ttyUSB", "by-id"):
            self.assertNotIn(detail, output.getvalue())

    def test_incomplete_or_ambiguous_pairs_cannot_be_used_automatically(self):
        for ports in ([port(2, "AT")], [port(1, "音频"), port(2, "AT"), port(6, "AT")],
                      [port(1, "音频", "module-a"), port(2, "AT", "module-b")]):
            self.assertEqual(installer.supported_modules(ports), [])

    def test_advanced_selection_can_override_automatic_pair(self):
        ports = [port(1, "音频"), port(2, "AT")]
        with mock.patch.object(installer, "scan_serial_ports", return_value=ports), mock.patch("builtins.input", side_effect=["m", "2", "1"]):
            self.assertEqual(installer.select_devices(), ("/dev/ttyUSB2", "/dev/ttyUSB1"))

    def test_rescan_replaces_a_disconnected_module_before_confirmation(self):
        ports = [port(1, "音频"), port(2, "AT")]
        replacement = [port(5, "音频", "module-b"), port(6, "AT", "module-b")]
        with mock.patch.object(installer, "scan_serial_ports", side_effect=[ports, replacement]), mock.patch("builtins.input", side_effect=["r", ""]):
            self.assertEqual(installer.select_devices(), ("/dev/ttyUSB6", "/dev/ttyUSB5"))
