# SplitSphere

A lightweight, real-time group expense splitter built with Python's standard library, SQLite, and a responsive HTML/CSS/JavaScript frontend.

## Run locally

From this folder, run:

```powershell
.\.venv\Scripts\python.exe app.py
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000). If port 8000 is occupied, set another port first:

```powershell
$env:PORT = "8080"
.\.venv\Scripts\python.exe app.py
```

## What it does

- Create groups and add people.
- Record expenses with a payer; each new expense is split equally across the group's current members.
- See per-person balances and a minimal set of suggested paybacks.
- Refresh group activity automatically every five seconds so updates from another open browser are reflected.
- Keep data between restarts in `instance/splitsphere.sqlite3`.

No third-party packages are required.
