# Campus Lost & Found

Open PowerShell in the project2 directory. Install dependencies on first use.

```powershell
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd ci --prefix frontend
```

Launch the website with PostgreSQL running.

```powershell
.\backend\.venv\Scripts\python.exe .\start.py
```

The launcher uses PostgreSQL on 127.0.0.1:5432, reads the saved PostgreSQL password from the Git-ignored backend/.pgpass file when present, creates campus_lost_found if missing, starts FastAPI and Next.js, and opens the board after checking the site and database through the frontend. It chooses nearby ports if 3000 or 8000 are occupied. Keep the terminal open and press Ctrl+C to stop. To use an existing database, set DATABASE_URL before launch. PGHOST, PGPORT and PGUSER can customize the local connection.

Browse lost and found items publicly. Each report has a Reporter contact section. Sign in to see the email address, phone number, or other contact instructions supplied by its reporter. Choose **Report lost item** or **Report found item** to sign in or register, then upload a photo and enter the details. Check **My reports** for suggested matches, reasons and contact information. After arranging a return, each reporter can remove their own report and photo.

Accounts, report metadata, and image features persist in PostgreSQL. Photos stay in backend/data/uploads. Keep both the database and upload directory when backing up. On first launch, existing SQLite reports are imported. Signing in from the browser holding the original session cookie transfers its reports to the account.

A background worker compares item details, YOLO labels, RapidOCR text and CLIP image vectors. The first analysis may need internet access for weights. YOLO_MODEL and CLIP_WEIGHTS can point to local model files. A report displays its analysis status when any vision service is unavailable. Matching continues with the signals available. Run a single backend worker for this local configuration.
