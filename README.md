# Scholarship Application Tracker (SaaS Edition)

A modern, professional **Scholarship Management Dashboard** built with **Python**, **Streamlit**, **SQLite**, **pandas**, and **Plotly**.

## Features

- **Modern SaaS UI** — Clean white canvas with navy blue & purple accents, Inter typography, rounded cards with soft shadows, smooth hover effects, status badges, and responsive breakpoints for desktop, laptop, and mobile.
- **7-Page Sidebar Navigation** — Dashboard, Scholarships, Applications, Add Scholarship, Submit Application, Analytics, and Settings.
- **Executive Dashboard** — Welcome hero banner, 5 KPI cards (Total Scholarships, Total Applications, Pending Applications, Approved Applications, Total Scholarship Aid), interactive Application Status donut chart, Scholarship Statistics bar chart, upcoming deadlines, and recent application activity.
- **Scholarships Directory** — Search by keyword/provider, sort by deadline/amount/name/applicants, switch between **Cards** and **Table** views, and click **View Details** to open a detailed modal dialog with applicant stats.
- **Applications Management** — Search and filter submissions, color-coded status badges (**Pending** – Orange, **Under Review** – Purple, **Approved** – Green, **Rejected** – Red), and an editor to update application status and remarks.
- **Validated Forms with Reset** — Dedicated **Add Scholarship** and **Submit Application** pages with clear labels, placeholders, validation, success/error alerts, and working **Reset Form** buttons.
- **Duplicate Prevention** — Prevents duplicate applications for the same scholarship and USN (case-insensitive check in Python + SQLite `UNIQUE (scholarship_id, usn)` constraint).
- **Interactive Analytics** — Plotly charts for applications by status, scholarship distribution by provider, approved vs. pending comparison, total financial aid pool, plus a performance summary table.
- **Settings & Diagnostics** — Currency preference, default catalog view, read-only CSV export buttons, and SQLite database health/schema inspector.

## Project Structure

```text
scholarship-tracker/
├── .streamlit/
│   └── config.toml     # Light white/navy/purple Streamlit theme config
├── app.py              # Main Streamlit SaaS UI, Plotly charts & SQLite layer
├── requirements.txt    # Python dependencies (streamlit, pandas, plotly)
├── README.md           # Documentation and setup instructions
├── .gitignore          # Excludes venv, cache files, and local *.db files
└── scholarships.db     # SQLite database (auto-created if missing)
```

## Database Schema

### `scholarships`
| Column | Type | Notes |
| --- | --- | --- |
| `scholarship_id` | `INTEGER` | Primary Key (`AUTOINCREMENT`) |
| `name` | `TEXT` | Required |
| `provider` | `TEXT` | Required |
| `eligibility` | `TEXT` | Required |
| `amount` | `REAL` | Required, must be `> 0` |
| `deadline` | `TEXT` | Required (`YYYY-MM-DD`) |

### `applications`
| Column | Type | Notes |
| --- | --- | --- |
| `application_id` | `INTEGER` | Primary Key (`AUTOINCREMENT`) |
| `scholarship_id` | `INTEGER` | Foreign Key → `scholarships(scholarship_id)` |
| `student_name` | `TEXT` | Required |
| `usn` | `TEXT` | Required (normalized to uppercase) |
| `applied_date` | `TEXT` | Required (`YYYY-MM-DD`) |
| `status` | `TEXT` | `Pending`, `Under Review`, `Approved`, or `Rejected` |
| `remarks` | `TEXT` | Optional |

> `PRAGMA foreign_keys = ON` and `UNIQUE (scholarship_id, usn)` are enforced on every connection.

## Setup & Running Locally

### 1. Open the project folder

```powershell
cd C:\Users\USER\.gemini\antigravity\scratch\scholarship-tracker
```

### 2. Activate the virtual environment

**Windows (PowerShell):**
```powershell
python -m venv .venv   # only if .venv does not already exist
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Run the Streamlit application

```powershell
streamlit run app.py
```

The app opens in your browser at `http://localhost:8501`.

## Initialize Git & Upload to GitHub

1. Create a new empty repository on [GitHub](https://github.com/new) (leave README and `.gitignore` unchecked).
2. Run inside the project folder:

```powershell
git init
git add .
git commit -m "Redesign Scholarship Application Tracker with SaaS UI"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo-name>.git
git push -u origin main
```

> `scholarships.db` is ignored by `.gitignore` so local student data is not pushed to GitHub.
