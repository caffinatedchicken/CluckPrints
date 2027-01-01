# SPDX-License-Identifier: GPL-3.0-or-later
"""Entry point for source and Windows preview bundle."""
import sys


def main():
    # Deliberately deterministic, synthetic package smoke test; no user files.
    if sys.argv[1:] == ["--self-test"]:
        if getattr(sys, "frozen", False):
            from cluckprints.build_runtime import validate_runtime
            validate_runtime()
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
    if sys.argv[1:2] == ["--ui-self-test"] and len(sys.argv) in (2,3):
        # The windowed executable must never open an exception dialog for this
        # explicit synthetic test. CI supplies a diagnostic file path, not user data.
        try:
            from cluckprints.ui_smoke import run
            return run()
        except Exception:
            import traceback
            if len(sys.argv)==3:
                with open(sys.argv[2],"w",encoding="utf-8") as diagnostic:
                    traceback.print_exc(file=diagnostic)
            elif sys.stderr is not None:
                traceback.print_exc()
            return 1
    from cluckprints.gui import main as gui_main
    gui_main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
