# scripts

Purpose: Windows bootstrap, diagnostics, model setup, launch, stop, and test commands.

Entry points: `doctor.ps1`, `dev.ps1`, `stop.ps1`, `test.ps1`, `selftest.ps1`.

- `test.ps1` runs backend lint/tests, evaluation lint/tests, and frontend typecheck/build/tests. It checks the exit code of every native command and exits nonzero (with no success message) if any stage fails. `test.ps1 -WithBrowser` adds the live Playwright shell, chat, telemetry, and mobile check.
- `dev.ps1` records each launched process with its PID **and start time** in `.codemesh-processes.json`. A record whose processes are no longer running is treated as stale and discarded instead of blocking launch.
- `stop.ps1` only stops processes whose start time still matches that record (or, for legacy records, that started before the record was written), plus verified CodeMesh port owners. A reused PID belonging to an unrelated program is reported and left untouched.
- `selftest.ps1` checks that safety logic offline using throwaway decoy processes; it never touches a real CodeMesh process record. CI runs it on Windows.
- `_common.ps1` holds helpers shared by those scripts (dot-sourced; not an entry point).
