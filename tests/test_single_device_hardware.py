import unittest

from single_device_hardware import check_mapping


class HardwareMappingTests(unittest.TestCase):
    def setUp(self):
        self.expected = [{"source": "/dev/ttyUSB2", "target": "/dev/ec20-at"},
                         {"source": "/dev/ttyUSB1", "target": "/dev/ec20-audio"}]
        self.container = {"HostConfig": {"GroupAdd": ["20"], "Devices": [
            {"PathOnHost": row["source"], "PathInContainer": row["target"],
             "CgroupPermissions": "rwm"} for row in self.expected]}}

    def test_correct_mapping(self):
        self.assertEqual(check_mapping(self.container, self.expected, 20),
                         {row["target"]: row["source"] for row in self.expected})

    def test_hardware_free_container_is_rejected(self):
        self.container["HostConfig"]["Devices"] = None
        with self.assertRaisesRegex(ValueError, "mappings are required"):
            check_mapping(self.container, self.expected, 20)

    def test_swapped_ports_are_rejected(self):
        self.container["HostConfig"]["Devices"][0]["PathOnHost"] = "/dev/ttyUSB1"
        with self.assertRaisesRegex(ValueError, "Unexpected host device"):
            check_mapping(self.container, self.expected, 20)

    def test_missing_serial_group_is_rejected(self):
        self.container["HostConfig"]["GroupAdd"] = None
        with self.assertRaisesRegex(ValueError, "group is missing"):
            check_mapping(self.container, self.expected, 20)

    def test_read_only_device_is_rejected(self):
        self.container["HostConfig"]["Devices"][0]["CgroupPermissions"] = "r"
        with self.assertRaisesRegex(ValueError, "read/write permission"):
            check_mapping(self.container, self.expected, 20)
