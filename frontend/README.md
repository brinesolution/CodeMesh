# Frontend

Purpose: polished responsive React/Vite chat interface for the local API.

Run: `npm run dev`; production check: `npm run build`; tests: `npm test`.

Layout:

- `src/styles/tokens.css`: every colour, once for the light and once for the dark theme. Components use the names, never a fixed colour.
- `src/lib/experts.ts`: name, icon, and colour key of each expert.
- `src/components/`: header, chat list, messages, composer, and the System panel.
- `src/features/context-mesh/`: the map and its views, loaded only when opened.

Tests need the folder path in its real letter case. On Windows, start them from `E:\...`, not `e:\...`, or use `scripts/test.ps1`.

