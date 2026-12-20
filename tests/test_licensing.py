import pathlib
import unittest


class LicensingDocumentationTest(unittest.TestCase):
    def test_license_and_modified_upstream_sources_are_documented(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        license_text = (root / 'LICENSE').read_text()
        notices = (root / 'THIRD_PARTY_NOTICES.md').read_text()
        dockerfile = (root / 'Dockerfile').read_text()
        self.assertIn('Permission is hereby granted, free of charge', license_text)
        self.assertIn('THE SOFTWARE IS PROVIDED "AS IS"', license_text)
        for patch in ('patch_sms_receipts.py', 'patch_quectel.py'):
            self.assertIn(patch, dockerfile)
            self.assertIn(patch, notices)
        self.assertIn('22.12.0', notices)
        self.assertIn('005f74f11a8bac5102e17a6d092136f20336f4db', notices)


if __name__ == '__main__':
    unittest.main()
