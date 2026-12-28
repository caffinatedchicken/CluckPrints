# SPDX-License-Identifier: GPL-3.0-or-later
"""Entry point for source and Windows preview bundle."""
import sys


def main():
    # Deliberately deterministic, synthetic package smoke test; no user files.
    if sys.argv[1:] == ["--self-test"]:
        import tempfile
        from pathlib import Path
        import hashlib
        import zipfile
        from cluckprints.core import fingerprint, compare_hash
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "fixture.zip"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("readme.txt", "CluckPrints")
            expected = hashlib.sha256(p.read_bytes()).hexdigest()
            result = fingerprint(p)
            if compare_hash(result, expected)[0] != "match" or not result.archive or len(result.archive.entries) != 1:
                return 1
        return 0
    if sys.argv[1:] == ["--ui-self-test"]:
        from cluckprints.ui_smoke import run
        return run()
    from cluckprints.gui import main as gui_main
    gui_main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
