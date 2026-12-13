"""The offline page: written to disk, no server, no network.

The deployment target is a remote container with no Chromium and no public ingress.
The person logging in may be on a machine that cannot reach the container at all, so
the page has to work when opened from the filesystem.
"""

import unittest
from pathlib import Path

from doubao_client._pair_cmd import _write_offline_page
from doubao_client.pairing import TicketStore


class OfflinePageTest(unittest.TestCase):
    def setUp(self):
        self.store = TicketStore(ttl=600)
        self.ticket = self.store.issue(note="test")
        self.cwd = Path.cwd()
        self.written: list[Path] = []

    def tearDown(self):
        for p in self.written:
            p.unlink(missing_ok=True)

    def write(self) -> tuple[Path, str]:
        path = Path(_write_offline_page(self.ticket))
        self.written.append(path)
        return path, path.read_text(encoding="utf-8")

    def test_file_is_created(self):
        path, _ = self.write()
        self.assertTrue(path.exists())
        self.assertGreater(path.stat().st_size, 2000)

    def test_marked_offline(self):
        _, html = self.write()
        self.assertIn("const OFFLINE = 'true'", html)

    def test_no_placeholders_left(self):
        _, html = self.write()
        for marker in ("__TOKEN__", "__EXPIRES__", "__OFFLINE__"):
            self.assertNotIn(marker, html)

    def test_carries_the_ticket(self):
        _, html = self.write()
        self.assertIn(self.ticket.token, html)

    def test_has_a_blob_output_field(self):
        _, html = self.write()
        self.assertIn('id="blob"', html)
        self.assertIn("--import-blob", html)

    def test_offline_never_posts(self):
        # the generated page must return before the fetch when OFFLINE is set
        _, html = self.write()
        offline_guard = html.index("if (OFFLINE) {")
        post = html.index("await fetch('/login/collect'")
        self.assertLess(offline_guard, post,
                        "the offline check must run before the network call")
        self.assertIn("return;", html[offline_guard:post])

    def test_filename_is_predictable(self):
        path, _ = self.write()
        self.assertIn(self.ticket.token[:8], path.name)
        self.assertTrue(path.name.startswith("doubao-login-"))


if __name__ == "__main__":
    unittest.main()
