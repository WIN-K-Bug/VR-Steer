"""Runs page_checks.js inside the real page, in headless Chrome or Edge."""

import html
import json
import os
import re
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(os.path.dirname(HERE), "web", "index.html")
BROWSERS = [os.path.join(os.environ.get(root, ""), path)
            for root in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
            for path in (r"Google\Chrome\Application\chrome.exe",
                         r"Microsoft\Edge\Application\msedge.exe")]


class Page(unittest.TestCase):
    def test_no_input_can_stay_on_by_itself(self):
        browser = next((b for b in BROWSERS if os.path.exists(b)), None)
        if browser is None:
            self.skipTest("needs Chrome or Edge")
        with open(PAGE, encoding="utf-8") as fh:
            page = fh.read()
        with open(os.path.join(HERE, "page_checks.js"), encoding="utf-8") as fh:
            page = page.replace("</body>", f"<script>{fh.read()}</script></body>")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = os.path.join(folder, "page.html")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(page)
            dom = subprocess.run(
                [browser, "--headless=new", "--disable-gpu", "--no-first-run",
                 "--touch-events=enabled", "--window-size=800,480",
                 f"--user-data-dir={os.path.join(folder, 'profile')}",
                 "--virtual-time-budget=8000", "--dump-dom", "file:///" + path.replace("\\", "/")],
                capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
        found = re.search(r'<pre id="results">(.*?)</pre>', dom, re.S)
        self.assertIsNotNone(found, "the checks did not finish")
        for name, result in json.loads(html.unescape(found.group(1))).items():
            with self.subTest(name):
                self.assertIs(result, True)


if __name__ == "__main__":
    unittest.main()
