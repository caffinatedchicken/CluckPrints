# First release checklist

Candidate: 0.1.0-rc.2. Keep the candidate on the preview branch; no merge, tag
or public release without explicit owner approval.

## Evidence already collected (alpha.13)

- Owner tested Discovery, opening the selected GitHub project, Fetch & Verify,
  the saved-file recheck and the desktop UI. The Nuclear release example
  completed with four files matching the saved report. An earlier test confirmed
  an existing version folder was not overwritten.
- Owner also opened a VirusTotal lookup in an earlier preview. No reputation
  result or signature validation was claimed.
- Alpha.13 Windows CI (run 53129965349) passed the 75 core regressions and
  packaged smoke checks. This evidence does not substitute for the RC build.
- The owner has not separately confirmed scheduled Windows tray notifications; automated regression coverage remains.

## RC.1 evidence

- Windows CI #16 (run 53144425919), including 77 core tests and packaged GUI/core smoke: PASS.
- Owner started RC.1 and manually saved a Vault baseline, changed the same file, and saw the expected red difference warning.
- Artifact 18403189875 verified against GitHub's published outer SHA-256 and inner ZIP sidecar. Actual runtime was Python 3.12.10 / OpenSSL 3.0.16; do not ship it as Stable. See runtime review.

## RC owner test (new ZIP)

1. Wait for the candidate's Windows CI to pass. Obtain the ZIP and its matching
   SHA-256 sidecar from that run. Compare the ZIP using the existing CluckPrints
   or PowerShell Get-FileHash. A matching hash is not a malware verdict.
2. Extract into a fresh folder (do not mix with an older runtime). Start
   CluckPrints.exe and check 0.1.0-rc.2 in the main window footer.
3. Discover a project, open its GitHub page, then Fetch & Verify one release
   into a fresh destination. Alternatively recheck a previously fetched folder
   via an explicitly selected report; existing files must not be overwritten.
4. Close windows and confirm the app exits. Report any clipped controls,
   failures, warnings or unexpected networking. Do not bypass security warnings.

## Maintainer release gates (pending for this candidate)

- Core regressions, source and packaged Windows GUI/core checks pass for the
  exact candidate.
- Review BUILD-INFO.txt and RUNTIME-INVENTORY.txt for the exact Windows
  bundle. Map each redistributable to its license, corresponding notices,
  distribution permission and any source/offer obligations. In particular:
  CPython and its incorporated libraries, Tcl/Tk, SQLite, OpenSSL, Visual C++
  runtime, PyInstaller bootloader and any unexpected third-party binary.
  Confirm the actual package contains every required notice; available Python
  and Tcl/Tk notices alone are not proof that the audit is complete.
- Confirm that project source and build instructions correspond to the
  distributed executable. A version/hash records evidence, not an assurance
  of reproducible builds or independent publisher authentication.
- Owner approves releasing the reviewed version. Do not tag/publish this
  candidate as a final release merely because CI is green.

RC.2 uses a pinned newer runtime and removes all separately collected recognized
Microsoft CRT/API-set/VC runtime DLL files before the packaged smoke tests.
The distribution gate remains pending until CI and the exact inventory,
provenance and notices are checked, and the owner approves. A clean Windows
10/11 PC without the VC runtime must obtain it from Microsoft, not this package.
