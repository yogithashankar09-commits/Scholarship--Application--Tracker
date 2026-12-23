"""
Scholarship Application Tracker — Premium SaaS Dashboard
Built with Python, Streamlit, SQLite, pandas, and Plotly.
"""

from contextlib import closing
from datetime import date
import html
from pathlib import Path
import sqlite3

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# -----------------------------------------------------------------------------
# Configuration & Design Tokens
# -----------------------------------------------------------------------------

# Always keep scholarships.db in the same folder as app.py
DB_PATH = Path(__file__).resolve().parent / "scholarships.db"

STATUS_OPTIONS = ["Pending", "Under Review", "Approved", "Rejected"]

STATUS_COLORS = {
    "Pending": "#F97316",       # Orange
    "Under Review": "#7C3AED",  # Purple
    "Approved": "#10B981",      # Green
    "Rejected": "#EF4444",      # Red
}

STATUS_BADGE_STYLES = {
    "Pending": ("#FFF7ED", "#C2410C", "#FDBA74"),
    "Under Review": ("#F5F3FF", "#6D28D9", "#C4B5FD"),
    "Approved": ("#ECFDF5", "#047857", "#6EE7B7"),
    "Rejected": ("#FEF2F2", "#B91C1C", "#FCA5A5"),
}

CURRENCY_OPTIONS = {
    "INR (₹)": "₹",
    "USD ($)": "$",
    "EUR (€)": "€",
    "GBP (£)": "£",
}

NAV_ITEMS = [
    ("Dashboard", ":material/dashboard:"),
    ("Scholarships", ":material/school:"),
    ("Applications", ":material/description:"),
    ("Add Scholarship", ":material/add_circle:"),
    ("Submit Application", ":material/edit_document:"),
    ("Analytics", ":material/bar_chart:"),
    ("Settings", ":material/settings:"),
]

CHART_PALETTE = ["#1E3A8A", "#6D28D9", "#3B82F6", "#8B5CF6", "#0F172A", "#A78BFA", "#4338CA", "#2563EB"]


# -----------------------------------------------------------------------------
# Database Layer (Preserves Existing Schema & Records)
# -----------------------------------------------------------------------------

def get_connection() -> sqlite3.Connection:
    """Create and return a SQLite connection with foreign keys enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Create tables automatically if they do not exist (never deletes data)."""
    with closing(get_connection()) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scholarships (
                    scholarship_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    eligibility TEXT NOT NULL,
                    amount REAL NOT NULL CHECK (amount > 0),
                    deadline TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS applications (
                    application_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scholarship_id INTEGER NOT NULL,
                    student_name TEXT NOT NULL,
                    usn TEXT NOT NULL,
                    applied_date TEXT NOT NULL,
                    status TEXT NOT NULL,
                    remarks TEXT,
                    FOREIGN KEY (scholarship_id) REFERENCES scholarships (scholarship_id)
                        ON DELETE CASCADE,
                    UNIQUE (scholarship_id, usn)
                );
                """
            )


def add_scholarship(
    name: str,
    provider: str,
    eligibility: str,
    amount: float,
    deadline: date,
) -> tuple[bool, str]:
    """Insert a new scholarship record into SQLite using parameterized SQL."""
    name = name.strip()
    provider = provider.strip()
    eligibility = eligibility.strip()

    if not name or not provider or not eligibility:
        return False, "Please fill in the scholarship name, provider, and eligibility criteria."
    if amount <= 0:
        return False, "Scholarship amount must be greater than 0."

    try:
        with closing(get_connection()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO scholarships (name, provider, eligibility, amount, deadline)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (name, provider, eligibility, float(amount), deadline.isoformat()),
                )
        return True, f"Scholarship '{name}' was added successfully!"
    except sqlite3.Error as exc:
        return False, f"Database error while adding scholarship: {exc}"


def get_scholarships(
    search_query: str = "",
    provider_filter: str = "All Providers",
    sort_by: str = "deadline_asc",
) -> pd.DataFrame:
    """Fetch scholarships with optional keyword/provider filters and applicant counts."""
    query = """
        SELECT
            s.scholarship_id,
            s.name,
            s.provider,
            s.eligibility,
            s.amount,
            s.deadline,
            COUNT(a.application_id) AS applicant_count
        FROM scholarships AS s
        LEFT JOIN applications AS a
            ON s.scholarship_id = a.scholarship_id
        WHERE 1 = 1
    """
    params: list[str] = []

    if provider_filter and provider_filter != "All Providers":
        query += " AND s.provider = ?"
        params.append(provider_filter)

    if search_query.strip():
        like_term = f"%{search_query.strip()}%"
        query += " AND (s.name LIKE ? OR s.provider LIKE ? OR s.eligibility LIKE ?)"
        params.extend([like_term, like_term, like_term])

    query += " GROUP BY s.scholarship_id"

    order_clauses = {
        "deadline_asc": " ORDER BY s.deadline ASC, s.scholarship_id DESC;",
        "amount_desc": " ORDER BY s.amount DESC, s.name ASC;",
        "name_asc": " ORDER BY s.name ASC, s.scholarship_id DESC;",
        "applicants_desc": " ORDER BY applicant_count DESC, s.deadline ASC;",
    }
    query += order_clauses.get(sort_by, order_clauses["deadline_asc"])

    with closing(get_connection()) as conn:
        return pd.read_sql_query(query, conn, params=params)


def get_providers() -> list[str]:
    """Return a sorted list of unique scholarship providers."""
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT DISTINCT provider FROM scholarships ORDER BY provider ASC;"
        ).fetchall()
    return [row["provider"] for row in rows]


def application_exists(scholarship_id: int, usn: str) -> bool:
    """Check if a student (by USN) has already applied for a specific scholarship."""
    normalized_usn = usn.strip().upper()
    with closing(get_connection()) as conn:
        row = conn.execute(
            """
            SELECT 1
            FROM applications
            WHERE scholarship_id = ? AND UPPER(usn) = ?
            LIMIT 1;
            """,
            (scholarship_id, normalized_usn),
        ).fetchone()
    return row is not None


def add_application(
    scholarship_id: int,
    student_name: str,
    usn: str,
    applied_date: date,
    status: str,
    remarks: str,
) -> tuple[bool, str]:
    """Submit a student application while preventing duplicate scholarship + USN pairs."""
    student_name = student_name.strip()
    usn = usn.strip().upper()
    remarks = remarks.strip()

    if not student_name or not usn:
        return False, "Please enter both the student name and USN."
    if status not in STATUS_OPTIONS:
        return False, "Please select a valid application status."

    if application_exists(scholarship_id, usn):
        return (
            False,
            f"Duplicate application blocked: USN '{usn}' has already applied for this scholarship.",
        )

    try:
        with closing(get_connection()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO applications (
                        scholarship_id, student_name, usn, applied_date, status, remarks
                    )
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        int(scholarship_id),
                        student_name,
                        usn,
                        applied_date.isoformat(),
                        status,
                        remarks,
                    ),
                )
        return True, f"Application submitted successfully for {student_name} ({usn})!"
    except sqlite3.IntegrityError:
        return (
            False,
            f"Duplicate application blocked: USN '{usn}' has already applied for this scholarship.",
        )
    except sqlite3.Error as exc:
        return False, f"Database error while submitting application: {exc}"


def update_application_status(
    application_id: int,
    status: str,
    remarks: str,
) -> tuple[bool, str]:
    """Update the status and remarks of an existing application."""
    if status not in STATUS_OPTIONS:
        return False, "Please select a valid application status."

    cleaned_remarks = remarks.strip()
    try:
        with closing(get_connection()) as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE applications
                    SET status = ?, remarks = ?
                    WHERE application_id = ?;
                    """,
                    (status, cleaned_remarks, int(application_id)),
                )
                if cursor.rowcount == 0:
                    return False, "Application record was not found."
        return True, f"Application #{application_id} updated to '{status}'."
    except sqlite3.Error as exc:
        return False, f"Database error while updating application: {exc}"


def get_applications(
    status_filter: str = "All Statuses",
    search_query: str = "",
) -> pd.DataFrame:
    """Fetch student applications joined with scholarship details."""
    query = """
        SELECT
            a.application_id,
            a.scholarship_id,
            s.name AS scholarship_name,
            s.provider,
            s.amount AS scholarship_amount,
            a.student_name,
            a.usn,
            a.applied_date,
            a.status,
            COALESCE(a.remarks, '') AS remarks
        FROM applications AS a
        INNER JOIN scholarships AS s
            ON a.scholarship_id = s.scholarship_id
        WHERE 1 = 1
    """
    params: list[str] = []

    if status_filter and status_filter != "All Statuses":
        query += " AND a.status = ?"
        params.append(status_filter)

    if search_query.strip():
        like_term = f"%{search_query.strip()}%"
        query += " AND (a.student_name LIKE ? OR a.usn LIKE ? OR s.name LIKE ? OR s.provider LIKE ?)"
        params.extend([like_term, like_term, like_term, like_term])

    query += " ORDER BY a.applied_date DESC, a.application_id DESC;"

    with closing(get_connection()) as conn:
        return pd.read_sql_query(query, conn, params=params)


