# Site24x7 Migration Tool: Portable Run Guide

All required project artifacts are now consolidated under this folder.

## Folder layout
- `backend/` FastAPI migration backend
- `frontend/` React/Vite UI
- `migration-inputs/` sample/input scripts for migration tests
- `docs/` migration reference documentation
- `scripts/` helper scripts for setup, start, and packaging

## First-time setup
Run once on a machine:

```bash
cd /home/bakiyan-14526/Pictures/site24x7-migrate
bash scripts/setup.sh
```

## Start services
Use two terminals:

Terminal 1:

```bash
cd /home/bakiyan-14526/Pictures/site24x7-migrate
bash scripts/start-backend.sh
```

Terminal 2:

```bash
cd /home/bakiyan-14526/Pictures/site24x7-migrate
bash scripts/start-frontend.sh
```

Or start both with one command:

```bash
cd /home/bakiyan-14526/Pictures/site24x7-migrate
bash scripts/start-all.sh
```

## Access URLs
- Frontend: `http://<machine-ip>:5173/`
- Backend docs: `http://<machine-ip>:8000/docs`

## Create portable archive for another machine

```bash
cd /home/bakiyan-14526/Pictures/site24x7-migrate
bash scripts/create-portable-bundle.sh
```

This creates a `.tar.gz` bundle excluding `frontend/node_modules`, `backend/.venv`, and `.git`.

## On the target machine
1. Extract the archive.
2. Run `bash scripts/setup.sh`.
3. Start backend and frontend using the scripts above.
