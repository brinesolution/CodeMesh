# Security review

Review date: 2026-12-26. It replaces the review of 2026-09-21. Scope: the CodeMesh source, its dependencies, and the local release. CodeMesh is meant to run on one computer for the person using it.

## Results

| Area | Result |
|---|---|
| Who can call the API | The API has no login. It answers only requests addressed to this computer (`Host` header) and accepts changes only from the CodeMesh page or a local program (`Origin` header). Before 2026-12-26 it accepted any host, so a website could have used DNS rebinding to read chats. See `backend/app/core/local_access.py`; the lists are `CODEMESH_ALLOWED_HOSTS` and `CODEMESH_ALLOWED_ORIGINS`. |
| Network exposure | The scripts bind both servers to `127.0.0.1`. |
| CORS | Only the configured page addresses are allowed, without credentials. |
| What answers can do in the page | Raw HTML is dropped, links open with `noreferrer noopener`, and remote images are shown as links, so an answer cannot make the browser contact another server by itself. |
| Context Mesh | Shows one chat at a time from bounded, typed data. Specialist instructions, hidden reasoning, SQL, and file paths are never returned. Notes are changed only through the validated memory endpoints. |
| Dependencies | `npm audit` reports 0 vulnerabilities (2026-12-26). KaTeX is overridden to 0.19 because `rehype-katex` still asks for a version with open advisories. |
| Stopping programs | `stop.ps1` checks a recorded process's start time, so a reused process number never stops an unrelated program. Covered by `scripts/selftest.ps1`. |
| Secrets | The 2026-09-21 scan found no credentials in the source or its history. It was not repeated for the whole history. `.env` files and databases are ignored by Git. |

## Known limits

1. **Any program on this computer can use the API.** This is accepted for a single-user local app. Do not expose the API to a network without adding a login, TLS, and request limits.
2. **Chats are stored unencrypted** in `backend/data/codemesh.db`. Anyone who can read the files of this Windows account can read them.
3. **No security response headers are set.** That is fine for the local development server. A public deployment needs CSP, clickjacking protection, `nosniff`, and a referrer policy at the serving edge.

This review does not cover cloud deployment.
