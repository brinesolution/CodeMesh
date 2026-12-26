# scripts

Purpose: Windows bootstrap, diagnostics, model setup, launch, stop, and test commands.

Entry points: `bootstrap.ps1`, `doctor.ps1`, `pull-models.ps1`, `dev.ps1`, `stop.ps1`, `test.ps1`, `selftest.ps1`.

- `bootstrap.ps1` installs both parts of the project. It reports "Bootstrap complete" only when every install succeeded.
- `dev.ps1` starts the backend and the page, then waits until both answer. It names the program that holds a port, writes the server output to `.codemesh-logs/`, and shows the end of that output if a server does not start. It records each process with its PID **and start time** in `.codemesh-processes.json`; a record whose processes are gone is discarded instead of blocking the next launch.
- `stop.ps1` only stops processes whose start time still matches that record (or, for legacy records, that started before the record was written), plus verified CodeMesh port owners. A reused PID belonging to an unrelated program is reported and left untouched.
- `test.ps1` runs backend lint, types and tests, evaluation lint and tests, and frontend typecheck, build and tests. It checks the exit code of every native command and exits nonzero (with no success message) if any stage fails. `test.ps1 -WithBrowser` adds `browser-smoke.ps1`, a live check of the page, one answer, the System panel, and the phone layout. It needs a running CodeMesh with Ollama.
- `selftest.ps1` checks the launch and stop safety logic offline using throwaway decoy processes; it never touches a real CodeMesh process record. CI runs it on Windows.
- `_common.ps1` holds helpers shared by those scripts (dot-sourced; not an entry point).
