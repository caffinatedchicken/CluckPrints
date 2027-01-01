# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from unittest.mock import Mock, patch

from cluckprints.reputation import report_url, open_report


class ReputationTests(unittest.TestCase):
    def test_fixed_https_destination(self):
        self.assertEqual(report_url("Aa"*32),
                         "https://www.virustotal.com/gui/file/"+"aa"*32+"/detection")

    def test_invalid_fingerprint_never_prompts_or_opens(self):
        with patch("cluckprints.reputation.webbrowser.open") as browser:
            confirm=Mock(return_value=True)
            for bad in (None, b"a"*64, "a"*63, "a"*128, "a"*64+"\n", "a"*63+"/", "https://example.invalid", "g"*64):
                with self.assertRaises(ValueError):
                    open_report(bad,confirm)
            confirm.assert_not_called()
            browser.assert_not_called()

    def test_explicit_consent_off_by_default(self):
        with patch("cluckprints.reputation.webbrowser.open") as browser:
            confirm=Mock(return_value=False)
            self.assertIn("Cancelled",open_report("a"*64,confirm))
            self.assertIn("private or confidential",confirm.call_args.args[0])
            browser.assert_not_called()
            confirm.return_value=True
            browser.return_value=True
            self.assertIn("no local verdict",open_report("a"*64,confirm))
            browser.assert_called_once_with(report_url("a"*64),new=2)

    def test_failed_browser_has_no_safety_result(self):
        with patch("cluckprints.reputation.webbrowser.open",return_value=False) as browser:
            self.assertIn("Could not open browser",open_report("a"*64,lambda _:True))
            browser.side_effect=OSError()
            self.assertIn("Could not open browser",open_report("a"*64,lambda _:True))
