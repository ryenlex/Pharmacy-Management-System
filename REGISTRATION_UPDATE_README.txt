PHARMACY HANDLER — EMPLOYEE REGISTRATION UPDATE

This is a patch for Pharmacy Management System 2.0 + the Staff & About update.
Stop Flask, back up the inner project folder, then extract the files directly
into the folder that contains app.py AND requirements.txt. Replace matching
files, not the whole folder. No database or venv is included.

On startup, an additive employee_accounts table is created. Existing user IDs,
password hashes, inventory, staff profiles and simulations are preserved.
Existing users' underlying admin/member database roles remain unchanged;
employee access is resolved from the separate approved employee account link.

1. Start python app.py. Sign out, then open Create account.
2. Choose Customer, Staff member or Pharmacist. Employee accounts need a
   fictional ID and branch, and passwords of at least 12 characters.
3. Sign in as the existing administrator. Open Registration requests (also
   available from Settings and Staff & pharmacists). Approve or decline.
   Approval creates a profile unless an existing matching active profile is
   explicitly linked. Matching requires the same name, ID, branch and type;
   a profile can be linked to one account only. Staff default to the Pharmacy
   technician profile role; change non-pharmacist roles in the profile editor.
4. Sign out and log in as the approved employee. Their personal dashboard
   displays assigned simulated orders, activity and profile information.
   Deactivating the linked profile blocks employee access, including sessions.

Inventory edits, account approvals, staff management and order attribution
remain administrator-only. No new real-world medicine operations are added.
Employee accounts are for an academic simulation, not verified credentials.

Run tests from the inner project folder: python -m unittest discover -s tests -v
Python/JS syntax, Jinja compilation and SQLite migration checks were performed.
Full Flask integration tests require the installed dependencies on your laptop.
