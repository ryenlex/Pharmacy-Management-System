# Pharmacy Handler — Review 1 & Review 2

Complete source package derived from the consolidated Pharmacy Handler baseline, including previous staff/registration upgrades and a new integrated review workspace. Academic training only; no real medicines, clinical decisions, payments, addresses, shipping or patient information. The system uses fictional items and points.

## Start here (Windows / VS Code)

1. Stop your old Flask server. **Extract this ZIP into a NEW folder** and open the inner `Pharmacy_Management_System` folder (the one containing `app.py`, `requirements.txt`, `review/` and `templates/`). Keep the old installation as a backup. Do not extract to the outer folder of your old project.
2. Open a PowerShell terminal inside the inner folder. Run the following commands:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m flask --app app create-admin
.\venv\Scripts\python.exe -m flask --app app seed-demo
.\venv\Scripts\python.exe -m flask --app app review-demo
.\venv\Scripts\python.exe app.py
```

`create-admin` prompts for your own username and a password of at least 12 characters. `seed-demo` populates the previous fictional inventory and `review-demo` seeds the new master records and six fictional non-admin accounts. The latter prints randomly generated passwords **once**; save them privately for your demonstration. No hard-coded passwords. Never commit credentials or databases. Open http://127.0.0.1:5000 and sign in. Select **Review 1 & 2 workspace** in the sidebar.

## Retain your existing accounts and local database (optional)

The package contains no SQLite database, no `venv`, no `.git` and no secrets. If the old database contains only fictional data and you want to keep it, stop both servers, back up the old database, and copy **a copy** of the old `database/pharmacy.db` into the new project's `database/` before launching the new app. If your old app used `PHARMACY_DB`, check that location first. If WAL is in use, make an SQLite backup rather than copying a live database. The existing users, inventory, orders, settings, staff records and TQM records stay in place. New review tables are created additively. Earlier inventory records are not imported as batches because they lack receipt and batch histories; the earlier inventory screens stay separate. Do not replace your only original database or publish private records. `create-admin` can reset an existing admin password, so skip it if using a known working admin from the copied database. Back up with `python -m flask --app app review-backup backup_demo.db` (choose a new filename). Restore with the server stopped and use a copy.

## Demonstrate the integrated workflow

Role accounts from `review-demo` are `rv_demo_inventory`, `rv_demo_supplier`, `rv_demo_customer`, `rv_demo_pharmacist`, `rv_demo_cashier`, `rv_demo_delivery`. These are fictional roles. Sign out between roles, or use separate browser profiles. Use unique references for every new run.

1. Inventory manager → Supplier & purchase → create a training PO for `RV-A`, fictional supplier `RV-S`, 8 units, reference `PO-DEMO-01`.
2. Admin → Supplier & purchase → approve. Supplier → acknowledge own PO. Inventory manager → receive the exact 8 units with a unique GRN, unique batch code and a future fictional expiry date; choose Pass. Repeat with 3 units and an earlier future expiry. Both receipts write batch and stock-movement records.
3. Customer → Verification & allocation → create request for 5 units of Training item A, choose the fictional verified test token. Pharmacist → record a demo check, then allocate. The earlier eligible batch is used first; stock decreases atomically. No actual prescription or clinical information is requested.
4. Cashier → Billing, delivery & returns → generate demo bill, record the matching points, assign the delivery role. Delivery agent → confirm fictional status. Customer → request return, Cashier → settle return. No actual money or goods move. Verify the balance and recorded refund; delivered returns do not become available stock.
5. Admin → Batch inventory → inspect the ledger. Record an observed count, then make an authorized correction matching that count with a reason, and repeat the count. Use Quality & evidence to view KPIs, blocked-attempt reasons, staff activity and audit CSV.
6. To show Poka-Yoke, try a duplicate receipt, incorrect recorded amount or missing training token. Use the saved audit to explain the blocked action. The system prevents incorrect state changes, rather than merely showing a diagram.
7. Admin → Roles & access → assign operational roles to approved staff. New users can still register through the previous customer/staff/pharmacist form, and staff approvals remain administrator-controlled. Maintenance mode affects only the integrated review workspace.

## Review documents and evidence

Open `docs/review_report.html` directly in a browser, or use the admin workspace report link. Print / Save as PDF is available. It covers the 13 planning requirements, 12 implementation requirements, module flows, use case, ER, architecture and fishbone diagrams, FMEA, Poka-Yoke, SIPOC, VOC/CTQ, KPI definitions and controlled PDCA comparison.

`docs/test_results.txt`: actual output of 15 isolated SQLite tests.
`docs/trial_evidence.json`: observed numerical results.
`docs/trial_audit.csv`, `trial_stock_ledger.csv`, `trial_pdca.csv`: actual isolated trial records.

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -p test_review_core.py -v
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

The core suite ran successfully in the build environment. The full Flask tests (including earlier tests) require Flask and Werkzeug, which were not available there; they have NOT been run in that environment. Run them on your laptop after installing dependencies. Browser-level verification of the actual running Flask app and successful review acceptance remain pending. `scripts/collect_review_evidence.py` reruns the controlled trial in a separate temporary database and overwrites its evidence files; it never alters the live demo database. The unguarded comparison is a deliberate reference model, not measured performance of your earlier website. Use the included documentation honestly.

## Development scope and limitations

- The new workflow is a connected educational simulation: single-item purchase orders and single-item requests, virtual units, simple storage Pass/Hold checks, fictional verification, nonredeemable points and status-only delivery. Real allergy/interaction rules, clinical validation, regulated product sales, physical cold-chain monitoring and payment integration are not implemented. Locked training products cannot be requested or allocated.
- Database transaction, stock and quality evidence are tested; the earlier app and desktop UI are preserved but not fully retested. No actual hosting or public URL has been created. A local Flask URL works on the laptop. The included Dockerfile remains a deployment starting point; do not expose the development server publicly. Use the older README for environment variables and hosting prerequisites, subject to security review and persistent storage. 
- The professor's referenced Excel attachment was not supplied; the schema is based on the actual review DOCX. The documentation is a review packet, not a claim that the professor has accepted both reviews. A measured field usability baseline is still missing. No Git commits were made on your behalf.
- Keep Git history by testing in the new folder, then copying source changes into a new branch of your existing repository (not a database, credential file or virtual environment). Use `git diff` to review before committing actual changes.