def get_scholarship_application_breakdown(scholarship_id: int) -> dict[str, int]:
    """Return status counts for a single scholarship."""
    counts = {status: 0 for status in STATUS_OPTIONS}
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT status, COUNT(*) AS cnt
            FROM applications
            WHERE scholarship_id = ?
            GROUP BY status;
            """,
            (int(scholarship_id),),
        ).fetchall()
    for row in rows:
        if row["status"] in counts:
            counts[row["status"]] = int(row["cnt"])
    return counts


def get_db_diagnostics() -> dict[str, object]:
    """Inspect SQLite database health and table metadata (read-only)."""
    with closing(get_connection()) as conn:
        fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        sqlite_version = conn.execute("SELECT sqlite_version();").fetchone()[0]
        sch_count = conn.execute("SELECT COUNT(*) FROM scholarships;").fetchone()[0]
        app_count = conn.execute("SELECT COUNT(*) FROM applications;").fetchone()[0]
        schemas = conn.execute(
            """
            SELECT name, sql
            FROM sqlite_master
            WHERE type = 'table' AND name IN ('scholarships', 'applications')
            ORDER BY name ASC;
            """
        ).fetchall()

    size_kb = DB_PATH.stat().st_size / 1024 if DB_PATH.exists() else 0.0
    return {
        "path": str(DB_PATH),
        "size_kb": size_kb,
        "sqlite_version": sqlite_version,
        "foreign_keys": bool(fk_enabled),
        "scholarships_count": int(sch_count),
        "applications_count": int(app_count),
        "schemas": [(r["name"], r["sql"]) for r in schemas],
    }


# -----------------------------------------------------------------------------
# Session State & Formatting Helpers
# -----------------------------------------------------------------------------

def init_session_state() -> None:
    """Initialize UI state keys safely."""
    defaults = {
        "current_page": "Dashboard",
        "currency_label": "INR (₹)",
        "default_scholarship_view": "Cards",
        "sch_form_ver": 0,
        "app_form_ver": 0,
        "preselected_scholarship_id": None,
        "last_sch_feedback": None,
        "last_app_feedback": None,
        "last_update_feedback": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def get_currency() -> str:
    """Return the active currency symbol."""
    return CURRENCY_OPTIONS.get(st.session_state.get("currency_label", "INR (₹)"), "₹")


def fmt_money(value: float, decimals: int = 0) -> str:
    """Format a number as currency."""
    symbol = get_currency()
    return f"{symbol}{float(value):,.{decimals}f}"


def esc(text: object) -> str:
    """Safely escape user-supplied text before placing inside HTML."""
    return html.escape("" if text is None else str(text))


def get_initials(name: str) -> str:
    """Return up to 2 uppercase initials from a student name."""
    parts = [p for p in str(name).strip().split() if p]
    if not parts:
        return "ST"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def deadline_meta(deadline_str: str) -> tuple[str, str, str]:
    """Return (label, text_color, bg_color) for a deadline date string."""
    try:
        due = date.fromisoformat(str(deadline_str))
    except ValueError:
        return str(deadline_str), "#475569", "#F1F5F9"

    delta = (due - date.today()).days
    if delta < 0:
        return f"Closed ({abs(delta)}d ago)", "#B91C1C", "#FEF2F2"
    if delta == 0:
        return "Due today", "#C2410C", "#FFF7ED"
    if delta <= 7:
        return f"{delta}d left", "#C2410C", "#FFF7ED"
    if delta <= 30:
        return f"{delta}d left", "#6D28D9", "#F5F3FF"
    return f"{delta}d left", "#1E3A8A", "#EFF6FF"


def status_badge_html(status: str) -> str:
    """Return a styled HTML pill badge for an application status."""
    bg, fg, border = STATUS_BADGE_STYLES.get(status, ("#F1F5F9", "#334155", "#CBD5E1"))
    dot_color = STATUS_COLORS.get(status, "#64748B")
    return (
        f'<span class="status-badge" style="background:{bg};color:{fg};border-color:{border};">'
        f'<span class="status-dot" style="background:{dot_color};"></span>'
        f"{esc(status)}</span>"
    )


def render_html(markup: str) -> None:
    """Render HTML cleanly without indentation or blank lines so Markdown never treats it as code."""
    compact = " ".join(line.strip() for line in markup.splitlines() if line.strip())
    st.markdown(compact, unsafe_allow_html=True)


def navigate_to(page_name: str) -> None:
    """Switch active page in session state."""
    st.session_state["current_page"] = page_name


# -----------------------------------------------------------------------------
# Premium SaaS Styling
# -----------------------------------------------------------------------------

def inject_styles() -> None:
    """Inject modern white, navy blue, and purple SaaS stylesheet."""
    st.markdown(
        """
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

            html, body, [class*="css"] {
                font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            }

            /* Main canvas */
            .stApp {
                background-color: #F6F8FC;
                color: #0F172A;
            }

            .main .block-container,
            [data-testid="stMain"] .block-container {
                padding-top: 1.1rem;
                padding-bottom: 2.5rem;
                max-width: 1340px;
            }

            /* Inline code contrast in main area */
            .main code,
            [data-testid="stMain"] code {
                color: #1E3A8A;
                background: #EEF2FF;
                padding: 0.12rem 0.4rem;
                border-radius: 5px;
                font-size: 0.82rem;
            }

            /* Sidebar styling */
            section[data-testid="stSidebar"] {
                background: linear-gradient(180deg, #0F172A 0%, #172554 55%, #1E1B4B 100%);
                border-right: 1px solid rgba(255, 255, 255, 0.08);
            }

            section[data-testid="stSidebar"] * {
                color: #E2E8F0;
            }

            section[data-testid="stSidebar"] hr {
                border-color: rgba(255, 255, 255, 0.12);
                margin: 1rem 0;
            }

            /* Sidebar nav buttons */
            section[data-testid="stSidebar"] .stButton > button {
                width: 100%;
                display: flex;
                justify-content: flex-start !important;
                align-items: center;
                background: transparent;
                border: 1px solid transparent;
                color: #CBD5E1;
                border-radius: 10px;
                padding: 0.62rem 0.95rem;
                font-weight: 500;
                font-size: 0.92rem;
                transition: all 0.2s ease;
                box-shadow: none;
                text-align: left;
            }

            section[data-testid="stSidebar"] .stButton > button > div {
                width: 100%;
                display: flex;
                justify-content: flex-start !important;
                align-items: center;
                gap: 0.55rem;
            }

            section[data-testid="stSidebar"] .stButton > button:hover {
                background: rgba(124, 58, 237, 0.22);
                border-color: rgba(167, 139, 250, 0.35);
                color: #FFFFFF;
                transform: translateX(3px);
            }

            section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
                background: linear-gradient(135deg, #6D28D9 0%, #4F46E5 100%);
                border: 1px solid rgba(196, 181, 253, 0.45);
                color: #FFFFFF;
                font-weight: 600;
                box-shadow: 0 6px 18px rgba(109, 40, 217, 0.38);
            }

            section[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
                background: linear-gradient(135deg, #7C3AED 0%, #4338CA 100%);
                transform: translateX(2px);
            }

            /* Brand box in sidebar */
            .sidebar-brand {
                display: flex;
                align-items: center;
                gap: 0.75rem;
                padding: 0.5rem 0.35rem 0.85rem 0.35rem;
            }
            .brand-icon {
                width: 40px;
                height: 40px;
                border-radius: 12px;
                background: linear-gradient(135deg, #7C3AED 0%, #3B82F6 100%);
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 1.25rem;
                box-shadow: 0 6px 16px rgba(124, 58, 237, 0.45);
                flex-shrink: 0;
            }
            .brand-name {
                font-size: 1.08rem;
                font-weight: 700;
                color: #FFFFFF !important;
                line-height: 1.15;
                letter-spacing: -0.02em;
            }
            .brand-sub {
                font-size: 0.72rem;
                color: #A5B4FC !important;
                text-transform: uppercase;
                letter-spacing: 0.08em;
                font-weight: 600;
            }
            .sidebar-section-label {
                font-size: 0.7rem;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.1em;
                color: #94A3B8 !important;
                padding: 0.25rem 0.4rem 0.4rem 0.4rem;
            }
            .sidebar-footer-card {
                background: rgba(255, 255, 255, 0.06);
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 12px;
                padding: 0.8rem 0.9rem;
                font-size: 0.78rem;
                line-height: 1.45;
            }
            .sidebar-status-dot {
                display: inline-block;
                width: 8px;
                height: 8px;
                border-radius: 999px;
                background: #10B981;
                margin-right: 6px;
                box-shadow: 0 0 8px rgba(16, 185, 129, 0.75);
            }

            /* Hero banner */
            .hero-card {
                background: linear-gradient(125deg, #0F172A 0%, #1E3A8A 52%, #6D28D9 100%);
                border-radius: 18px;
                padding: 1.65rem 2rem;
                color: #FFFFFF;
                box-shadow: 0 12px 30px rgba(30, 58, 138, 0.18);
                margin-bottom: 1.35rem;
                position: relative;
                overflow: hidden;
            }
            .hero-card::after {
                content: "";
                position: absolute;
                right: -60px;
                top: -60px;
                width: 240px;
                height: 240px;
                border-radius: 50%;
                background: radial-gradient(circle, rgba(167, 139, 250, 0.35) 0%, rgba(167, 139, 250, 0) 70%);
                pointer-events: none;
            }
            .hero-eyebrow {
                display: inline-block;
                background: rgba(255, 255, 255, 0.14);
                border: 1px solid rgba(255, 255, 255, 0.22);
                color: #EDE9FE;
                font-size: 0.74rem;
                font-weight: 600;
                letter-spacing: 0.06em;
                text-transform: uppercase;
                padding: 0.24rem 0.65rem;
                border-radius: 999px;
                margin-bottom: 0.65rem;
            }
            .hero-card h1 {
                margin: 0;
                font-size: 1.95rem;
                font-weight: 800;
                letter-spacing: -0.025em;
                color: #FFFFFF;
                line-height: 1.2;
            }
            .hero-card p {
                margin: 0.45rem 0 0 0;
                font-size: 0.96rem;
                color: rgba(241, 245, 249, 0.9);
                max-width: 680px;
            }

            /* Page header (inner pages) */
            .page-header {
                margin-bottom: 1.15rem;
            }
            .page-header h2 {
                margin: 0;
                font-size: 1.6rem;
                font-weight: 800;
                color: #0F172A;
                letter-spacing: -0.025em;
            }
            .page-header p {
                margin: 0.25rem 0 0 0;
                font-size: 0.93rem;
                color: #64748B;
            }

            /* KPI Cards */
            .kpi-grid {
                display: grid;
                grid-template-columns: repeat(5, minmax(0, 1fr));
                gap: 1rem;
                margin-bottom: 1.35rem;
            }
            .kpi-grid-4 {
                display: grid;
                grid-template-columns: repeat(4, minmax(0, 1fr));
                gap: 1rem;
                margin-bottom: 1.25rem;
            }
            .kpi-card {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 16px;
                padding: 1.15rem 1.2rem;
                box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
                transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
                position: relative;
                overflow: hidden;
            }
            .kpi-card::before {
                content: "";
                position: absolute;
                top: 0;
                left: 0;
                right: 0;
                height: 3px;
                background: var(--kpi-accent, linear-gradient(90deg, #1E3A8A, #7C3AED));
            }
            .kpi-card:hover {
                transform: translateY(-3px);
                box-shadow: 0 12px 24px rgba(15, 23, 42, 0.08);
                border-color: #CBD5E1;
            }
            .kpi-top {
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 0.5rem;
                margin-bottom: 0.7rem;
            }
            .kpi-label {
                font-size: 0.72rem;
                font-weight: 700;
                color: #64748B;
                text-transform: uppercase;
                letter-spacing: 0.04em;
                line-height: 1.25;
            }
            .kpi-icon {
                width: 34px;
                height: 34px;
                border-radius: 10px;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 1.05rem;
                flex-shrink: 0;
            }
            .kpi-value {
                font-size: 1.65rem;
                font-weight: 800;
                color: #0F172A;
                letter-spacing: -0.025em;
                font-variant-numeric: tabular-nums;
                line-height: 1.15;
            }
            .kpi-sub {
                margin-top: 0.3rem;
                font-size: 0.76rem;
                color: #64748B;
            }

            /* Surface containers */
            div[data-testid="stVerticalBlockBorderWrapper"] {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0 !important;
                border-radius: 16px !important;
                box-shadow: 0 2px 10px rgba(15, 23, 42, 0.035);
                padding: 0.25rem;
            }

            .section-title {
                font-size: 1.05rem;
                font-weight: 700;
                color: #0F172A;
                margin: 0 0 0.15rem 0;
                letter-spacing: -0.015em;
            }
            .section-subtitle {
                font-size: 0.82rem;
                color: #64748B;
                margin: 0 0 0.85rem 0;
            }

            /* Scholarship Card */
            .sch-card {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 16px;
                padding: 1.25rem 1.3rem 1.05rem 1.3rem;
                box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
                transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
                margin-bottom: 0.55rem;
                min-height: 225px;
                display: flex;
                flex-direction: column;
                justify-content: space-between;
            }
            .sch-card:hover {
                transform: translateY(-2px);
                box-shadow: 0 12px 26px rgba(30, 58, 138, 0.09);
                border-color: #C4B5FD;
            }
            .sch-header {
                display: flex;
                justify-content: space-between;
                align-items: flex-start;
                gap: 0.75rem;
                margin-bottom: 0.65rem;
            }
            .sch-provider-pill {
                display: inline-block;
                background: #EFF6FF;
                color: #1E3A8A;
                border: 1px solid #BFDBFE;
                font-size: 0.72rem;
                font-weight: 600;
                padding: 0.18rem 0.6rem;
                border-radius: 999px;
                margin-bottom: 0.45rem;
            }
            .sch-title {
                font-size: 1.08rem;
                font-weight: 700;
                color: #0F172A;
                line-height: 1.3;
                margin: 0;
            }
            .sch-amount {
                font-size: 1.15rem;
                font-weight: 800;
                color: #6D28D9;
                white-space: nowrap;
                font-variant-numeric: tabular-nums;
                background: #F5F3FF;
                border: 1px solid #DDD6FE;
                padding: 0.28rem 0.65rem;
                border-radius: 10px;
            }
            .sch-elig {
                font-size: 0.85rem;
                color: #475569;
                line-height: 1.5;
                margin: 0.35rem 0 0.85rem 0;
                display: -webkit-box;
                -webkit-line-clamp: 2;
                -webkit-box-orient: vertical;
                overflow: hidden;
            }
            .sch-meta {
                display: flex;
                flex-wrap: wrap;
                align-items: center;
                justify-content: space-between;
                gap: 0.5rem;
                padding-top: 0.75rem;
                border-top: 1px solid #F1F5F9;
                font-size: 0.79rem;
                color: #475569;
            }
            .deadline-pill {
                display: inline-block;
                font-size: 0.73rem;
                font-weight: 600;
                padding: 0.2rem 0.6rem;
                border-radius: 999px;
            }

            /* Status badges */
            .status-badge {
                display: inline-flex;
                align-items: center;
                gap: 0.35rem;
                padding: 0.22rem 0.65rem;
                border-radius: 999px;
                border: 1px solid transparent;
                font-size: 0.76rem;
                font-weight: 600;
                white-space: nowrap;
            }
            .status-dot {
                width: 6px;
                height: 6px;
                border-radius: 999px;
                display: inline-block;
            }

            /* Activity feed rows */
            .activity-row {
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 0.85rem;
                padding: 0.72rem 0.8rem;
                border-radius: 12px;
                border: 1px solid #F1F5F9;
                background: #F8FAFC;
                margin-bottom: 0.55rem;
                transition: background 0.15s ease, border-color 0.15s ease;
            }
            .activity-row:hover {
                background: #F1F5F9;
                border-color: #E2E8F0;
            }
            .activity-left {
                display: flex;
                align-items: center;
                gap: 0.75rem;
                min-width: 0;
            }
            .avatar-circle {
                width: 36px;
                height: 36px;
                border-radius: 999px;
                background: linear-gradient(135deg, #1E3A8A 0%, #7C3AED 100%);
                color: #FFFFFF;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 0.78rem;
                font-weight: 700;
                flex-shrink: 0;
            }
            .activity-title {
                font-size: 0.88rem;
                font-weight: 600;
                color: #0F172A;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }
            .activity-meta {
                font-size: 0.77rem;
                color: #64748B;
            }

            /* Styled HTML table for Applications with badges */
            .saas-table-wrap {
                width: 100%;
                overflow-x: auto;
                border-radius: 14px;
                border: 1px solid #E2E8F0;
                background: #FFFFFF;
            }
            .saas-table {
                width: 100%;
                border-collapse: collapse;
                font-size: 0.87rem;
            }
            .saas-table thead th {
                background: #F8FAFC;
                color: #475569;
                font-size: 0.73rem;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.05em;
                text-align: left;
                padding: 0.82rem 1rem;
                border-bottom: 1px solid #E2E8F0;
                white-space: nowrap;
            }
            .saas-table tbody td {
                padding: 0.85rem 1rem;
                border-bottom: 1px solid #F1F5F9;
                color: #1E293B;
                vertical-align: middle;
            }
            .saas-table tbody tr:last-child td {
                border-bottom: none;
            }
            .saas-table tbody tr:hover {
                background: #F8FAFC;
            }
            .usn-code {
                font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
                font-size: 0.8rem;
                font-weight: 600;
                background: #F1F5F9;
                color: #1E3A8A;
                padding: 0.16rem 0.5rem;
                border-radius: 6px;
            }

            /* Primary buttons in main area */
            .main .stButton > button[kind="primary"],
            .main .stFormSubmitButton > button[kind="primary"],
            [data-testid="stMain"] .stButton > button[kind="primary"],
            [data-testid="stMain"] .stFormSubmitButton > button[kind="primary"] {
                background: linear-gradient(135deg, #1E3A8A 0%, #6D28D9 100%);
                border: none;
                color: #FFFFFF;
                font-weight: 600;
                border-radius: 10px;
                padding: 0.55rem 1.2rem;
                box-shadow: 0 4px 12px rgba(109, 40, 217, 0.25);
                transition: transform 0.15s ease, box-shadow 0.15s ease;
            }
            .main .stButton > button[kind="primary"]:hover,
            .main .stFormSubmitButton > button[kind="primary"]:hover,
            [data-testid="stMain"] .stButton > button[kind="primary"]:hover,
            [data-testid="stMain"] .stFormSubmitButton > button[kind="primary"]:hover {
                transform: translateY(-1px);
                box-shadow: 0 8px 18px rgba(109, 40, 217, 0.34);
            }
            .main .stButton > button[kind="secondary"],
            .main .stFormSubmitButton > button[kind="secondary"],
            [data-testid="stMain"] .stButton > button[kind="secondary"],
            [data-testid="stMain"] .stFormSubmitButton > button[kind="secondary"] {
                border-radius: 10px;
                border: 1px solid #CBD5E1;
                color: #1E293B;
                background: #FFFFFF;
                font-weight: 600;
                transition: all 0.15s ease;
            }
            .main .stButton > button[kind="secondary"]:hover,
            .main .stFormSubmitButton > button[kind="secondary"]:hover,
            [data-testid="stMain"] .stButton > button[kind="secondary"]:hover,
            [data-testid="stMain"] .stFormSubmitButton > button[kind="secondary"]:hover {
                border-color: #7C3AED;
                color: #6D28D9;
                background: #F5F3FF;
            }

            /* Summary strip inside Submit Application */
            .info-strip {
                background: linear-gradient(90deg, #EFF6FF 0%, #F5F3FF 100%);
                border: 1px solid #DDD6FE;
                border-radius: 12px;
                padding: 0.85rem 1.05rem;
                display: flex;
                flex-wrap: wrap;
                gap: 1.25rem;
                align-items: center;
                justify-content: space-between;
                margin-bottom: 1rem;
                font-size: 0.85rem;
                color: #1E293B;
            }

            /* Empty state */
            .empty-state {
                text-align: center;
                padding: 2.2rem 1.5rem;
                background: #FFFFFF;
                border: 1px dashed #CBD5E1;
                border-radius: 16px;
                color: #475569;
            }
            .empty-state h4 {
                margin: 0.45rem 0 0.25rem 0;
                color: #0F172A;
                font-weight: 700;
            }
            .empty-state p {
                margin: 0;
                font-size: 0.88rem;
                color: #64748B;
            }

            /* Responsive breakpoints */
            @media (max-width: 1180px) {
                .kpi-grid {
                    grid-template-columns: repeat(3, minmax(0, 1fr));
                }
            }
            @media (max-width: 900px) {
                .kpi-grid, .kpi-grid-4 {
                    grid-template-columns: repeat(2, minmax(0, 1fr));
                }
                .hero-card {
                    padding: 1.25rem 1.35rem;
                }
                .hero-card h1 {
                    font-size: 1.5rem;
                }
            }
            @media (max-width: 600px) {
                .kpi-grid, .kpi-grid-4 {
                    grid-template-columns: 1fr;
                }
                .sch-header {
                    flex-direction: column;
                }
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str) -> None:
    """Render a consistent header block for inner pages."""
    render_html(
        f"""
        <div class="page-header">
            <h2>{esc(title)}</h2>
            <p>{esc(subtitle)}</p>
        </div>
        """
    )


def render_kpi_cards(cards: list[dict[str, str]], grid_class: str = "kpi-grid") -> None:
    """Render a responsive grid of SaaS KPI cards."""
    html_parts = [f'<div class="{grid_class}">']
    for card in cards:
        html_parts.append(
            f'<div class="kpi-card" style="--kpi-accent:{card["accent"]};">'
            f'<div class="kpi-top">'
            f'<span class="kpi-label">{esc(card["label"])}</span>'
            f'<span class="kpi-icon" style="background:{card["icon_bg"]};color:{card["icon_fg"]};">{card["icon"]}</span>'
            f'</div>'
            f'<div class="kpi-value">{esc(card["value"])}</div>'
            f'<div class="kpi-sub">{esc(card["sub"])}</div>'
            f'</div>'
        )
    html_parts.append("</div>")
    render_html("".join(html_parts))


def style_plotly_fig(fig: go.Figure, height: int = 330) -> go.Figure:
    """Apply clean SaaS styling to Plotly figures."""
    fig.update_layout(
        height=height,
        margin=dict(l=16, r=16, t=24, b=16),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", color="#334155", size=12),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=-0.22,
            xanchor="center",
            x=0.5,
            font=dict(size=11, color="#475569"),
        ),
        hoverlabel=dict(
            bgcolor="#0F172A",
            bordercolor="#0F172A",
            font=dict(color="#FFFFFF", family="Inter, sans-serif", size=12),
        ),
    )
    fig.update_xaxes(showgrid=False, linecolor="#E2E8F0", tickfont=dict(color="#475569"))
    fig.update_yaxes(gridcolor="#F1F5F9", zerolinecolor="#E2E8F0", tickfont=dict(color="#475569"))
    return fig


def render_empty_state(icon: str, title: str, message: str) -> None:
    """Display a clean empty-state panel."""
    render_html(
        f"""
        <div class="empty-state">
            <div style="font-size:2rem;">{icon}</div>
            <h4>{esc(title)}</h4>
            <p>{esc(message)}</p>
        </div>
        """
    )


# -----------------------------------------------------------------------------
# Scholarship Details Dialog
# -----------------------------------------------------------------------------

@st.dialog("Scholarship Details", width="large")
def show_scholarship_dialog(row: dict[str, object]) -> None:
    """Display complete details for a selected scholarship in a modal dialog."""
    sch_id = int(row["scholarship_id"])
    breakdown = get_scholarship_application_breakdown(sch_id)
    total_apps = sum(breakdown.values())
    due_label, due_fg, due_bg = deadline_meta(str(row["deadline"]))

    render_html(
        f"""
        <div style="margin-bottom:0.8rem;">
            <span class="sch-provider-pill">{esc(row['provider'])}</span>
            <h3 style="margin:0.15rem 0 0.35rem 0;color:#0F172A;font-weight:800;">
                {esc(row['name'])}
            </h3>
            <div style="display:flex;flex-wrap:wrap;gap:0.6rem;align-items:center;">
                <span class="sch-amount">{esc(fmt_money(float(row['amount']), 2))}</span>
                <span class="deadline-pill" style="background:{due_bg};color:{due_fg};">
                    Deadline: {esc(row['deadline'])} · {esc(due_label)}
                </span>
                <span class="deadline-pill" style="background:#F1F5F9;color:#334155;">
                    ID #{sch_id}
                </span>
            </div>
        </div>
        """
    )

    st.markdown("**Eligibility Criteria**")
    st.info(str(row["eligibility"]))

    st.markdown("**Application Statistics**")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total", total_apps)
    c2.metric("Pending", breakdown["Pending"])
    c3.metric("Approved", breakdown["Approved"])
    c4.metric("Rejected", breakdown["Rejected"])

    st.write("")
    if st.button("Apply for This Scholarship", type="primary", icon=":material/edit_document:", width="stretch"):
        st.session_state["preselected_scholarship_id"] = sch_id
        st.session_state["current_page"] = "Submit Application"
        st.rerun()


# -----------------------------------------------------------------------------
# Sidebar Navigation
# -----------------------------------------------------------------------------

def render_sidebar() -> str:
    """Render the modern navy/purple SaaS sidebar navigation."""
    with st.sidebar:
        render_html(
            """
            <div class="sidebar-brand">
                <div class="brand-icon">🎓</div>
                <div>
                    <div class="brand-name">ScholarTrack</div>
                    <div class="brand-sub">Management Suite</div>
                </div>
            </div>
            """
        )
        st.divider()
        st.markdown('<div class="sidebar-section-label">Workspace</div>', unsafe_allow_html=True)

        current_page = st.session_state["current_page"]
        for label, icon in NAV_ITEMS:
            is_active = current_page == label
            if st.button(
                label,
                key=f"nav_{label}",
                icon=icon,
                type="primary" if is_active else "secondary",
                width="stretch",
            ):
                st.session_state["current_page"] = label
                st.rerun()

        st.divider()
        diag = get_db_diagnostics()
        render_html(
            f"""
            <div class="sidebar-footer-card">
                <div style="font-weight:600;color:#FFFFFF;margin-bottom:0.25rem;">
                    <span class="sidebar-status-dot"></span>SQLite Connected
                </div>
                <div style="color:#CBD5E1;">
                    {diag['scholarships_count']} scholarships · {diag['applications_count']} applications
                </div>
                <div style="color:#94A3B8;margin-top:0.25rem;font-size:0.72rem;">
                    Database: {esc(DB_PATH.name)}
                </div>
            </div>
            """
        )

    return st.session_state["current_page"]


# -----------------------------------------------------------------------------
# Page 1: Dashboard
# -----------------------------------------------------------------------------

def show_dashboard() -> None:
    """Render the executive SaaS overview dashboard."""
    render_html(
        """
        <div class="hero-card">
            <span class="hero-eyebrow">SaaS Scholarship Workspace</span>
            <h1>Welcome to Scholarship Tracker</h1>
            <p>
                Monitor funding opportunities, review student submissions, track approval trends,
                and stay ahead of upcoming deadlines from one unified dashboard.
            </p>
        </div>
        """
    )

    action_col1, action_col2, action_spacer = st.columns([1.45, 1.55, 3.0])
    with action_col1:
        if st.button("Add Scholarship", type="primary", icon=":material/add_circle:", width="stretch"):
            navigate_to("Add Scholarship")
            st.rerun()
    with action_col2:
        if st.button("Submit Application", type="secondary", icon=":material/edit_document:", width="stretch"):
            navigate_to("Submit Application")
            st.rerun()

    st.write("")

    scholarships_df = get_scholarships()
    applications_df = get_applications()

    total_scholarships = len(scholarships_df)
    total_applications = len(applications_df)
    pending_count = int((applications_df["status"] == "Pending").sum()) if total_applications else 0
    approved_count = int((applications_df["status"] == "Approved").sum()) if total_applications else 0
    total_amount = float(scholarships_df["amount"].sum()) if total_scholarships else 0.0
    approval_rate = (approved_count / total_applications * 100) if total_applications else 0.0

    render_kpi_cards(
        [
            {
                "label": "Total Scholarships",
                "value": str(total_scholarships),
                "sub": f"{scholarships_df['provider'].nunique() if total_scholarships else 0} active provider(s)",
                "icon": "🎓",
                "icon_bg": "#EFF6FF",
                "icon_fg": "#1E3A8A",
                "accent": "linear-gradient(90deg, #1E3A8A, #3B82F6)",
            },
            {
                "label": "Total Applications",
                "value": str(total_applications),
                "sub": f"{applications_df['usn'].nunique() if total_applications else 0} unique student(s)",
                "icon": "📄",
                "icon_bg": "#F5F3FF",
                "icon_fg": "#6D28D9",
                "accent": "linear-gradient(90deg, #6D28D9, #A78BFA)",
            },
            {
                "label": "Pending Applications",
                "value": str(pending_count),
                "sub": "Awaiting review decision",
                "icon": "⏳",
                "icon_bg": "#FFF7ED",
                "icon_fg": "#C2410C",
                "accent": "linear-gradient(90deg, #F97316, #FB923C)",
            },
            {
                "label": "Approved Applications",
                "value": str(approved_count),
                "sub": f"{approval_rate:.1f}% approval rate",
                "icon": "✅",
                "icon_bg": "#ECFDF5",
                "icon_fg": "#047857",
                "accent": "linear-gradient(90deg, #10B981, #34D399)",
            },
            {
                "label": "Total Scholarship Aid",
                "value": fmt_money(total_amount, 0),
                "sub": "Combined funding pool",
                "icon": "💰",
                "icon_bg": "#EEF2FF",
                "icon_fg": "#4338CA",
                "accent": "linear-gradient(90deg, #0F172A, #6D28D9)",
            },
        ]
    )

    if total_scholarships == 0 and total_applications == 0:
        render_empty_state(
            "🚀",
            "Ready to track your first scholarship!",
            "Use the Add Scholarship button above to create a scholarship program, then submit student applications to unlock live charts and analytics.",
        )
        return

    # Row 1: Application Status Pie Chart + Scholarship Statistics Bar Chart
    chart_left, chart_right = st.columns([1, 1.35])

    with chart_left:
        with st.container(border=True):
            st.markdown('<div class="section-title">Application Status Breakdown</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Live distribution across review stages</div>', unsafe_allow_html=True)
            if applications_df.empty:
                render_empty_state("📊", "No applications yet", "Submit an application to view status proportions.")
            else:
                status_counts = (
                    applications_df["status"]
                    .value_counts()
                    .reindex(STATUS_OPTIONS, fill_value=0)
                    .reset_index()
                )
                status_counts.columns = ["Status", "Count"]
                status_counts = status_counts[status_counts["Count"] > 0]
                fig_pie = px.pie(
                    status_counts,
                    values="Count",
                    names="Status",
                    hole=0.58,
                    color="Status",
                    color_discrete_map=STATUS_COLORS,
                )
                fig_pie.update_traces(
                    textposition="inside",
                    textinfo="percent+label",
                    marker=dict(line=dict(color="#FFFFFF", width=2)),
                    hovertemplate="<b>%{label}</b><br>Applications: %{value} (%{percent})<extra></extra>",
                )
                style_plotly_fig(fig_pie, height=320)
                st.plotly_chart(fig_pie, width="stretch")

    with chart_right:
        with st.container(border=True):
            st.markdown('<div class="section-title">Scholarship Statistics</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Award amount and applicant demand per scholarship</div>', unsafe_allow_html=True)
            if scholarships_df.empty:
                render_empty_state("🎓", "No scholarships yet", "Add scholarships to compare funding and demand.")
            else:
                top_df = scholarships_df.sort_values("amount", ascending=False).head(8).copy()
                top_df["short_name"] = top_df["name"].apply(lambda x: x if len(x) <= 22 else x[:19] + "...")
                fig_bar = go.Figure()
                fig_bar.add_trace(
                    go.Bar(
                        x=top_df["short_name"],
                        y=top_df["amount"],
                        name=f"Amount ({get_currency()})",
                        marker_color="#1E3A8A",
                        marker_line_width=0,
                        yaxis="y1",
                        hovertemplate="<b>%{customdata}</b><br>Amount: " + get_currency() + "%{y:,.0f}<extra></extra>",
                        customdata=top_df["name"],
                    )
                )
                fig_bar.add_trace(
                    go.Bar(
                        x=top_df["short_name"],
                        y=top_df["applicant_count"],
                        name="Applicants",
                        marker_color="#7C3AED",
                        yaxis="y2",
                        width=0.28,
                        hovertemplate="<b>%{customdata}</b><br>Applicants: %{y}<extra></extra>",
                        customdata=top_df["name"],
                    )
                )
                fig_bar.update_layout(
                    barmode="group",
                    yaxis=dict(title=f"Amount ({get_currency()})", gridcolor="#F1F5F9"),
                    yaxis2=dict(title="Applicants", overlaying="y", side="right", showgrid=False, dtick=1),
                )
                style_plotly_fig(fig_bar, height=320)
                st.plotly_chart(fig_bar, width="stretch")

    st.write("")

    # Row 2: Upcoming Deadlines + Recent Application Activity
    bottom_left, bottom_right = st.columns([1.1, 1.1])

    with bottom_left:
        with st.container(border=True):
            st.markdown('<div class="section-title">Upcoming Scholarship Deadlines</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Next closing opportunities sorted by due date</div>', unsafe_allow_html=True)
            if scholarships_df.empty:
                st.caption("No scholarships added yet.")
            else:
                today_str = date.today().isoformat()
                upcoming_df = scholarships_df[scholarships_df["deadline"] >= today_str].sort_values("deadline").head(5)
                if upcoming_df.empty:
                    st.caption("All listed scholarship deadlines have already passed.")
                else:
                    rows_html = []
                    for r in upcoming_df.itertuples(index=False):
                        due_label, due_fg, due_bg = deadline_meta(str(r.deadline))
                        rows_html.append(
                            f"""
                            <div class="activity-row">
                                <div class="activity-left">
                                    <div class="avatar-circle" style="background:linear-gradient(135deg,#EFF6FF,#EDE9FE);color:#1E3A8A;border:1px solid #C4B5FD;">
                                        📅
                                    </div>
                                    <div style="min-width:0;">
                                        <div class="activity-title">{esc(r.name)}</div>
                                        <div class="activity-meta">{esc(r.provider)} · {esc(fmt_money(r.amount))} · Due {esc(r.deadline)}</div>
                                    </div>
                                </div>
                                <span class="deadline-pill" style="background:{due_bg};color:{due_fg};white-space:nowrap;">
                                    {esc(due_label)}
                                </span>
                            </div>
                            """
                        )
                    render_html("".join(rows_html))

    with bottom_right:
        with st.container(border=True):
            st.markdown('<div class="section-title">Recent Application Activity</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Latest student submissions and status updates</div>', unsafe_allow_html=True)
            if applications_df.empty:
                st.caption("No student applications recorded yet.")
            else:
                recent_df = applications_df.head(5)
                rows_html = []
                for r in recent_df.itertuples(index=False):
                    rows_html.append(
                        f"""
                        <div class="activity-row">
                            <div class="activity-left">
                                <div class="avatar-circle">{esc(get_initials(r.student_name))}</div>
                                <div style="min-width:0;">
                                    <div class="activity-title">{esc(r.student_name)} <span style="font-weight:500;color:#64748B;">({esc(r.usn)})</span></div>
                                    <div class="activity-meta">{esc(r.scholarship_name)} · {esc(r.applied_date)}</div>
                                </div>
                            </div>
                            {status_badge_html(str(r.status))}
                        </div>
                        """
                    )
                render_html("".join(rows_html))


# -----------------------------------------------------------------------------
# Page 2: Scholarships Catalog
# -----------------------------------------------------------------------------

def show_scholarships_page() -> None:
    """Display scholarships with search, provider filters, cards/table toggle, and details modal."""
    render_page_header(
        "Scholarships Directory",
        "Browse available scholarship programs, filter by provider or keyword, and inspect full eligibility details.",
    )

    f_col1, f_col2, f_col3, f_col4 = st.columns([2.1, 1.3, 1.45, 1.0])
    with f_col1:
        search_query = st.text_input(
            "Search",
            placeholder="Search name, provider, or keyword...",
            label_visibility="collapsed",
        )
    with f_col2:
        providers = ["All Providers"] + get_providers()
        selected_provider = st.selectbox("Provider", providers, label_visibility="collapsed")
    with f_col3:
        sort_labels = {
            "Soonest Deadline": "deadline_asc",
            "Highest Amount": "amount_desc",
            "Name (A–Z)": "name_asc",
            "Most Applicants": "applicants_desc",
        }
        selected_sort_label = st.selectbox("Sort", list(sort_labels.keys()), label_visibility="collapsed")
    with f_col4:
        view_mode = st.segmented_control(
            "View",
            options=["Cards", "Table"],
            default=st.session_state.get("default_scholarship_view", "Cards"),
            label_visibility="collapsed",
        )
        if view_mode is None:
            view_mode = "Cards"

    scholarships_df = get_scholarships(
        search_query=search_query,
        provider_filter=selected_provider,
        sort_by=sort_labels[selected_sort_label],
    )

    top_info_col, top_btn_col = st.columns([4, 1.3])
    with top_info_col:
        st.caption(f"Showing **{len(scholarships_df)}** scholarship program(s).")
    with top_btn_col:
        if st.button("Add Scholarship", type="primary", icon=":material/add_circle:", width="stretch"):
            navigate_to("Add Scholarship")
            st.rerun()

    if scholarships_df.empty:
        render_empty_state(
            "🔍",
            "No matching scholarships found",
            "Try clearing your search filter or add a new scholarship program from the sidebar.",
        )
        return

    if view_mode == "Cards":
        records = scholarships_df.to_dict(orient="records")
        for idx in range(0, len(records), 2):
            cols = st.columns(2)
            for col_offset, col in enumerate(cols):
                pos = idx + col_offset
                if pos >= len(records):
                    continue
                row = records[pos]
                due_label, due_fg, due_bg = deadline_meta(str(row["deadline"]))
                applicants = int(row["applicant_count"])
                with col:
                    render_html(
                        f"""
                        <div class="sch-card">
                            <div>
                                <div class="sch-header">
                                    <div style="min-width:0;">
                                        <span class="sch-provider-pill">{esc(row['provider'])}</span>
                                        <h3 class="sch-title">{esc(row['name'])}</h3>
                                    </div>
                                    <div class="sch-amount">{esc(fmt_money(row['amount']))}</div>
                                </div>
                                <p class="sch-elig">{esc(row['eligibility'])}</p>
                            </div>
                            <div class="sch-meta">
                                <span>📅 Due <b>{esc(row['deadline'])}</b></span>
                                <span class="deadline-pill" style="background:{due_bg};color:{due_fg};">{esc(due_label)}</span>
                                <span>👥 <b>{applicants}</b> applicant(s)</span>
                            </div>
                        </div>
                        """
                    )
                    if st.button(
                        "View Details",
                        key=f"view_sch_{row['scholarship_id']}",
                        icon=":material/visibility:",
                        width="stretch",
                    ):
                        show_scholarship_dialog(row)
    else:
        display_df = scholarships_df.copy()
        display_df["amount"] = display_df["amount"].apply(lambda v: fmt_money(v, 2))
        display_df = display_df.rename(
            columns={
                "scholarship_id": "ID",
                "name": "Scholarship Name",
                "provider": "Provider",
                "eligibility": "Eligibility Criteria",
                "amount": "Amount",
                "deadline": "Deadline",
                "applicant_count": "Applicants",
            }
        )
        with st.container(border=True):
            st.dataframe(display_df, width="stretch", hide_index=True)

            st.write("")
            options = {
                f"#{r.scholarship_id} — {r.name} ({r.provider})": r._asdict()
                for r in scholarships_df.itertuples(index=False)
            }
            d_col1, d_col2 = st.columns([3.5, 1.2])
            with d_col1:
                chosen_label = st.selectbox("Inspect scholarship details", list(options.keys()), label_visibility="collapsed")
            with d_col2:
                if st.button("View Details", type="primary", icon=":material/visibility:", width="stretch"):
                    show_scholarship_dialog(options[chosen_label])


# -----------------------------------------------------------------------------
# Page 3: Applications Management
# -----------------------------------------------------------------------------

def show_applications_page() -> None:
    """Display applications with color-coded status badges and status/remarks editor."""
    render_page_header(
        "Applications Management",
        "Review student submissions, filter by status, and update application decisions and remarks.",
    )

    if st.session_state.get("last_update_feedback"):
        ok, msg = st.session_state["last_update_feedback"]
        if ok:
            st.success(msg)
        else:
            st.error(msg)
        st.session_state["last_update_feedback"] = None

    all_apps_df = get_applications()
    total_apps = len(all_apps_df)
    pending_apps = int((all_apps_df["status"] == "Pending").sum()) if total_apps else 0
    approved_apps = int((all_apps_df["status"] == "Approved").sum()) if total_apps else 0
    rejected_apps = int((all_apps_df["status"] == "Rejected").sum()) if total_apps else 0

    render_kpi_cards(
        [
            {
                "label": "Total Submitted",
                "value": str(total_apps),
                "sub": "All recorded applications",
                "icon": "📋",
                "icon_bg": "#EFF6FF",
                "icon_fg": "#1E3A8A",
                "accent": "linear-gradient(90deg, #1E3A8A, #3B82F6)",
            },
            {
                "label": "Pending Review",
                "value": str(pending_apps),
                "sub": "Needs evaluation",
                "icon": "🟠",
                "icon_bg": "#FFF7ED",
                "icon_fg": "#C2410C",
                "accent": "linear-gradient(90deg, #F97316, #FB923C)",
            },
            {
                "label": "Approved",
                "value": str(approved_apps),
                "sub": "Selected candidates",
                "icon": "🟢",
                "icon_bg": "#ECFDF5",
                "icon_fg": "#047857",
                "accent": "linear-gradient(90deg, #10B981, #34D399)",
            },
            {
                "label": "Rejected",
                "value": str(rejected_apps),
                "sub": "Not selected",
                "icon": "🔴",
                "icon_bg": "#FEF2F2",
                "icon_fg": "#B91C1C",
                "accent": "linear-gradient(90deg, #EF4444, #F87171)",
            },
        ],
        grid_class="kpi-grid-4",
    )

    f_col1, f_col2, f_col3 = st.columns([2.5, 1.3, 1.2])
    with f_col1:
        search_query = st.text_input(
            "Search applications",
            placeholder="Search by student name, USN, scholarship, or provider...",
            label_visibility="collapsed",
        )
    with f_col2:
        selected_status = st.selectbox(
            "Status filter",
            ["All Statuses"] + STATUS_OPTIONS,
            label_visibility="collapsed",
        )
    with f_col3:
        if st.button("New Application", type="primary", icon=":material/edit_document:", width="stretch"):
            navigate_to("Submit Application")
            st.rerun()

    filtered_df = get_applications(status_filter=selected_status, search_query=search_query)

    if filtered_df.empty:
        render_empty_state(
            "📭",
            "No applications found",
            "No student applications match your current filter. Submit a new application to get started.",
        )
        return

    st.caption(f"Showing **{len(filtered_df)}** application(s).")

    # Styled HTML Table with color-coded status badges
    table_rows = []
    for r in filtered_df.itertuples(index=False):
        remarks_text = esc(r.remarks) if str(r.remarks).strip() else '<span style="color:#94A3B8;">—</span>'
        table_rows.append(
            f"""
            <tr>
                <td style="font-weight:600;color:#0F172A;">{esc(r.student_name)}</td>
                <td><span class="usn-code">{esc(r.usn)}</span></td>
                <td>
                    <div style="font-weight:600;color:#1E293B;">{esc(r.scholarship_name)}</div>
                    <div style="font-size:0.75rem;color:#64748B;">{esc(r.provider)}</div>
                </td>
                <td style="white-space:nowrap;color:#475569;">{esc(r.applied_date)}</td>
                <td>{status_badge_html(str(r.status))}</td>
                <td style="color:#475569;max-width:260px;">{remarks_text}</td>
            </tr>
            """
        )

    render_html(
        f"""
        <div class="saas-table-wrap">
            <table class="saas-table">
                <thead>
                    <tr>
                        <th>Student Name</th>
                        <th>USN</th>
                        <th>Scholarship Name</th>
                        <th>Applied Date</th>
                        <th>Status</th>
                        <th>Remarks</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(table_rows)}
                </tbody>
            </table>
        </div>
        """
    )

    st.write("")
    st.write("")

    # Update Status & Remarks Panel
    with st.container(border=True):
        st.markdown('<div class="section-title">Update Application Status & Remarks</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-subtitle">Select an application to update its review status or add committee remarks.</div>',
            unsafe_allow_html=True,
        )

        app_map = {
            f"#{r.application_id} — {r.student_name} ({r.usn}) · {r.scholarship_name}": r._asdict()
            for r in all_apps_df.itertuples(index=False)
        }
        selected_app_label = st.selectbox("Select Application", list(app_map.keys()))
        selected_app = app_map[selected_app_label]
        app_id = int(selected_app["application_id"])
        current_status = str(selected_app["status"])
        status_idx = STATUS_OPTIONS.index(current_status) if current_status in STATUS_OPTIONS else 0

        with st.form(f"update_app_form_{app_id}"):
            u_col1, u_col2 = st.columns([1.2, 2.5])
            with u_col1:
                new_status = st.selectbox("New Status *", STATUS_OPTIONS, index=status_idx)
            with u_col2:
                new_remarks = st.text_input(
                    "Remarks",
                    value=str(selected_app["remarks"] or ""),
                    placeholder="e.g., Documents verified and approved by committee.",
                )

            save_btn = st.form_submit_button("Save Update", type="primary", icon=":material/check_circle:")
            if save_btn:
                ok, msg = update_application_status(app_id, new_status, new_remarks)
                st.session_state["last_update_feedback"] = (ok, msg)
                st.rerun()


# -----------------------------------------------------------------------------
# Page 4: Add Scholarship Form
# -----------------------------------------------------------------------------

def show_add_scholarship_page() -> None:
    """Dedicated SaaS form page for adding new scholarships."""
    render_page_header(
        "Add Scholarship",
        "Create a new scholarship opportunity. All required fields marked with * are validated before saving.",
    )

    if st.session_state.get("last_sch_feedback"):
        ok, msg = st.session_state["last_sch_feedback"]
        if ok:
            st.success(msg)
        else:
            st.error(msg)
        st.session_state["last_sch_feedback"] = None

    ver = st.session_state["sch_form_ver"]

    form_col, side_col = st.columns([1.8, 1])

    with form_col:
        with st.container(border=True):
            st.markdown('<div class="section-title">Scholarship Details</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="section-subtitle">Provide clear funding details so students can discover and apply easily.</div>',
                unsafe_allow_html=True,
            )

            with st.form(f"add_scholarship_form_v{ver}"):
                c1, c2 = st.columns(2)
                with c1:
                    name = st.text_input(
                        "Scholarship Name *",
                        placeholder="e.g., Merit Excellence Scholarship",
                        key=f"sch_name_{ver}",
                    )
                with c2:
                    provider = st.text_input(
                        "Provider *",
                        placeholder="e.g., National Ed. Foundation",
                        key=f"sch_provider_{ver}",
                    )

                c3, c4 = st.columns(2)
                with c3:
                    amount = st.number_input(
                        f"Scholarship Amount ({get_currency()}) *",
                        min_value=1.0,
                        value=25000.0,
                        step=1000.0,
                        key=f"sch_amount_{ver}",
                    )
                with c4:
                    deadline = st.date_input(
                        "Application Deadline *",
                        value=date.today(),
                        key=f"sch_deadline_{ver}",
                    )

                eligibility = st.text_area(
                    "Eligibility Criteria *",
                    placeholder="e.g., Full-time undergraduate students with CGPA >= 8.0 and annual family income below 5,00,000.",
                    height=120,
                    key=f"sch_elig_{ver}",
                )

                b1, b2, _ = st.columns([1.85, 1.45, 0.7])
                with b1:
                    submitted = st.form_submit_button(
                        "Add Scholarship",
                        type="primary",
                        icon=":material/add_circle:",
                        width="stretch",
                    )
                with b2:
                    reset_clicked = st.form_submit_button(
                        "Reset Form",
                        type="secondary",
                        icon=":material/restart_alt:",
                        width="stretch",
                    )

                if reset_clicked:
                    st.session_state["sch_form_ver"] += 1
                    st.rerun()

                if submitted:
                    ok, msg = add_scholarship(name, provider, eligibility, amount, deadline)
                    if ok:
                        st.session_state["last_sch_feedback"] = (True, msg)
                        st.session_state["sch_form_ver"] += 1
                        st.rerun()
                    else:
                        st.error(msg)

    with side_col:
        with st.container(border=True):
            st.markdown('<div class="section-title">Quick Guidelines</div>', unsafe_allow_html=True)
            st.markdown(
                """
                - Use a **clear, unique name** so applicants can identify the program quickly.
                - Enter the official **provider or trust name** for accurate filtering.
                - Double-check the **application deadline** and **award amount**.
                - Mention GPA, branch, year, or income limits under **eligibility criteria**.
                """
            )

        st.write("")
        recent_sch = get_scholarships(sort_by="deadline_asc").head(4)
        with st.container(border=True):
            st.markdown('<div class="section-title">Recently Listed</div>', unsafe_allow_html=True)
            if recent_sch.empty:
                st.caption("No scholarships added yet.")
            else:
                items = []
                for r in recent_sch.itertuples(index=False):
                    items.append(
                        f"""
                        <div class="activity-row" style="padding:0.55rem 0.7rem;">
                            <div style="min-width:0;">
                                <div class="activity-title">{esc(r.name)}</div>
                                <div class="activity-meta">{esc(r.provider)} · {esc(r.deadline)}</div>
                            </div>
                            <span style="font-weight:700;color:#6D28D9;font-size:0.84rem;white-space:nowrap;">
                                {esc(fmt_money(r.amount))}
                            </span>
                        </div>
                        """
                    )
                render_html("".join(items))


# -----------------------------------------------------------------------------
# Page 5: Submit Application Form
# -----------------------------------------------------------------------------

def show_submit_application_page() -> None:
    """Dedicated SaaS form page for submitting student applications."""
    render_page_header(
        "Submit Application",
        "Record a student scholarship application. Duplicate submissions for the same scholarship and USN are automatically blocked.",
    )

    if st.session_state.get("last_app_feedback"):
        ok, msg = st.session_state["last_app_feedback"]
        if ok:
            st.success(msg)
        else:
            st.error(msg)
        st.session_state["last_app_feedback"] = None

    scholarships_df = get_scholarships(sort_by="name_asc")
    if scholarships_df.empty:
        st.warning("No scholarships are available yet. Please add a scholarship first before submitting an application.")
        if st.button("Go to Add Scholarship", type="primary", icon=":material/add_circle:"):
            navigate_to("Add Scholarship")
            st.rerun()
        return

    scholarship_map = {
        f"#{r.scholarship_id} — {r.name} ({r.provider})": r._asdict()
        for r in scholarships_df.itertuples(index=False)
    }
    labels = list(scholarship_map.keys())

    # Apply preselection if user clicked "Apply for This Scholarship" from details dialog
    preselected_id = st.session_state.get("preselected_scholarship_id")
    default_idx = 0
    if preselected_id is not None:
        for i, lbl in enumerate(labels):
            if int(scholarship_map[lbl]["scholarship_id"]) == int(preselected_id):
                default_idx = i
                break
        st.session_state["preselected_scholarship_id"] = None

    ver = st.session_state["app_form_ver"]

    form_col, side_col = st.columns([1.8, 1])

    with form_col:
        with st.container(border=True):
            st.markdown('<div class="section-title">Student Application Form</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="section-subtitle">Select the scholarship and complete all required student details below.</div>',
                unsafe_allow_html=True,
            )

            selected_label = st.selectbox(
                "Select Scholarship *",
                options=labels,
                index=default_idx,
                key=f"app_sch_select_{ver}",
            )
            chosen = scholarship_map[selected_label]
            due_label, due_fg, due_bg = deadline_meta(str(chosen["deadline"]))

            render_html(
                f"""
                <div class="info-strip">
                    <div><b>Provider:</b> {esc(chosen['provider'])}</div>
                    <div><b>Amount:</b> <span style="color:#6D28D9;font-weight:700;">{esc(fmt_money(chosen['amount'], 2))}</span></div>
                    <div><b>Deadline:</b> {esc(chosen['deadline'])} <span class="deadline-pill" style="background:{due_bg};color:{due_fg};margin-left:4px;">{esc(due_label)}</span></div>
                </div>
                """
            )

            with st.form(f"submit_application_form_v{ver}"):
                c1, c2 = st.columns(2)
                with c1:
                    student_name = st.text_input(
                        "Student Name *",
                        placeholder="e.g., Asha Rao",
                        key=f"app_student_{ver}",
                    )
                with c2:
                    usn = st.text_input(
                        "USN (University Seat Number) *",
                        placeholder="e.g., 1RV22CS001",
                        help="USN is normalized to uppercase to prevent duplicates.",
                        key=f"app_usn_{ver}",
                    )

                c3, c4 = st.columns(2)
                with c3:
                    applied_date = st.date_input(
                        "Applied Date *",
                        value=date.today(),
                        key=f"app_date_{ver}",
                    )
                with c4:
                    status = st.selectbox(
                        "Initial Status *",
                        options=STATUS_OPTIONS,
                        index=0,
                        key=f"app_status_{ver}",
                    )

                remarks = st.text_area(
                    "Remarks (Optional)",
                    placeholder="e.g., Marks cards, bonafide letter, and income certificate verified.",
                    height=100,
                    key=f"app_remarks_{ver}",
                )

                b1, b2, _ = st.columns([1.95, 1.45, 0.6])
                with b1:
                    submitted = st.form_submit_button(
                        "Submit Application",
                        type="primary",
                        icon=":material/check_circle:",
                        width="stretch",
                    )
                with b2:
                    reset_clicked = st.form_submit_button(
                        "Reset Form",
                        type="secondary",
                        icon=":material/restart_alt:",
                        width="stretch",
                    )

                if reset_clicked:
                    st.session_state["app_form_ver"] += 1
                    st.rerun()

                if submitted:
                    ok, msg = add_application(
                        scholarship_id=int(chosen["scholarship_id"]),
                        student_name=student_name,
                        usn=usn,
                        applied_date=applied_date,
                        status=status,
                        remarks=remarks,
                    )
                    if ok:
                        st.session_state["last_app_feedback"] = (True, msg)
                        st.session_state["app_form_ver"] += 1
                        st.rerun()
                    else:
                        st.error(msg)

    with side_col:
        with st.container(border=True):
            st.markdown('<div class="section-title">Eligibility Snapshot</div>', unsafe_allow_html=True)
            st.write(str(chosen["eligibility"]))
            st.caption(f"Current applicants for this scholarship: **{int(chosen['applicant_count'])}**")

        st.write("")
        with st.container(border=True):
            st.markdown('<div class="section-title">Duplicate Protection</div>', unsafe_allow_html=True)
            st.markdown(
                """
                - Every **USN + Scholarship** pair must be unique.
                - Matching is **case-insensitive** (`1rv22cs001` = `1RV22CS001`).
                - Enforced in both Python and SQLite (`UNIQUE` constraint).
                """
            )


# -----------------------------------------------------------------------------
# Page 6: Analytics
# -----------------------------------------------------------------------------

def show_analytics_page() -> None:
    """Interactive Plotly analytics suite for scholarships and applications."""
    render_page_header(
        "Analytics & Insights",
        "Explore interactive visualizations of application performance, scholarship distribution, and financial aid impact.",
    )

    scholarships_df = get_scholarships()
    applications_df = get_applications()

    if scholarships_df.empty and applications_df.empty:
        render_empty_state(
            "📈",
            "No analytics data yet",
            "Add scholarships and submit student applications to generate interactive charts and financial insights.",
        )
        return

    total_aid = float(scholarships_df["amount"].sum()) if not scholarships_df.empty else 0.0
    avg_award = float(scholarships_df["amount"].mean()) if not scholarships_df.empty else 0.0
    total_apps = len(applications_df)
    approved_apps = int((applications_df["status"] == "Approved").sum()) if total_apps else 0
    approved_aid = (
        float(applications_df.loc[applications_df["status"] == "Approved", "scholarship_amount"].sum())
        if total_apps
        else 0.0
    )
    approval_rate = (approved_apps / total_apps * 100) if total_apps else 0.0

    render_kpi_cards(
        [
            {
                "label": "Total Financial Aid Pool",
                "value": fmt_money(total_aid),
                "sub": "Across all listed scholarships",
                "icon": "🏦",
                "icon_bg": "#EFF6FF",
                "icon_fg": "#1E3A8A",
                "accent": "linear-gradient(90deg, #1E3A8A, #3B82F6)",
            },
            {
                "label": "Approved Aid Awarded",
                "value": fmt_money(approved_aid),
                "sub": f"From {approved_apps} approved application(s)",
                "icon": "💎",
                "icon_bg": "#ECFDF5",
                "icon_fg": "#047857",
                "accent": "linear-gradient(90deg, #10B981, #34D399)",
            },
            {
                "label": "Average Award Size",
                "value": fmt_money(avg_award),
                "sub": f"Across {len(scholarships_df)} program(s)",
                "icon": "📊",
                "icon_bg": "#F5F3FF",
                "icon_fg": "#6D28D9",
                "accent": "linear-gradient(90deg, #6D28D9, #A78BFA)",
            },
            {
                "label": "Approval Rate",
                "value": f"{approval_rate:.1f}%",
                "sub": f"{approved_apps} of {total_apps} applications",
                "icon": "📈",
                "icon_bg": "#EEF2FF",
                "icon_fg": "#4338CA",
                "accent": "linear-gradient(90deg, #0F172A, #6D28D9)",
            },
        ],
        grid_class="kpi-grid-4",
    )

    # Row 1: Total applications by status + Scholarship distribution
    r1c1, r1c2 = st.columns(2)

    with r1c1:
        with st.container(border=True):
            st.markdown('<div class="section-title">Total Applications by Status</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Count of submissions in every review stage</div>', unsafe_allow_html=True)
            if applications_df.empty:
                st.caption("No applications submitted yet.")
            else:
                status_df = (
                    applications_df["status"]
                    .value_counts()
                    .reindex(STATUS_OPTIONS, fill_value=0)
                    .reset_index()
                )
                status_df.columns = ["Status", "Applications"]
                fig1 = px.bar(
                    status_df,
                    x="Status",
                    y="Applications",
                    color="Status",
                    color_discrete_map=STATUS_COLORS,
                    text="Applications",
                )
                fig1.update_traces(
                    textposition="outside",
                    marker_line_width=0,
                    hovertemplate="<b>%{x}</b><br>Count: %{y}<extra></extra>",
                )
                fig1.update_layout(showlegend=False, yaxis=dict(dtick=1))
                style_plotly_fig(fig1, height=330)
                st.plotly_chart(fig1, width="stretch")

    with r1c2:
        with st.container(border=True):
            st.markdown('<div class="section-title">Scholarship Distribution by Provider</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Share of total funding pool contributed by each provider</div>', unsafe_allow_html=True)
            if scholarships_df.empty:
                st.caption("No scholarships added yet.")
            else:
                provider_df = (
                    scholarships_df.groupby("provider", as_index=False)
                    .agg(total_amount=("amount", "sum"), count=("scholarship_id", "count"))
                    .sort_values("total_amount", ascending=False)
                )
                fig2 = px.pie(
                    provider_df,
                    values="total_amount",
                    names="provider",
                    hole=0.52,
                    color_discrete_sequence=CHART_PALETTE,
                    custom_data=["count"],
                )
                fig2.update_traces(
                    textposition="inside",
                    textinfo="percent",
                    marker=dict(line=dict(color="#FFFFFF", width=2)),
                    hovertemplate="<b>%{label}</b><br>Aid: " + get_currency() + "%{value:,.0f}<br>Scholarships: %{customdata[0]}<extra></extra>",
                )
                style_plotly_fig(fig2, height=330)
                st.plotly_chart(fig2, width="stretch")

    st.write("")

    # Row 2: Approved vs Pending + Total Scholarship Financial Aid
    r2c1, r2c2 = st.columns(2)

    with r2c1:
        with st.container(border=True):
            st.markdown('<div class="section-title">Approved vs Pending Applications</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Side-by-side comparison per scholarship</div>', unsafe_allow_html=True)
            if applications_df.empty:
                st.caption("No applications submitted yet.")
            else:
                subset = applications_df[applications_df["status"].isin(["Approved", "Pending"])]
                if subset.empty:
                    st.info("No Approved or Pending applications recorded yet.")
                else:
                    comp_df = (
                        subset.groupby(["scholarship_name", "status"], as_index=False)
                        .size()
                        .rename(columns={"size": "Count"})
                    )
                    comp_df["short_name"] = comp_df["scholarship_name"].apply(
                        lambda x: x if len(x) <= 18 else x[:15] + "..."
                    )
                    fig3 = px.bar(
                        comp_df,
                        x="short_name",
                        y="Count",
                        color="status",
                        barmode="group",
                        color_discrete_map={"Approved": "#10B981", "Pending": "#F97316"},
                        labels={"short_name": "Scholarship", "status": "Status"},
                        custom_data=["scholarship_name"],
                    )
                    fig3.update_traces(
                        hovertemplate="<b>%{customdata[0]}</b><br>Count: %{y}<extra></extra>"
                    )
                    fig3.update_layout(yaxis=dict(dtick=1))
                    style_plotly_fig(fig3, height=330)
                    st.plotly_chart(fig3, width="stretch")

    with r2c2:
        with st.container(border=True):
            st.markdown('<div class="section-title">Total Scholarship Financial Aid</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Funding pool available across each scholarship program</div>', unsafe_allow_html=True)
            if scholarships_df.empty:
                st.caption("No scholarships added yet.")
            else:
                aid_df = scholarships_df.sort_values("amount", ascending=True).copy()
                aid_df["short_name"] = aid_df["name"].apply(lambda x: x if len(x) <= 24 else x[:21] + "...")
                fig4 = px.bar(
                    aid_df,
                    x="amount",
                    y="short_name",
                    orientation="h",
                    color="amount",
                    color_continuous_scale=["#3B82F6", "#1E3A8A", "#6D28D9"],
                    labels={"amount": f"Amount ({get_currency()})", "short_name": ""},
                    custom_data=["name", "provider"],
                )
                fig4.update_traces(
                    hovertemplate="<b>%{customdata[0]}</b><br>Provider: %{customdata[1]}<br>Aid: "
                    + get_currency()
                    + "%{x:,.0f}<extra></extra>"
                )
                fig4.update_layout(coloraxis_showscale=False)
                style_plotly_fig(fig4, height=330)
                st.plotly_chart(fig4, width="stretch")

    st.write("")

    # Summary Breakdown Table
    if not scholarships_df.empty:
        with st.container(border=True):
            st.markdown('<div class="section-title">Scholarship Performance Summary</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Detailed financial and application overview per program</div>', unsafe_allow_html=True)

            summary = scholarships_df[["scholarship_id", "name", "provider", "amount", "deadline", "applicant_count"]].copy()
            if not applications_df.empty:
                approved_map = (
                    applications_df[applications_df["status"] == "Approved"]
                    .groupby("scholarship_id")
                    .size()
                    .to_dict()
                )
                pending_map = (
                    applications_df[applications_df["status"] == "Pending"]
                    .groupby("scholarship_id")
                    .size()
                    .to_dict()
                )
            else:
                approved_map, pending_map = {}, {}

            summary["Approved"] = summary["scholarship_id"].map(approved_map).fillna(0).astype(int)
            summary["Pending"] = summary["scholarship_id"].map(pending_map).fillna(0).astype(int)
            summary["Approved Aid"] = (summary["Approved"] * summary["amount"]).apply(fmt_money)
            summary["amount"] = summary["amount"].apply(fmt_money)

            summary = summary.rename(
                columns={
                    "scholarship_id": "ID",
                    "name": "Scholarship",
                    "provider": "Provider",
                    "amount": "Award Amount",
                    "deadline": "Deadline",
                    "applicant_count": "Total Applicants",
                }
            )
            st.dataframe(summary, width="stretch", hide_index=True)


# -----------------------------------------------------------------------------
# Page 7: Settings
# -----------------------------------------------------------------------------

def show_settings_page() -> None:
    """Display preferences, database health info, and read-only CSV exports."""
    render_page_header(
        "Settings & System Status",
        "Customize display preferences, export your records as CSV, and inspect SQLite database health.",
    )

    col1, col2 = st.columns([1.1, 1.1])

    with col1:
        with st.container(border=True):
            st.markdown('<div class="section-title">Display Preferences</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Customize how currency and catalog listings appear during this session.</div>', unsafe_allow_html=True)

            currency_keys = list(CURRENCY_OPTIONS.keys())
            current_curr = st.session_state.get("currency_label", currency_keys[0])
            selected_curr = st.selectbox(
                "Currency Symbol",
                options=currency_keys,
                index=currency_keys.index(current_curr) if current_curr in currency_keys else 0,
            )
            if selected_curr != current_curr:
                st.session_state["currency_label"] = selected_curr
                st.success(f"Currency updated to {selected_curr}.")
                st.rerun()

            default_view = st.radio(
                "Default Scholarships View",
                options=["Cards", "Table"],
                horizontal=True,
                index=0 if st.session_state.get("default_scholarship_view", "Cards") == "Cards" else 1,
            )
            if default_view != st.session_state.get("default_scholarship_view"):
                st.session_state["default_scholarship_view"] = default_view
                st.success(f"Default Scholarships view set to **{default_view}**.")

        st.write("")
        with st.container(border=True):
            st.markdown('<div class="section-title">Export Data (CSV)</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Download read-only backups of your scholarships and student applications.</div>', unsafe_allow_html=True)

            sch_csv = get_scholarships().to_csv(index=False).encode("utf-8")
            app_csv = get_applications().to_csv(index=False).encode("utf-8")

            d1, d2 = st.columns(2)
            with d1:
                st.download_button(
                    "Export Scholarships",
                    data=sch_csv,
                    file_name="scholarships_export.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    width="stretch",
                )
            with d2:
                st.download_button(
                    "Export Applications",
                    data=app_csv,
                    file_name="applications_export.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    width="stretch",
                )

    with col2:
        diag = get_db_diagnostics()
        with st.container(border=True):
            st.markdown('<div class="section-title">Database Health & Diagnostics</div>', unsafe_allow_html=True)
            st.markdown('<div class="section-subtitle">Read-only inspection of the connected SQLite database.</div>', unsafe_allow_html=True)

            m1, m2 = st.columns(2)
            m1.metric("Scholarships Rows", diag["scholarships_count"])
            m2.metric("Applications Rows", diag["applications_count"])

            m3, m4 = st.columns(2)
            m3.metric("Database Size", f"{diag['size_kb']:.1f} KB")
            m4.metric("SQLite Version", str(diag["sqlite_version"]))

            st.caption(f"**Foreign Keys Enforced:** `{'Enabled' if diag['foreign_keys'] else 'Disabled'}`")
            st.caption(f"**File Path:** `{diag['path']}`")

        st.write("")
        with st.container(border=True):
            st.markdown('<div class="section-title">Table Schema Inspector</div>', unsafe_allow_html=True)
            for tbl_name, tbl_sql in diag["schemas"]:
                with st.expander(f"Table: {tbl_name}"):
                    st.code(tbl_sql, language="sql")


# -----------------------------------------------------------------------------
# Main Entry Point
# -----------------------------------------------------------------------------

def main() -> None:
    st.set_page_config(
        page_title="Scholarship Application Tracker",
        page_icon="🎓",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    init_db()
    init_session_state()
    inject_styles()

    page = render_sidebar()

    if page == "Dashboard":
        show_dashboard()
    elif page == "Scholarships":
        show_scholarships_page()
    elif page == "Applications":
        show_applications_page()
    elif page == "Add Scholarship":
        show_add_scholarship_page()
    elif page == "Submit Application":
        show_submit_application_page()
    elif page == "Analytics":
        show_analytics_page()
    elif page == "Settings":
        show_settings_page()
    else:
        show_dashboard()


if __name__ == "__main__":
    main()
