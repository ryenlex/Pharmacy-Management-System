# Verification status

Performed in the build environment:
- Python compilation: app.py, retained desktop modules, database module, integration tests — passed.
- JavaScript syntax check using Node — passed.
- Jinja2 parser check: all 16 templates — passed.
- Standalone Jinja rendering with representative mock data: all 15 content templates — passed (base included through inheritance).
- Literal template route references checked against Flask route definitions — passed.

Not performed: real Flask request/integration tests, desktop launch, browser interaction, live deployment or security penetration testing. Flask is missing in the build environment and installation was unavailable. The provided unittest suite could not import Flask. Run it locally after installing dependencies; do not treat it as a passing test report.

## Manual acceptance checklist (run locally)

1. Create an admin with the CLI; seed fictional data; sign in. Dashboard should show five records and accurate totals. No default credentials should work.
2. Add a record, edit quantity, verify the history, delete and verify the retained history. Try a negative quantity, invalid date and duplicate record; each should be rejected.
3. Search and filter by category/low/expired/soon. Open the expiry calendar and change months.
4. Register a fictional member, simulate an order with 2 demo units, verify order history and stock. Try an invalid quantity. Members cannot view admin URLs.
5. Submit low-rated feedback and verify Pareto counts. As admin, deactivate the member; verify it can no longer sign in.
6. Verify analytics totals against the actual simulations and visitor browser sessions.
7. Enter FMEA ratings 8, 3, 2; expected RPN 48. Add and advance a PDCA project. Edit QFD weights, fishbone labels, quality costs and benchmarking inputs; confirm updates.
8. Export Excel and inspect the file. Test mobile menu, light/dark mode, accent switching and browser persistence.
9. Restart the app; saved database records should persist. Before public hosting, verify HTTPS, secrets, restricted demo access, backups and rate limits.

- SQLite schema initialization and additive user migration on temporary database — passed (DDL smoke check, not Flask runtime).
