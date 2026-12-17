# Pharmacy Handler — academic review edition

**Start with [README_REVIEW.md](README_REVIEW.md)** for the integrated Review 1 & 2 workspace, setup, evidence and limitations. The earlier README follows for retained functionality.

# Pharmacy 2.0 — TQM Quality Lab

Upgraded version of the original B.Tech CSE Pharmacy Management System. Flask is the primary web interface; the original CustomTkinter desktop application (`main.py`, `run.py`, `ui/`) and compatible SQLite schema are retained.

**Academic simulation only.** The public-facing catalogue contains fictional demo items only. No real medicine ordering, prescription processing, payment, delivery, or patient records. Use invented customer names, demo usernames and unique passwords. Do not import or publish real personal, medical, or commercial information.

## Run on Windows (VS Code)

1. Extract the ZIP into a NEW folder first; do not overwrite your working repository or database yet. Open the folder containing `app.py` in VS Code.
2. Open a PowerShell terminal. If Python is not installed, install Python 3.12 or 3.13 first.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m flask --app app create-admin
.\venv\Scripts\python.exe -m flask --app app seed-demo
.\venv\Scripts\python.exe app.py
```

The first CLI command prompts you to choose an administrator username and password (minimum 12 characters). There is no default password. The seed command creates five fictional stock records, including low and expired stock. The database is generated automatically. Browse to **http://127.0.0.1:5000**. Select Sign in; administrators see the overview. Sign out and create a fictional member account to try the demo catalogue and simulated orders. Stop the server with Ctrl+C.

The local development address works only on your computer. A public HTTPS address requires actual hosting (see below). The ZIP is not already hosted.

## Features

- Admin overview, medicine add/edit/delete, category creation, search and filters, low-stock alerts, expiry calendar and stock change history.
- Separate admin/member access, server-side access checks, hashed passwords, CSRF-protected POST actions, member activation/deactivation. No password display.
- Fictional catalogue, simulated order creation and member order history. Stock decrements atomically and orders retain their historical item names. No real checkout.
- Visitor session estimates and seven-day charts, registered member counts, distinct simulated buyers, demo order totals, item popularity, and member moderation.
- TQM: editable fishbone, FMEA/RPN, basic QFD weighted relationship matrix, PDCA tracker, feedback-derived Pareto counts/cumulative shares, cost of quality and task-time benchmarking calculators, input mistake prevention and stock checks. Fishbone and theme settings are stored in the current browser; FMEA, feedback and PDCA are stored in SQLite. QFD/cost/benchmark values are interactive session inputs, not saved survey evidence.
- Excel inventory export and audit log for selected web changes.
- Responsive interface with light/dark themes and three accents; no external frontend libraries required.

## Preserve the original work and Git history

This package is based on the provided `Pharmacy-Management-System-main.zip`. It does not include the old database, Python caches, secrets, or a new Git history. Your original files/remote repository have not been modified.

After local verification, back up your original repository including its SQLite file. Create a new branch (`git switch -c pharmacy-web-upgrade`). Copy the new source files into the original repository, **not** `.git`, `venv`, or a database. Remove obsolete templates `login.html`, `register.html`, `add_medicine.html`, `forbidden.html` if you want the same clean tree. If retaining an existing local database, the schema migration is additive; do not import real customer data. Reset any older administrator account using the `create-admin` command with the same username; review existing accounts before use. If a database is already tracked, remove it from the Git index (`git rm --cached database/pharmacy.db`) while retaining your local copy, and consider the historical exposure before sharing the repository. `.gitignore` does not erase Git history.

Review `git diff`, run tests, then make a meaningful commit (or staged feature commits based on work actually verified). No commits were made on your behalf.

## Run the original desktop app (optional)

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\venv\Scripts\python.exe main.py
```

The desktop app uses the local database path. The upgraded web audit/stock-history features track web writes, not every desktop write. The desktop UI was preserved but not interactively retested. If you set PHARMACY_DB for the website, it may use a different file from the desktop.

## Testing

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

The included integration suite uses a temporary isolated database. It checks admin setup, session authentication, access control, CSRF, inventory validation and duplicates, CRUD, stock history, simulation ownership, quantity constraints, account deactivation, and TQM/analytics pages. Also manually test mobile navigation, calendar, calculators, export, dark mode and refresh persistence in Chrome or Edge. See TESTING.md.

## Public HTTPS deployment (optional, not yet performed)

The Dockerfile runs Waitress, not Flask's debug server. Use a hosting platform that supports a persistent disk, HTTPS and a shell/one-off command. Mount persistent storage at `/data` and set `PHARMACY_DB=/data/pharmacy.db`, `HTTPS_ONLY=1`, and `SECRET_KEY` to a private, strong random value (generate using `python -c "import secrets; print(secrets.token_hex(32))"`). Use a single app instance with SQLite and regularly back up its persistent data. Configure your platform to route HTTPS to container port 8080. Run `flask --app app create-admin` and `flask --app app seed-demo` on that same persistent volume before sharing the site. Do not publish admin credentials. Do not run the development server on the public internet. Host-generated HTTPS URL can then be opened on other devices.

This is a classroom prototype, not a production healthcare service. Public hosting needs additional security review, rate limiting (especially login/registration), privacy controls, operational monitoring, and backup/recovery. Keep the demo access limited to authorized reviewers if possible. No payment, medical or patient data integrations are included.
