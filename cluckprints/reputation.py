# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit, browser-only report link. No HTTP client, upload or verdict."""
import re
import webbrowser


CONSENT = (
    "Open VirusTotal in your browser using only the inspected SHA-256?\n\n"
    "VirusTotal receives the hash and may retain or share queried indicators. "
    "Do not look up private or confidential files. No file or path is sent by CluckPrints.\n\n"
    "A missing report or zero detections does not prove a file is safe. "
    "CluckPrints does not retrieve or interpret the report."
)


def report_url(digest):
    """Accept only an actual SHA-256, not an arbitrary URL or reference text."""
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-fA-F]{64}", digest) is None:
        raise ValueError("A completed SHA-256 fingerprint is required.")
    return "https://www.virustotal.com/gui/file/" + digest.lower() + "/detection"


def open_report(digest, confirm):
    url = report_url(digest)
    if not confirm(CONSENT):
        return "Cancelled. No browser requested."
    try:
        opened = webbrowser.open(url, new=2)
    except (OSError, webbrowser.Error):
        opened = False
    return ("Browser requested · review the report yourself; no local verdict."
            if opened else "Could not open browser. Copy SHA-256 for a manual lookup.")
