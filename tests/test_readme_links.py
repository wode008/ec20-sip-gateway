"""Check that local documentation linked from the project README exists."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReadmeLinksTest(unittest.TestCase):
    def test_local_document_links_exist(self):
        content = (ROOT / "README.md").read_text(encoding="utf-8")
        links = re.findall(r"\]\(([^)]+)\)", content)
        local_links = [link for link in links if not link.startswith(("#", "http://", "https://"))]
        self.assertTrue(local_links)
        for link in local_links:
            with self.subTest(link=link):
                self.assertTrue((ROOT / link.split("#", 1)[0]).is_file(), link)

    def test_install_guide_uses_installer_file_validation(self):
        guide = (ROOT / "docs/OFFLINE_INSTALL.md").read_text(encoding="utf-8")
        self.assertNotIn("sha256sum -c", guide)
        self.assertIn("安装工具会自动校验安装包内的文件", guide)
        self.assertIn("python3 install.py", guide)

    def test_dashboard_screenshots_are_png_files(self):
        content = (ROOT / "README.md").read_text(encoding="utf-8")
        images = re.findall(r"!\[[^\]]+\]\((docs/images/[^)]+\.png)\)", content)
        self.assertEqual(len(images), 7)
        for image in images:
            with self.subTest(image=image):
                self.assertTrue((ROOT / image).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_product_images_are_jpeg_files(self):
        content = (ROOT / "README.md").read_text(encoding="utf-8")
        images = re.findall(r"<img src=\"(docs/images/[^\"]+\.jpg)\"", content)
        self.assertEqual(len(images), 2)
        for image in images:
            with self.subTest(image=image):
                self.assertTrue((ROOT / image).read_bytes().startswith(b"\xff\xd8\xff"))

    def test_product_images_have_compact_clickable_layout(self):
        content = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn('width="280"', content)
        self.assertIn('<a href="docs/images/ec20-module-xianyu.jpg">', content)
        self.assertIn('<a href="docs/images/ec20-gateway-xianyu.jpg">', content)

    def test_release_workflow_builds_and_checks_both_architectures(self):
        workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        for required in (
            "workflow_dispatch:",
            "arch: amd64",
            "arch: arm64",
            "ubuntu-24.04-arm",
            "org.opencontainers.image.revision",
            "tests/compose_smoke.py",
            "tests/offline_package_smoke.py",
            "scripts/package_offline.py",
            'tar -xzf "$package" -C "$unpack"',
            "actions/upload-artifact@v4",
            "softprops/action-gh-release@v2",
        ):
            with self.subTest(required=required):
                self.assertIn(required, workflow)



if __name__ == "__main__":
    unittest.main()
