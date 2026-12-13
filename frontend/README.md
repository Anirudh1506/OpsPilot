# OpsPilot frontend

React 19 + TypeScript + Vite + Tailwind CSS 4, with React Router.

```bash
npm install
npm run dev     # http://localhost:5173, proxies /api and /actuator to the backend (BACKEND_URL, default :8080)
npm test        # Vitest + Testing Library
npm run build   # type-check + production build to dist/
npm run lint    # oxlint
```

- `src/api.ts` is the only module that makes HTTP calls. It turns problem+json errors into readable messages and signs the user out on a 401.
- `src/auth.tsx` holds the auth state. `src/pages/` has one component per route.
- In Docker, nginx serves `dist/` and proxies the same paths (see `nginx.conf`).

See the [root README](../README.md) for the full system.
