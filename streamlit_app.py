import os
import json
import time
import re
import uuid
import base64
import html
import zipfile
import xml.etree.ElementTree as ET
from io import BytesIO
from urllib import error, request
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional, Literal
from pydantic import BaseModel, Field

# Setup pathing
import sys
APP_ROOT = os.path.abspath(os.path.dirname(__file__))
SRC_ROOT = os.path.join(APP_ROOT, "src")
load_dotenv(Path(APP_ROOT) / ".env")
if SRC_ROOT not in sys.path:
    sys.path.insert(0, SRC_ROOT)
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

REPORTS_DIR = Path(APP_ROOT) / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def reset_ai_eval_import_cache() -> None:
    import importlib

    importlib.invalidate_caches()
    for module_name in list(sys.modules):
        if module_name == "ai_eval" or module_name.startswith("ai_eval."):
            sys.modules.pop(module_name, None)


def create_ai_evaluator():
    reset_ai_eval_import_cache()
    from ai_eval.core.evaluator import AIEvaluator

    return AIEvaluator()


def get_llm_provider():
    reset_ai_eval_import_cache()
    from ai_eval.utils.llm import LLMProvider

    return LLMProvider()


def load_evaluation_dataset():
    reset_ai_eval_import_cache()
    from ai_eval.data.loader import load_evaluation_data

    return load_evaluation_data()


def run_live_prototype_evaluation(base_url: str, member_name: Optional[str] = None):
    reset_ai_eval_import_cache()
    sys.modules.pop("evaluate_submission", None)
    from evaluate_submission import run_live_evaluation

    return run_live_evaluation(base_url, member_name=member_name)


def show_optional_evaluator_error(exc: Exception) -> None:
    message = str(exc)
    if "API keys not working" in message:
        st.error("API keys not working. Please change or add new API keys.")
        st.caption(message)
        return

    st.error(
        "The optional AI evaluation module could not load in this environment. "
        "The submission and judge portal pages are still available."
    )
    st.caption(f"Evaluator error: {type(exc).__name__}: {exc}")

# Streamlit Page Configuration
st.set_page_config(
    page_title="PIH AI Evaluation Dashboard",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling (Rich Aesthetics)
st.markdown("""
<style>
    /* Dark glassmorphism card styling */
    .metric-card {
        background: rgba(30, 41, 59, 0.45);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 12px;
        padding: 20px;
        margin-bottom: 15px;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
        transition: transform 0.2s ease-in-out;
    }
    .metric-card:hover {
        transform: translateY(-2px);
        border-color: rgba(20, 184, 166, 0.5);
    }
    .metric-title {
        color: #94a3b8;
        font-size: 0.85rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        margin-bottom: 8px;
    }
    .metric-value {
        color: #f8fafc;
        font-size: 2.2rem;
        font-weight: 700;
        line-height: 1.1;
    }
    .metric-delta {
        font-size: 0.85rem;
        margin-top: 6px;
        font-weight: 500;
    }
    .delta-positive { color: #10b981; }
    .delta-negative { color: #f43f5e; }
    
    /* Title layout */
    .main-title {
        font-family: 'Outfit', 'Inter', sans-serif;
        background: linear-gradient(135deg, #14b8a6 0%, #3b82f6 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-size: 2.8rem;
        font-weight: 800;
        margin-bottom: 5px;
    }
    .sub-title {
        color: #64748b;
        font-size: 1.1rem;
        margin-bottom: 30px;
    }
    
    /* Section dividers */
    .section-header {
        font-size: 1.4rem;
        font-weight: 600;
        color: #f1f5f9;
        margin-top: 25px;
        margin-bottom: 15px;
        border-left: 4px solid #14b8a6;
        padding-left: 10px;
    }
    
    /* Claim matching styling */
    .claim-box {
        padding: 12px;
        border-radius: 8px;
        margin-bottom: 10px;
        font-size: 0.95rem;
    }
    .claim-supported {
        background-color: rgba(16, 185, 129, 0.1);
        border: 1px solid rgba(16, 185, 129, 0.3);
        color: #a7f3d0;
    }
    .claim-unsupported {
        background-color: rgba(244, 63, 94, 0.1);
        border: 1px solid rgba(244, 63, 94, 0.3);
        color: #fecdd3;
    }

    /* Judge review status badges */
    .review-status-badge {
        display: inline-flex;
        align-items: center;
        border-radius: 999px;
        padding: 6px 12px;
        font-size: 0.82rem;
        font-weight: 700;
        margin-bottom: 10px;
        border: 1px solid transparent;
    }
    .review-status-reviewed {
        background-color: rgba(16, 185, 129, 0.14);
        border-color: rgba(16, 185, 129, 0.42);
        color: #a7f3d0;
    }
    .review-status-pending {
        background-color: rgba(245, 158, 11, 0.14);
        border-color: rgba(245, 158, 11, 0.46);
        color: #fde68a;
    }

</style>
""", unsafe_allow_html=True)

# Helper function to load reports from filesystem
def hide_public_submission_sidebar() -> None:
    st.markdown(
        """
        <style>
            [data-testid="stSidebar"] {
                display: none;
            }
            [data-testid="collapsedControl"] {
                display: none;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def load_all_reports() -> List[Dict[str, Any]]:
    reports = []
    if REPORTS_DIR.exists():
        for file in REPORTS_DIR.glob("*.json"):
            try:
                with open(file, "r") as f:
                    r = json.load(f)
                    # Check if standard keys are present
                    if "overall_score" in r:
                        reports.append(r)
            except Exception:
                pass
    # Sort by timestamp
    reports.sort(key=lambda x: x.get("timestamp", ""))
    return reports


def get_secret(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name)
        if value:
            return str(value)
    except Exception:
        pass
    return os.getenv(name, default)


PORTAL_PASSWORD = get_secret("JUDGE_PORTAL_PASSWORD", "123")
COMPANY_DOMAIN = "blend360.com"
ADMIN_JUDGE_EMAIL = "saisrisatya.padala@blend360.com"
JUDGE_CREDENTIALS_FILE = Path(APP_ROOT) / "judge_credentials.json"


def load_judge_credentials() -> Dict[str, str]:
    """Return a map of lowercased judge email -> password.

    Judges are loaded from Databricks ``judges`` table.
    They are created and managed by the admin through the Admin Dashboard.
    """
    credentials: Dict[str, str] = {}

    if not db_configured():
        local = st.session_state.get("local_judges", [])
        for judge in local:
            email = str(judge.get("judge_email", "")).strip().lower()
            pwd = str(judge.get("password", ""))
            if email and pwd:
                credentials[email] = pwd
        return credentials

    try:
        result = _fetch_judges_df()
        if result is not None and not result.empty:
            for _, row in result.iterrows():
                email = str(row["judge_email"]).strip().lower()
                pwd = str(row["password"])
                if email and pwd:
                    credentials[email] = pwd
    except Exception:
        pass

    return credentials


@st.cache_data(ttl=60, show_spinner=False)
def _fetch_judges_df() -> Optional[pd.DataFrame]:
    """Cached read of the judges table (cleared when admin adds/removes a judge)."""
    return run_db_query(
        f"SELECT judge_email, password FROM {DB_PREFIX}.judges", fetch=True
    )


def load_admin_credentials() -> Dict[str, str]:
    """Return a map of lowercased admin email -> password.

    Admin credentials are loaded from JUDGE_CREDENTIALS env var (legacy name).
    Admins can manage judges and assign projects through the Admin Dashboard.
    """
    credentials: Dict[str, str] = {}

    env_raw = get_secret("JUDGE_CREDENTIALS").strip()
    if env_raw:
        try:
            data = json.loads(env_raw)
            if isinstance(data, dict):
                for email, pwd in data.items():
                    if email and pwd is not None:
                        credentials[str(email).strip().lower()] = str(pwd)
        except Exception:
            pass

    return credentials
DB_CATALOG = get_secret("DATABRICKS_CATALOG", "sandbox")
DB_SCHEMA = get_secret("DATABRICKS_SCHEMA", "ai_eval_judge_portal")
MAX_SCREENSHOTS = 5
MAX_JSON_CHARS = 100_000
MAX_TEXT_CHARS = 5_000
DATABRICKS_PARAMETER_LIMIT_CHARS = 1_048_576
SUBMISSION_PARAMETER_LIMIT_CHARS = 900_000
MAX_COMBINED_UPLOAD_BYTES = 600 * 1024
MAX_SINGLE_SCREENSHOT_BYTES = 150 * 1024
MAX_SCREENSHOT_BYTES = MAX_COMBINED_UPLOAD_BYTES
MAX_SALES_BRIEF_BYTES = 450 * 1024


def safe_identifier(value: str, default: str) -> str:
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value or ""):
        return value
    return default


DB_CATALOG = safe_identifier(DB_CATALOG, "sandbox")
DB_SCHEMA = safe_identifier(DB_SCHEMA, "ai_eval_judge_portal")
DB_PREFIX = f"{DB_CATALOG}.{DB_SCHEMA}"
JUDGE_READY_QUESTIONS_PATH = Path(APP_ROOT) / "docs" / "judge_ready_evaluation_questions.md"
PIH_HACKATHON_DOC_PATH = Path(APP_ROOT) / "docs" / "pih_hackathon_design_qa_extracted.md"

PIH_SCORE_LEVEL_NAMES = {1: "Underachieving", 2: "Average", 3: "Proficient", 4: "Exceptional"}

PIH_SCORE_FIELDS = [
    {
        "storage_key": "accuracy",
        "display": "Creativity, insight & relevance",
        "short": "Creativity",
        "help": "1: loosely tied to the project-knowledge problem. 2: straightforward but familiar. 3: clear solution with useful creative features. 4: highly original, thoughtful, and grounded in real user need.",
        "levels": {
            1: "Idea is basic, unclear, or only loosely tied to the project-knowledge problem.",
            2: "Addresses the problem in a straightforward way, but the approach feels familiar or limited in originality.",
            3: "Clearly solves the problem and adds creative features, workflows, or use cases that improve it.",
            4: "Solves it in a highly original, thoughtful way. Shows deep insight into the real user need and stands out from typical approaches.",
        },
    },
    {
        "storage_key": "completeness",
        "display": "Answering from existing materials",
        "short": "Grounded answers",
        "help": "1: answers absent, wrong, or ungrounded. 2: some answers but weak coverage or sourcing. 3: reliable answers grounded in files with visible sources. 4: accurate held-out answers and works beyond the test phrasing.",
        "levels": {
            1: "Little or no working retrieval; test-set answers are absent, wrong, or ungrounded.",
            2: "Answers some of the test set from the files, but coverage is thin and grounding to sources is weak or unclear.",
            3: "Reliably answers a range of the test set, grounded in the provided materials, with visible sourcing.",
            4: "Answers the held-out test set accurately and grounded, and clearly works beyond it — handling questions, phrasings, or materials it was never shown, rather than fitting to the test set.",
        },
    },
    {
        "storage_key": "presentation",
        "display": "Gap-flagging & knowledge capture",
        "short": "Gap capture",
        "help": "1: gaps are not handled. 2: gaps are flagged but guidance or persistence is weak. 3: flags gaps, suggests who/how to close them, and captures answers. 4: smooth flag-guide-capture-persist loop.",
        "levels": {
            1: "No handling of unanswerable questions; gaps go unflagged and nothing is captured.",
            2: "Flags some gaps, but guidance is generic and captured info doesn't reliably persist.",
            3: "Flags gaps, suggests how to close them (e.g. names the lead), and captures answers that persist to future sessions.",
            4: "A smooth flag → guide → capture → persist loop that demonstrably enriches the system, with thoughtful UX around who to ask and how info re-enters.",
        },
    },
    {
        "storage_key": "business_impact",
        "display": "Usable experience (MVP)",
        "short": "Usability",
        "help": "1: mostly concept; hard to use. 2: works but rough. 3: usable core workflow in chat, Cowork, agent, skill, or UI. 4: smooth, complete end-to-end experience.",
        "levels": {
            1: "More concept than product; a user would struggle to understand or use it.",
            2: "Works in a limited way, but the experience is rough or needs the team to explain it.",
            3: "Usable and demonstrates the core experience clearly; a user can complete the main workflow (chat, Cowork, or UI).",
            4: "Feels like a complete, usable product or way of working — intuitive and smooth end-to-end, whatever the interface.",
        },
    },
    {
        "storage_key": "technical_quality",
        "display": "Impact & potential",
        "short": "Impact",
        "help": "1: limited practical value. 2: some potential but unclear audience or scale. 3: clear real-world value. 4: strong path to a scalable Blend tool.",
        "levels": {
            1: "Limited practical value or unclear future use; hard to expand or apply at Blend.",
            2: "Some useful potential, but audience, scale, or real-world application aren't fully developed.",
            3: "Clear real-world value; could grow into a more complete tool with more time or resources.",
            4: "Strong potential to become a real, scalable Blend tool — important need, clear audience, realistic path to adoption.",
        },
    },
]
PIH_SCORE_MAX = len(PIH_SCORE_FIELDS) * 4


def is_company_email(email: str) -> bool:
    return email.strip().lower().endswith(f"@{COMPANY_DOMAIN}")


def is_admin_email(email: str) -> bool:
    """Check if email is registered as an admin (from JUDGE_CREDENTIALS env var)."""
    if not db_configured() and email.strip().lower() == ADMIN_JUDGE_EMAIL.lower():
        return True  # demo: the admin entry works even when no secrets are set (e.g. Streamlit Cloud)
    admin_creds = load_admin_credentials()
    return email.strip().lower() in admin_creds


def is_email(value: str) -> bool:
    if not value:
        return True
    return re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value.strip()) is not None


def is_url(value: str) -> bool:
    if not value:
        return True
    return re.fullmatch(r"https?://[^\s]+", value.strip(), flags=re.IGNORECASE) is not None


def format_file_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{size_bytes / 1024:.0f} KB"


def uploaded_file_size(uploaded_file: Any) -> int:
    if uploaded_file is None:
        return 0
    size = getattr(uploaded_file, "size", None)
    if isinstance(size, int):
        return size
    return len(uploaded_file.getvalue())


def total_uploaded_file_size(screenshot_files: Any, sales_brief_file: Any) -> int:
    return sum(uploaded_file_size(file) for file in screenshot_files or []) + uploaded_file_size(sales_brief_file)


def combine_description_with_source_link(description: str, source_code_url: str) -> str:
    description = (description or "").strip()
    source_code_url = (source_code_url or "").strip()
    if not source_code_url:
        return description
    parts = [part for part in [description, f"Source code URL: {source_code_url}"] if part]
    return "\n\n".join(parts)


def db_configured() -> bool:
    return all(
        [
            get_secret("DATABRICKS_SERVER_HOSTNAME"),
            get_secret("DATABRICKS_HTTP_PATH"),
            get_secret("DATABRICKS_TOKEN"),
        ]
    )


def databricks_host_url() -> str:
    hostname = get_secret("DATABRICKS_SERVER_HOSTNAME").strip()
    if not hostname:
        return ""
    if not re.match(r"^https?://", hostname, flags=re.IGNORECASE):
        hostname = f"https://{hostname}"
    return hostname.rstrip("/")


def databricks_warehouse_id() -> str:
    configured_id = get_secret("DATABRICKS_WAREHOUSE_ID").strip()
    if configured_id:
        return configured_id

    match = re.search(r"/warehouses/([^/?#]+)", get_secret("DATABRICKS_HTTP_PATH"))
    return match.group(1) if match else ""


def warehouse_http_path_from_id(warehouse_id: str) -> str:
    return f"/sql/1.0/warehouses/{warehouse_id.strip()}" if warehouse_id.strip() else ""


def backup_databricks_warehouse_id() -> str:
    return (
        get_secret("DATABRICKS_BACKUP_WAREHOUSE_ID").strip()
        or get_secret("DATABRICKS_FALLBACK_WAREHOUSE_ID").strip()
    )


def backup_databricks_http_path() -> str:
    configured_path = (
        get_secret("DATABRICKS_BACKUP_HTTP_PATH").strip()
        or get_secret("DATABRICKS_FALLBACK_HTTP_PATH").strip()
    )
    if configured_path:
        return configured_path
    return warehouse_http_path_from_id(backup_databricks_warehouse_id())


def databricks_warehouse_targets() -> List[Dict[str, str]]:
    backup_path = backup_databricks_http_path()
    backup_id = backup_databricks_warehouse_id()
    if backup_path and not backup_id:
        match = re.search(r"/warehouses/([^/?#]+)", backup_path)
        backup_id = match.group(1) if match else ""

    targets = [
        {
            "role": "Primary",
            "name": "forPIH_Hackathon",
            "warehouse_id": databricks_warehouse_id(),
            "http_path": get_secret("DATABRICKS_HTTP_PATH").strip(),
        }
    ]
    if backup_path and backup_path != targets[0]["http_path"]:
        targets.append(
            {
                "role": "Backup",
                "name": "Starter Warehouse",
                "warehouse_id": backup_id,
                "http_path": backup_path,
            }
        )
    return [target for target in targets if target["http_path"] and target["warehouse_id"]]


def databricks_query_warehouse_targets() -> List[Dict[str, str]]:
    targets = databricks_warehouse_targets()
    if len(targets) < 2:
        return targets

    primary = targets[0]
    try:
        primary_status = load_warehouse_status(primary["warehouse_id"])
        primary_state = str(primary_status.get("state", "")).upper()
    except Exception:
        return targets

    if primary_state == "RUNNING":
        return targets
    return targets[1:] + [primary]


def warehouse_api_configured() -> bool:
    return all(
        [
            databricks_host_url(),
            get_secret("DATABRICKS_TOKEN"),
            databricks_warehouse_id(),
        ]
    )


def run_databricks_api(
    path: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not warehouse_api_configured():
        raise RuntimeError("Databricks warehouse API configuration is incomplete.")

    body = None if payload is None else json.dumps(payload).encode("utf-8")
    api_request = request.Request(
        f"{databricks_host_url()}{path}",
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {get_secret('DATABRICKS_TOKEN')}",
            "Content-Type": "application/json",
        },
    )

    try:
        with request.urlopen(api_request, timeout=20) as response:
            response_body = response.read().decode("utf-8")
    except error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Databricks API returned {exc.code}: {details or exc.reason}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"Could not reach Databricks API: {exc.reason}") from exc

    return json.loads(response_body) if response_body else {}


@st.cache_data(ttl=20)
def load_warehouse_status(warehouse_id: str = "") -> Dict[str, Any]:
    warehouse_id = warehouse_id or databricks_warehouse_id()
    if not warehouse_id:
        raise RuntimeError("No Databricks warehouse id was found.")
    return run_databricks_api(f"/api/2.0/sql/warehouses/{warehouse_id}")


def start_warehouse(warehouse_id: str = "") -> None:
    warehouse_id = warehouse_id or databricks_warehouse_id()
    if not warehouse_id:
        raise RuntimeError("No Databricks warehouse id was found.")
    run_databricks_api(f"/api/2.0/sql/warehouses/{warehouse_id}/start", method="POST", payload={})
    load_warehouse_status.clear()


def render_starter_warehouse_sidebar() -> None:
    st.sidebar.markdown("---")
    st.sidebar.markdown("### Starter Warehouse")

    if not warehouse_api_configured():
        st.sidebar.caption("Warehouse status unavailable. Configure `DATABRICKS_WAREHOUSE_ID` or a warehouse `DATABRICKS_HTTP_PATH`.")
        return

    for target in databricks_query_warehouse_targets():
        try:
            warehouse = load_warehouse_status(target["warehouse_id"])
            state = str(warehouse.get("state", "UNKNOWN")).upper()
            name = warehouse.get("name") or target["name"]
            active = state == "RUNNING"
            status_icon = "🟢" if active else "🟡" if state in {"STARTING", "RESIZING"} else "🔴"

            st.sidebar.markdown(f"**{target['role']} - {name}:** {status_icon} {state.title()}")
            if not active and target["role"] == "Primary":
                starting = state in {"STARTING", "RESIZING"}
                if st.sidebar.button(
                    "Start Starter Warehouse",
                    use_container_width=True,
                    disabled=starting,
                ):
                    try:
                        start_warehouse(target["warehouse_id"])
                        st.sidebar.success("Start requested.")
                        st.rerun()
                    except Exception as exc:
                        st.sidebar.error(f"Could not start warehouse: {exc}")
        except Exception as exc:
            st.sidebar.error(f"Could not load {target['role'].lower()} warehouse status: {exc}")

    active_target = st.session_state.get("active_warehouse_role")
    if active_target:
        st.sidebar.caption(f"Last DB connection used: {active_target}")


def render_warehouse_wait_notice() -> None:
    """Show judges a friendly banner + timer while the Databricks SQL warehouse spins up.

    Databricks serverless SQL warehouses go to sleep after ~1 hour of inactivity, and
    take a couple of minutes to wake back up. This surfaces that clearly so judges know
    to wait instead of thinking the portal is broken.
    """
    if not warehouse_api_configured():
        return

    try:
        warehouse = load_warehouse_status()
    except Exception:
        # The sidebar already surfaces detailed connection errors.
        return

    state = str(warehouse.get("state", "UNKNOWN")).upper()
    name = warehouse.get("name") or "database server"
    inactivity_note = (
        "ℹ️ The server automatically goes to sleep after about **1 hour of inactivity** to save cost, "
        "so it may need to start again if the portal was idle for a while."
    )

    if state == "RUNNING":
        st.session_state.pop("warehouse_wait_started_at", None)
        return

    if state in {"STARTING", "RESIZING"}:
        started_at = st.session_state.get("warehouse_wait_started_at")
        if not started_at:
            started_at = time.time()
            st.session_state["warehouse_wait_started_at"] = started_at
        elapsed = max(0, int(time.time() - started_at))

        st.info(
            f"⏳ **The {name} is starting up.** This usually takes **1–3 minutes**. "
            "This page refreshes automatically — please wait and your projects will load shortly.\n\n"
            f"**Waiting: {elapsed // 60}m {elapsed % 60:02d}s**"
        )
        st.progress(min(elapsed / 180.0, 0.99), text="Warming up the database server…")
        st.caption(inactivity_note)

        try:
            from streamlit_autorefresh import st_autorefresh

            st_autorefresh(interval=5000, key="warehouse_starting_autorefresh")
        except Exception:
            if st.button("Check again", key="warehouse_check_again"):
                load_warehouse_status.clear()
                st.rerun()
        st.stop()

    # STOPPED / DELETED / UNKNOWN -> let the judge wake it up.
    st.session_state.pop("warehouse_wait_started_at", None)
    st.warning(
        f"💤 **The {name} is currently asleep.** Click the button below to wake it up — "
        "it takes about **1–3 minutes** to be ready."
    )
    st.caption(inactivity_note)
    if st.button("Start database server", type="primary", key="warehouse_wake_up"):
        try:
            start_warehouse()
            st.session_state["warehouse_wait_started_at"] = time.time()
            st.success("Starting… please wait about 1–3 minutes.")
            st.rerun()
        except Exception as exc:
            st.error(f"Could not start the server: {exc}")
    st.stop()


@st.cache_resource(show_spinner=False)
def _db_connection_holder() -> Dict[str, Any]:
    """Shared holder for one reusable Databricks connection (all sessions)."""
    import threading

    return {"conn": None, "role": "", "lock": threading.Lock()}


def _execute_on_connection(connection, query: str, parameters: Optional[Dict[str, Any]], fetch: bool):
    with connection.cursor() as cursor:
        cursor.execute(query, parameters=parameters or {})
        if not fetch:
            return None
        rows = cursor.fetchall()
        columns = [column[0] for column in cursor.description]
        return pd.DataFrame(rows, columns=columns)


def run_db_query(query: str, parameters: Optional[Dict[str, Any]] = None, fetch: bool = False):
    if not db_configured():
        raise RuntimeError("Databricks secrets are not configured.")
    try:
        from databricks import sql
    except ImportError as exc:
        raise RuntimeError("databricks-sql-connector is not installed.") from exc

    holder = _db_connection_holder()
    with holder["lock"]:
        # Fast path: reuse the already-open connection (skips the 1-3s handshake).
        if holder["conn"] is not None:
            try:
                result = _execute_on_connection(holder["conn"], query, parameters, fetch)
                try:
                    st.session_state["active_warehouse_role"] = holder["role"]
                except Exception:
                    pass
                return result
            except Exception:
                try:
                    holder["conn"].close()
                except Exception:
                    pass
                holder["conn"] = None

        errors = []
        for target in databricks_warehouse_targets():
            try:
                connection = sql.connect(
                    server_hostname=get_secret("DATABRICKS_SERVER_HOSTNAME"),
                    http_path=target["http_path"],
                    access_token=get_secret("DATABRICKS_TOKEN"),
                    socket_timeout=15,
                )
                result = _execute_on_connection(connection, query, parameters, fetch)
                holder["conn"] = connection
                holder["role"] = f"{target['role']} - {target['name']}"
                try:
                    st.session_state["active_warehouse_role"] = holder["role"]
                except Exception:
                    pass
                return result
            except Exception as exc:
                errors.append(f"{target['role']} {target['name']}: {exc}")
                continue

        raise RuntimeError("All configured Databricks warehouses failed. " + " | ".join(errors))


def normalize_text(value: Any) -> str:
    text = "" if value is None else str(value)
    return re.sub(r"\s+", " ", text.strip().lower())


def normalize_submission_team_name(value: Any) -> str:
    text = normalize_text(value)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def dedupe_submissions_by_team(submissions: pd.DataFrame) -> pd.DataFrame:
    if submissions.empty or "project_name" not in submissions.columns:
        return submissions

    df = submissions.copy()
    df["_original_order"] = range(len(df))
    df["_team_key"] = df["project_name"].map(normalize_submission_team_name)
    df["_dedupe_key"] = df["_team_key"]
    missing_team = df["_dedupe_key"].eq("")
    if "submission_id" in df.columns:
        df.loc[missing_team, "_dedupe_key"] = df.loc[missing_team, "submission_id"].astype(str)
    else:
        df.loc[missing_team, "_dedupe_key"] = df.loc[missing_team, "_original_order"].astype(str)

    if "created_at" in df.columns:
        df["_created_sort"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
    else:
        df["_created_sort"] = pd.NaT
    df["_missing_created"] = df["_created_sort"].isna()

    first_rows = (
        df.sort_values(
            ["_dedupe_key", "_missing_created", "_created_sort", "_original_order"],
            kind="stable",
        )
        .drop_duplicates("_dedupe_key", keep="first")["_original_order"]
    )

    return (
        df[df["_original_order"].isin(set(first_rows))]
        .sort_values("_original_order", kind="stable")
        .drop(columns=["_original_order", "_team_key", "_dedupe_key", "_created_sort", "_missing_created"])
        .reset_index(drop=True)
    )


def detect_question_count(submission_json: str) -> int:
    """Detect how many questions were submitted (20 or 30)."""
    try:
        data = json.loads(submission_json) if isinstance(submission_json, str) else submission_json
        answers = data.get("answers", [])
        return len(answers)
    except Exception:
        return 30

def load_correct_answer_key(question_count: int = 30) -> List[Dict[str, Any]]:
    """Load correct answer key from JSON file based on question count."""
    # Disabled: 20-question submissions are non-compliant and receive 0 score
    # if question_count == 20:
    #     json_path = Path(APP_ROOT) / "20_questions.json"
    #     if json_path.exists():
    #         try:
    #             data = json.loads(json_path.read_text(encoding="utf-8"))
    #             return data.get("answers", [])
    #         except Exception:
    #             pass

    # Default to 30 questions (MD file parsing)
    if not JUDGE_READY_QUESTIONS_PATH.exists():
        return []
    content = JUDGE_READY_QUESTIONS_PATH.read_text(encoding="utf-8")
    blocks = re.split(r"(?m)^## Question\s+(\d+)\s*$", content)
    questions = []
    for index in range(1, len(blocks), 2):
        question_number = int(blocks[index])
        body = blocks[index + 1]
        item = {"question_number": question_number}
        for field in ["question", "answer", "question_type", "match_keywords"]:
            match = re.search(
                rf"(?ms)^{field}:\s*\n(.*?)(?=\n(?:file_name|question|answer|answer_source|question_type|match_keywords):|\n## Question|\Z)",
                body,
            )
            item[field] = match.group(1).strip() if match else ""

        source_match = re.search(
            r"(?ms)^answer_source:\s*\n(.*?)(?=\n(?:file_name|question|answer|answer_source|question_type|match_keywords):|\n## Question|\Z)",
            body,
        )
        sources = []
        if source_match:
            sources = [
                line[2:].strip()
                for line in source_match.group(1).splitlines()
                if line.strip().startswith("- ")
            ]
        item["answer_source"] = sources
        item["match_keywords_list"] = [
            keyword.strip()
            for keyword in item.get("match_keywords", "").split(";")
            if keyword.strip()
        ]
        questions.append(item)
    return questions


def correct_answer_key_json() -> str:
    return json.dumps(load_correct_answer_key(), ensure_ascii=False)


def coerce_pih_score(value: Any) -> int:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return 3
    if numeric > 4:
        numeric = numeric / 10.0 * 4.0
    return int(min(4, max(1, round(numeric))))


def pih_total_score(values: Dict[str, Any]) -> float:
    return float(sum(coerce_pih_score(values[field["storage_key"]]) for field in PIH_SCORE_FIELDS))


def render_hackathon_scoring_guide() -> None:
    if st.sidebar.button("Open scoring guide", use_container_width=True):
        st.session_state["show_scorecard_dialog"] = True
    if st.session_state.get("show_scorecard_dialog"):
        render_scorecard_dialog()


def format_judge_scores_for_display(scores_df: pd.DataFrame) -> pd.DataFrame:
    if scores_df.empty:
        return scores_df
    formatted = scores_df.copy()
    score_columns = [field["storage_key"] for field in PIH_SCORE_FIELDS]
    for column in score_columns:
        if column in formatted.columns:
            formatted[column] = formatted[column].apply(coerce_pih_score)
    if all(column in formatted.columns for column in score_columns):
        formatted["total_score"] = formatted[score_columns].sum(axis=1)
    rename_map = {
        "accuracy": "Creativity",
        "completeness": "Grounded Answers",
        "presentation": "Gap Capture",
        "business_impact": "Usability",
        "technical_quality": "Impact",
        "total_score": "Total / 20",
        "judge_email": "Judge",
        "comments": "Comments",
        "updated_at": "Updated",
    }
    return formatted.rename(columns=rename_map)


def render_scorecard_content() -> None:
    st.markdown("**Total:** 20 points. Score each criterion from 1 to 4, then sum all five criteria.")
    scale_cols = st.columns(4)
    scale_cols[0].metric("1", "Underachieving")
    scale_cols[1].metric("2", "Average")
    scale_cols[2].metric("3", "Proficient")
    scale_cols[3].metric("4", "Exceptional")

    for field in PIH_SCORE_FIELDS:
        with st.container(border=True):
            st.markdown(f"#### {field['display']}")
            for level in (1, 2, 3, 4):
                st.markdown(
                    f"**{level} · {PIH_SCORE_LEVEL_NAMES[level]}** — {field['levels'][level]}"
                )

    st.markdown("#### What Judges Should Look For")
    st.write("Grounded answers with the source visible, a quick accuracy tally, and a flag-guide-capture-persist loop for unanswered questions.")
    st.markdown("#### Required Submission Artifacts")
    st.write("Demo video, test-set answers, and one generated project one-pager / sales brief.")
    st.caption("Source: pih_hackathon_design_qa_extracted.md")


@st.dialog("PIH Hackathon Scorecard", width="large")
def render_scorecard_dialog() -> None:
    render_scorecard_content()
    if st.button("Close scoring guide", use_container_width=True):
        st.session_state["show_scorecard_dialog"] = False
        st.rerun()


def find_nested_answer_container(payload: Any) -> Any:
    if isinstance(payload, dict):
        for key in ["answers", "responses", "results", "questions", "items", "data"]:
            if isinstance(payload.get(key), list):
                return payload[key]
        return payload
    return payload


def stringify_answer(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2)
    return str(value)


def parse_submission_payload(submission_json: str) -> Any:
    """Best-effort parse of a submitted payload that may not be clean JSON.

    Participants sometimes submit JSON wrapped in markdown fences, with trailing
    prose, single quotes, or as JSON-lines. We try progressively looser strategies
    so judges can still see the content instead of an empty page.
    Returns a dict/list when possible, otherwise the raw string, or None if empty.
    """
    if not submission_json:
        return None
    text = submission_json.strip()

    # 1. Clean JSON.
    try:
        return json.loads(text)
    except Exception:
        pass

    # 2. Strip a leading/trailing markdown code fence (```json ... ```).
    fenced = re.sub(r"^```[a-zA-Z0-9]*\s*", "", text)
    fenced = re.sub(r"\s*```$", "", fenced).strip()
    if fenced and fenced != text:
        try:
            return json.loads(fenced)
        except Exception:
            text = fenced

    # 3. Grab the largest {...} or [...] block and try that.
    candidates = []
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = text.find(open_ch)
        end = text.rfind(close_ch)
        if 0 <= start < end:
            candidates.append(text[start : end + 1])
    for snippet in candidates:
        try:
            return json.loads(snippet)
        except Exception:
            continue

    # 4. JSON-lines: one JSON object per line.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        objs = []
        for line in lines:
            try:
                objs.append(json.loads(line))
            except Exception:
                objs = []
                break
        if objs:
            return objs

    # 5. Give up on JSON; hand back the raw text so it can still be shown.
    return text


ANSWER_FIELD_KEYS = ["answer", "submitted_answer", "response", "output", "value", "text", "result"]
QUESTION_FIELD_KEYS = ["question", "prompt", "title", "name", "q"]
ID_FIELD_KEYS = ["question_number", "question_id", "id", "number", "qid"]


def ci_get(record: Dict[str, Any], keys: List[str]) -> Any:
    """Case-insensitive lookup of the first present, non-empty key."""
    lowered = {str(k).strip().lower(): v for k, v in record.items()}
    for key in keys:
        value = lowered.get(key)
        if value not in (None, ""):
            return value
    return None


def match_question_number_by_text(question_text: str, key: List[Dict[str, Any]]) -> Optional[int]:
    """Match a submitted question to a key question by text similarity.

    Lets us line up answers even when the participant used their own wording and
    no question numbers, as long as the question text is recognizably similar.
    """
    from difflib import SequenceMatcher

    target = normalize_text(question_text)
    if not target:
        return None
    best_qn, best_ratio = None, 0.0
    for expected in key:
        candidate = normalize_text(expected.get("question", ""))
        if not candidate:
            continue
        ratio = SequenceMatcher(None, target, candidate).ratio()
        # Boost when one clearly contains the other (paraphrase / trailing text).
        if target in candidate or candidate in target:
            ratio = max(ratio, 0.9)
        if ratio > best_ratio:
            best_ratio, best_qn = ratio, expected["question_number"]
    return best_qn if best_ratio >= 0.6 else None


def extract_qa_pairs(submission_json: str) -> List[Dict[str, str]]:
    """Return a best-effort list of {'label', 'answer'} pairs for display.

    Works even when answers can't be mapped to numbered questions, so judges
    can read non-standard submissions.
    """
    payload = parse_submission_payload(submission_json)
    if payload is None or isinstance(payload, str):
        return []
    container = find_nested_answer_container(payload)
    pairs: List[Dict[str, str]] = []

    if isinstance(container, list):
        for position, item in enumerate(container, start=1):
            if isinstance(item, dict):
                label = ci_get(item, QUESTION_FIELD_KEYS) or f"Item {position}"
                answer = ci_get(item, ANSWER_FIELD_KEYS)
                if answer is None and len(item) == 1:
                    only_key, only_value = next(iter(item.items()))
                    label, answer = str(only_key), only_value
                if answer is None:
                    answer = item
                pairs.append({"label": str(label), "answer": stringify_answer(answer)})
            else:
                pairs.append({"label": f"Item {position}", "answer": stringify_answer(item)})
    elif isinstance(container, dict):
        for key, value in container.items():
            if isinstance(value, dict):
                answer = ci_get(value, ANSWER_FIELD_KEYS)
                pairs.append({"label": str(key), "answer": stringify_answer(answer if answer is not None else value)})
            else:
                pairs.append({"label": str(key), "answer": stringify_answer(value)})
    return pairs


def extract_submitted_answers(submission_json: str) -> Dict[int, str]:
    """Map submitted answers to question numbers, tolerant of format differences.

    Handles: numbered questions, case-insensitive keys (e.g. "Question"/"Answer"),
    and participant-worded questions with no numbers (matched to the key by text).
    """
    if not submission_json:
        return {}
    payload = parse_submission_payload(submission_json)
    if payload is None or isinstance(payload, str):
        return {}
    payload = find_nested_answer_container(payload)

    # Collect raw records as (explicit_id, question_text, answer, position).
    records: List[tuple] = []
    if isinstance(payload, list):
        for position, item in enumerate(payload, start=1):
            if isinstance(item, dict):
                raw_id = ci_get(item, ID_FIELD_KEYS)
                qtext = ci_get(item, QUESTION_FIELD_KEYS)
                answer = ci_get(item, ANSWER_FIELD_KEYS)
                if answer is None and len(item) == 1:
                    only_key, only_value = next(iter(item.items()))
                    qtext, answer = str(only_key), only_value
                records.append((raw_id, qtext, answer, position))
            else:
                records.append((position, None, item, position))
    elif isinstance(payload, dict):
        for position, (key, value) in enumerate(payload.items(), start=1):
            if isinstance(value, dict):
                raw_id = ci_get(value, ID_FIELD_KEYS) or key
                qtext = ci_get(value, QUESTION_FIELD_KEYS) or str(key)
                answer = ci_get(value, ANSWER_FIELD_KEYS)
                records.append((raw_id, qtext, answer if answer is not None else value, position))
            else:
                records.append((key, str(key), value, position))
    else:
        return {}

    key = load_correct_answer_key()
    answers: Dict[int, str] = {}
    for raw_id, qtext, answer, position in records:
        question_number = None
        # 1. Trust an explicit numeric id.
        if raw_id is not None and (isinstance(raw_id, (int, float)) or re.search(r"\d", str(raw_id))):
            question_number = parse_question_number(raw_id, position)
        # 2. Otherwise match the question text against the answer key.
        if question_number is None and qtext and key:
            question_number = match_question_number_by_text(str(qtext), key)
        # 3. Fall back to positional order.
        if question_number is None:
            question_number = position
        answers[question_number] = stringify_answer(answer)
    return answers


def parse_question_number(raw_id: Any, fallback: int) -> int:
    if isinstance(raw_id, (int, float)):
        return int(raw_id)
    match = re.search(r"\d+", str(raw_id or ""))
    return int(match.group(0)) if match else fallback


def score_submission_against_key(submission_json: str) -> Dict[str, Any]:
    key = load_correct_answer_key()
    submitted_answers = extract_submitted_answers(submission_json)
    details = []
    if not key:
        return {
            "score": None,
            "summary": "No correct answer key is available.",
            "details": details,
            "correct_answers": key,
        }

    for expected in key:
        question_number = expected["question_number"]
        submitted_answer = submitted_answers.get(question_number, "")
        submitted_text = normalize_text(submitted_answer)
        keywords = expected.get("match_keywords_list", [])
        matched_keywords = [
            keyword for keyword in keywords if normalize_text(keyword) and normalize_text(keyword) in submitted_text
        ]
        keyword_score = len(matched_keywords) / len(keywords) if keywords else 0.0
        expected_answer_text = normalize_text(expected.get("answer"))
        exactish_score = 1.0 if expected_answer_text and expected_answer_text in submitted_text else 0.0
        score = max(keyword_score, exactish_score)
        details.append(
            {
                "question_number": question_number,
                "question": expected.get("question", ""),
                "submitted_answer": submitted_answer,
                "correct_answer": expected.get("answer", ""),
                "matched_keywords": matched_keywords,
                "missing_keywords": [keyword for keyword in keywords if keyword not in matched_keywords],
                "score": round(score * 100, 2),
                "answer_source": expected.get("answer_source", []),
            }
        )

    answered = sum(1 for detail in details if detail["submitted_answer"].strip())
    score = round(sum(detail["score"] for detail in details) / len(details), 2) if details else None
    summary = f"Matched {answered}/{len(details)} questions. Automatic keyword score: {score:.1f}/100."
    return {
        "score": score,
        "summary": summary,
        "details": details,
        "correct_answers": key,
    }


def compute_semantic_correctness(submission_json: str) -> Dict[str, Any]:
    """AI (semantic) correctness scoring for a single submission.

    Uses the LLM to judge whether each submitted answer matches the correct answer
    in meaning rather than by keyword overlap. Submissions with 20 questions receive
    a score of 0 with explanation (they submitted training Q&A instead of evaluation Q&A).
    Meant to be run on demand per participant (there are only a few dozen submissions),
    so cost stays low.
    """
    question_count = detect_question_count(submission_json)

    if question_count == 20:
        return {
            "score": 0.0,
            "summary": "Non-compliant submission: This team submitted the training questions and answers (20 questions) "
            "instead of the evaluation questions and answers (30 questions) that were requested. "
            "The guidelines instructed teams to submit answers to the 30 evaluation questions, but this team submitted "
            "answers to the 20 training questions instead. Score: 0/100 (non-compliant format).",
            "details": [],
        }

    key = load_correct_answer_key(question_count)
    submitted_answers = extract_submitted_answers(submission_json)
    if not key:
        return {"score": None, "summary": "No correct answer key is available.", "details": []}

    def _blank_detail(expected: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "question_number": expected["question_number"],
            "question": expected.get("question", ""),
            "submitted_answer": "",
            "correct_answer": expected.get("answer", ""),
            "score": 0.0,
            "verdict": "No answer",
            "reasoning": "No answer was submitted for this question.",
        }

    to_grade = [
        (expected, (submitted_answers.get(expected["question_number"], "") or "").strip())
        for expected in key
    ]
    gradable = [(expected, submitted) for expected, submitted in to_grade if submitted]

    if not gradable:
        return {
            "score": 0.0,
            "summary": "No answers were submitted, so the AI correctness score is 0/100.",
            "details": [_blank_detail(expected) for expected in key],
        }

    from pydantic import BaseModel, Field

    class _AnswerScore(BaseModel):
        question_number: int
        score: float = Field(description="Semantic correctness from 0 to 100")
        verdict: str = Field(description="Correct, Partially correct, or Incorrect")
        reasoning: str = Field(description="One or two sentences explaining the score")

    class _CorrectnessResult(BaseModel):
        scores: List[_AnswerScore]

    blocks = [
        f"Question {expected['question_number']}: {expected.get('question', '')}\n"
        f"Correct answer: {expected.get('answer', '')}\n"
        f"Submitted answer: {submitted}\n"
        for expected, submitted in gradable
    ]
    system_prompt = (
        "You are a meticulous grader for a technical hackathon. Score the semantic correctness of "
        "each submitted answer from 0 (completely wrong or missing) to 100 (fully correct)."
    )
    user_prompt = (
        "Grade each submitted answer against the correct answer by MEANING, not exact wording. "
        "A paraphrase that conveys the same facts should score high; missing or wrong facts lower the score. "
        "Return a score from 0 to 100 for every question listed below.\n\n" + "\n".join(blocks)
    )

    provider = get_llm_provider()
    result, _meta = provider.call_structured(system_prompt, user_prompt, _CorrectnessResult, temperature=0.0)
    score_by_qn = {item.question_number: item for item in result.scores}

    details = []
    for expected, submitted in to_grade:
        qn = expected["question_number"]
        if not submitted:
            details.append(_blank_detail(expected))
            continue
        graded = score_by_qn.get(qn)
        if graded is None:
            details.append(
                {
                    "question_number": qn,
                    "question": expected.get("question", ""),
                    "submitted_answer": submitted,
                    "correct_answer": expected.get("answer", ""),
                    "score": 0.0,
                    "verdict": "Not graded",
                    "reasoning": "The AI did not return a score for this question.",
                }
            )
            continue
        details.append(
            {
                "question_number": qn,
                "question": expected.get("question", ""),
                "submitted_answer": submitted,
                "correct_answer": expected.get("answer", ""),
                "score": max(0.0, min(100.0, round(float(graded.score), 2))),
                "verdict": graded.verdict,
                "reasoning": graded.reasoning,
            }
        )

    overall = round(sum(detail["score"] for detail in details) / len(details), 2) if details else None
    answered = sum(1 for detail in details if detail["submitted_answer"].strip())
    summary = f"AI semantic score across {answered}/{len(details)} answered questions: {overall:.1f}/100."
    return {"score": overall, "summary": summary, "details": details}


def local_submissions() -> pd.DataFrame:
    scores = st.session_state.setdefault("local_judge_scores", {})
    rows = [
        {
            "submission_id": "local_project_apex",
            "project_name": "Project Apex",
            "submitter_name": "Seed Data",
            "submitter_email": "saisrisatya.padala@blend360.com",
            "submission_url": "https://ai-eval-7214119327730999.aws.databricksapps.com",
            "video_url": "",
            "description": "Seed submission from the existing Project Apex evaluation data.",
            "submission_json": "",
            "correct_answers_json": correct_answer_key_json(),
            "correctness_score": None,
            "correctness_summary": "No submitted answers for this seed row.",
            "screenshots_json": "[]",
            "ai_score": 88.6,
            "ai_summary": "AI evaluation found strong RAG faithfulness and business value with room to improve citation coverage.",
            "status": "ready_for_review",
            "created_at": "",
            "updated_at": "",
        },
        {
            "submission_id": "local_project_horizon",
            "project_name": "Project Horizon",
            "submitter_name": "Seed Data",
            "submitter_email": "saisrisatya.padala@blend360.com",
            "submission_url": "https://example.com/project-horizon-prototype",
            "video_url": "",
            "description": "Seed submission focused on hallucination auditing for Project Horizon.",
            "submission_json": "",
            "correct_answers_json": correct_answer_key_json(),
            "correctness_score": None,
            "correctness_summary": "No submitted answers for this seed row.",
            "screenshots_json": "[]",
            "ai_score": 82.0,
            "ai_summary": "AI evaluation flagged one unsupported claim around GPT-4 integration and otherwise strong evidence grounding.",
            "status": "ready_for_review",
            "created_at": "",
            "updated_at": "",
        },
    ]
    if st.session_state.get("demo_data_loaded"):
        rows = []  # demo mode shows only the fictional demo teams
    rows.extend(st.session_state.setdefault("local_extra_submissions", []))
    ai_results = st.session_state.setdefault("local_ai_results", {})
    for row in rows:
        row.setdefault("submission_json", "")
        row.setdefault("correct_answers_json", correct_answer_key_json())
        row.setdefault("correctness_score", None)
        row.setdefault("correctness_summary", "Automatic correctness score has not been calculated.")
        row.setdefault("screenshots_json", "[]")
        row.setdefault("ai_score", None)
        row.setdefault("ai_summary", "AI evaluation has not been run yet.")
        row.setdefault("status", "submitted")
        row.setdefault("created_at", "")
        row.setdefault("updated_at", "")
        if row["submission_id"] in ai_results:
            row.update(ai_results[row["submission_id"]])
            row["status"] = "ai_evaluated"
        row_scores = [v["total_score"] for v in scores.values() if v["submission_id"] == row["submission_id"]]
        row["judge_count"] = len(row_scores)
        row["avg_judge_score"] = sum(row_scores) / len(row_scores) if row_scores else None
        row["last_judged_at"] = ""
    return dedupe_submissions_by_team(pd.DataFrame(rows))


@st.cache_data(ttl=30)
def load_submissions() -> pd.DataFrame:
    if not db_configured():
        return local_submissions()
    query = f"""
        SELECT
            s.submission_id,
            s.project_name,
            s.submitter_name,
            s.submitter_email,
            s.submission_url,
            s.video_url,
            s.description,
            s.submission_json,
            s.correct_answers_json,
            s.correctness_score,
            s.correctness_summary,
            s.screenshots_json,
            s.ai_score,
            s.ai_summary,
            s.status,
            s.created_at,
            s.updated_at,
            COALESCE(j.judge_count, 0) AS judge_count,
            j.avg_judge_score,
            j.last_judged_at
        FROM {DB_PREFIX}.submissions s
        LEFT JOIN (
            SELECT
                submission_id,
                COUNT(*) AS judge_count,
                AVG(total_score) AS avg_judge_score,
                MAX(updated_at) AS last_judged_at
            FROM {DB_PREFIX}.judge_scores
            GROUP BY submission_id
        ) j ON s.submission_id = j.submission_id
        ORDER BY s.created_at DESC
    """
    return dedupe_submissions_by_team(run_db_query(query, fetch=True))


def submission_team_exists(project_name: str) -> bool:
    team_key = normalize_submission_team_name(project_name)
    if not team_key:
        return False

    load_submissions.clear()
    existing = load_submissions()
    if existing.empty or "project_name" not in existing.columns:
        return False

    existing_keys = existing["project_name"].map(normalize_submission_team_name)
    return team_key in set(existing_keys)


def load_scores(submission_id: str) -> pd.DataFrame:
    if not db_configured():
        scores = [
            score
            for score in st.session_state.setdefault("local_judge_scores", {}).values()
            if score["submission_id"] == submission_id
        ]
        return pd.DataFrame(scores)
    return run_db_query(
        f"""
        SELECT
            judge_email,
            accuracy,
            completeness,
            presentation,
            business_impact,
            technical_quality,
            total_score,
            comments,
            updated_at
        FROM {DB_PREFIX}.judge_scores
        WHERE submission_id = :submission_id
        ORDER BY updated_at DESC
        """,
        {"submission_id": submission_id},
        fetch=True,
    )


def load_my_review_summary(judge_email: str) -> pd.DataFrame:
    if not db_configured():
        scores = [
            score
            for score in st.session_state.setdefault("local_judge_scores", {}).values()
            if score["judge_email"].lower() == judge_email.lower()
        ]
        return pd.DataFrame(scores)
    return run_db_query(
        f"""
        SELECT
            submission_id,
            total_score,
            updated_at
        FROM {DB_PREFIX}.judge_scores
        WHERE lower(judge_email) = lower(:judge_email)
        """,
        {"judge_email": judge_email},
        fetch=True,
    )


def ensure_judge_login_table() -> None:
    if st.session_state.get("judge_login_table_ready"):
        return
    run_db_query(
        f"""
        CREATE TABLE IF NOT EXISTS {DB_PREFIX}.judge_logins (
            judge_email STRING,
            login_count BIGINT,
            first_login_at TIMESTAMP,
            last_login_at TIMESTAMP
        )
        USING DELTA
        """
    )
    st.session_state["judge_login_table_ready"] = True


def record_judge_login(judge_email: str) -> None:
    normalized_email = judge_email.strip().lower()
    if not normalized_email:
        return

    if not db_configured():
        now = datetime.now().isoformat(timespec="seconds")
        logins = st.session_state.setdefault("local_judge_logins", {})
        current = logins.get(
            normalized_email,
            {
                "judge_email": normalized_email,
                "login_count": 0,
                "first_login_at": now,
                "last_login_at": now,
            },
        )
        current["login_count"] = int(current.get("login_count") or 0) + 1
        current["last_login_at"] = now
        logins[normalized_email] = current
        return

    ensure_judge_login_table()
    run_db_query(
        f"""
        MERGE INTO {DB_PREFIX}.judge_logins AS t
        USING (
            SELECT lower(:judge_email) AS judge_email
        ) AS s
        ON lower(t.judge_email) = s.judge_email
        WHEN MATCHED THEN UPDATE SET
            login_count = COALESCE(t.login_count, 0) + 1,
            last_login_at = current_timestamp()
        WHEN NOT MATCHED THEN INSERT (
            judge_email,
            login_count,
            first_login_at,
            last_login_at
        ) VALUES (
            s.judge_email,
            1,
            current_timestamp(),
            current_timestamp()
        )
        """,
        {"judge_email": normalized_email},
    )


def ensure_judges_table() -> None:
    """Create judges table in Databricks if it doesn't exist."""
    if st.session_state.get("judges_table_ready"):
        return
    if not db_configured():
        return
    run_db_query(
        f"""
        CREATE TABLE IF NOT EXISTS {DB_PREFIX}.judges (
            judge_email STRING,
            password STRING,
            created_at TIMESTAMP
        )
        USING DELTA
        """
    )
    st.session_state["judges_table_ready"] = True


def ensure_judge_allocations_table() -> None:
    if st.session_state.get("judge_allocations_table_ready"):
        return
    if not db_configured():
        return
    run_db_query(
        f"""
        CREATE TABLE IF NOT EXISTS {DB_PREFIX}.judge_allocations (
            allocation_id STRING,
            judge_email STRING,
            submission_id STRING,
            created_at TIMESTAMP
        )
        USING DELTA
        """
    )
    st.session_state["judge_allocations_table_ready"] = True


def ensure_app_settings_table() -> None:
    if st.session_state.get("app_settings_table_ready"):
        return
    if not db_configured():
        return
    run_db_query(
        f"""
        CREATE TABLE IF NOT EXISTS {DB_PREFIX}.app_settings (
            setting_key STRING,
            setting_value STRING,
            updated_at TIMESTAMP
        )
        USING DELTA
        """
    )
    st.session_state["app_settings_table_ready"] = True


@st.cache_data(ttl=30, show_spinner=False)
def _fetch_app_setting_from_db(setting_key: str) -> Optional[str]:
    """Cached read of one app setting (cleared when the admin saves a setting)."""
    result = run_db_query(
        f"SELECT setting_value FROM {DB_PREFIX}.app_settings WHERE setting_key = :setting_key",
        {"setting_key": setting_key},
        fetch=True,
    )
    if result is not None and not result.empty:
        return str(result.iloc[0]["setting_value"])
    return None


def get_app_setting(setting_key: str, default: str = "") -> str:
    """Read an app-wide setting from Databricks (falls back to session state)."""
    if not db_configured():
        return str(st.session_state.get("local_app_settings", {}).get(setting_key, default))

    try:
        value = _fetch_app_setting_from_db(setting_key)
        if value is not None:
            return value
    except Exception:
        pass
    return default


def save_app_setting(setting_key: str, setting_value: str) -> bool:
    """Save an app-wide setting to Databricks (falls back to session state)."""
    if not db_configured():
        st.session_state.setdefault("local_app_settings", {})[setting_key] = setting_value
        return True

    try:
        ensure_app_settings_table()
        run_db_query(
            f"""
            MERGE INTO {DB_PREFIX}.app_settings AS t
            USING (SELECT :setting_key AS setting_key) AS s
            ON t.setting_key = s.setting_key
            WHEN MATCHED THEN UPDATE SET setting_value = :setting_value, updated_at = current_timestamp()
            WHEN NOT MATCHED THEN INSERT (setting_key, setting_value, updated_at)
                VALUES (:setting_key, :setting_value, current_timestamp())
            """,
            {
                "setting_key": setting_key,
                "setting_value": setting_value,
            },
        )
        _fetch_app_setting_from_db.clear()
        return True
    except Exception as e:
        st.error(f"❌ Error saving setting: {str(e)}")
        return False


def judges_can_see_ai_scores() -> bool:
    """Whether the admin has enabled AI score visibility for judges."""
    return get_app_setting("show_ai_scores_to_judges", "false").strip().lower() == "true"


def empty_score_details() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "judge_email",
            "submission_id",
            "project_name",
            "submitter_name",
            "accuracy",
            "completeness",
            "presentation",
            "business_impact",
            "technical_quality",
            "total_score",
            "comments",
            "updated_at",
        ]
    )


@st.cache_data(ttl=30)
def load_all_judge_scores() -> pd.DataFrame:
    if not db_configured():
        scores = pd.DataFrame(list(st.session_state.setdefault("local_judge_scores", {}).values()))
        if scores.empty:
            return empty_score_details()

        submissions = local_submissions()
        submission_columns = [
            column
            for column in ["submission_id", "project_name", "submitter_name"]
            if column in submissions.columns
        ]
        if submission_columns:
            scores = scores.merge(
                submissions[submission_columns].drop_duplicates("submission_id"),
                on="submission_id",
                how="left",
            )
        for column in empty_score_details().columns:
            if column not in scores.columns:
                scores[column] = None
        return scores[empty_score_details().columns]

    return run_db_query(
        f"""
        SELECT
            j.judge_email,
            j.submission_id,
            s.project_name,
            s.submitter_name,
            j.accuracy,
            j.completeness,
            j.presentation,
            j.business_impact,
            j.technical_quality,
            j.total_score,
            j.comments,
            j.updated_at
        FROM {DB_PREFIX}.judge_scores j
        LEFT JOIN {DB_PREFIX}.submissions s ON j.submission_id = s.submission_id
        ORDER BY j.updated_at DESC
        """,
        fetch=True,
    )


def load_login_activity() -> pd.DataFrame:
    if not db_configured():
        return pd.DataFrame(list(st.session_state.setdefault("local_judge_logins", {}).values()))

    ensure_judge_login_table()
    return run_db_query(
        f"""
        SELECT
            lower(judge_email) AS judge_email,
            SUM(COALESCE(login_count, 0)) AS login_count,
            MIN(first_login_at) AS first_login_at,
            MAX(last_login_at) AS last_login_at
        FROM {DB_PREFIX}.judge_logins
        GROUP BY lower(judge_email)
        """,
        fetch=True,
    )


def build_judge_activity_table(scores: pd.DataFrame, total_submissions: int) -> pd.DataFrame:
    try:
        logins = load_login_activity()
    except Exception:
        logins = pd.DataFrame(columns=["judge_email", "login_count", "first_login_at", "last_login_at"])

    if logins.empty:
        login_summary = pd.DataFrame(columns=["judge_email", "login_count", "first_login_at", "last_login_at"])
    else:
        login_summary = logins.copy()
        login_summary["judge_email"] = login_summary["judge_email"].fillna("").astype(str).str.strip().str.lower()
        login_summary["login_count"] = pd.to_numeric(login_summary.get("login_count"), errors="coerce").fillna(0).astype(int)

    if scores.empty or "judge_email" not in scores.columns:
        score_summary = pd.DataFrame(
            columns=["judge_email", "reviews_completed", "total_score_awarded", "avg_score", "last_review_at"]
        )
    else:
        score_rows = scores.copy()
        score_rows["judge_email"] = score_rows["judge_email"].fillna("").astype(str).str.strip().str.lower()
        score_rows["total_score"] = pd.to_numeric(score_rows.get("total_score"), errors="coerce")
        score_summary = (
            score_rows[score_rows["judge_email"] != ""]
            .groupby("judge_email", as_index=False)
            .agg(
                reviews_completed=("submission_id", "nunique"),
                total_score_awarded=("total_score", "sum"),
                avg_score=("total_score", "mean"),
                last_review_at=("updated_at", "max"),
            )
        )

    if login_summary.empty:
        activity = score_summary.copy()
        activity["login_count"] = 0
        activity["first_login_at"] = ""
        activity["last_login_at"] = ""
    elif score_summary.empty:
        activity = login_summary.copy()
        activity["reviews_completed"] = 0
        activity["total_score_awarded"] = 0.0
        activity["avg_score"] = np.nan
        activity["last_review_at"] = ""
    else:
        activity = login_summary.merge(score_summary, on="judge_email", how="outer")

    # Include every registered judge, even with no logins or reviews yet.
    try:
        registered_judges = list(load_judge_credentials().keys())
    except Exception:
        registered_judges = []
    existing_emails = (
        set(activity["judge_email"].fillna("").astype(str).str.strip().str.lower())
        if not activity.empty
        else set()
    )
    missing_judges = [email for email in registered_judges if email not in existing_emails]
    if missing_judges:
        missing_df = pd.DataFrame([{"judge_email": email} for email in missing_judges])
        activity = pd.concat([activity, missing_df], ignore_index=True) if not activity.empty else missing_df

    if activity.empty:
        return pd.DataFrame(
            columns=[
                "Judge",
                "Logged In",
                "Login Count",
                "Projects Assigned",
                "Reviews Completed",
                "Completion %",
                "Total Score Awarded",
                "Avg Score /20",
                "First Login",
                "Last Login",
                "Last Review",
            ]
        )

    activity["judge_email"] = activity["judge_email"].fillna("").astype(str)
    activity["login_count"] = pd.to_numeric(activity.get("login_count"), errors="coerce").fillna(0).astype(int)
    activity["reviews_completed"] = pd.to_numeric(activity.get("reviews_completed"), errors="coerce").fillna(0).astype(int)
    activity["total_score_awarded"] = pd.to_numeric(activity.get("total_score_awarded"), errors="coerce").fillna(0.0)
    activity["avg_score"] = pd.to_numeric(activity.get("avg_score"), errors="coerce")
    for column in ["first_login_at", "last_login_at", "last_review_at"]:
        if column not in activity.columns:
            activity[column] = ""
        activity[column] = activity[column].fillna("")

    # Completion is measured against each judge's assigned projects; if a judge
    # has no assignments, fall back to the total number of submissions.
    allocations_map = load_allocations_by_judge()
    activity["projects_assigned"] = activity["judge_email"].map(
        lambda email: len(allocations_map.get(str(email).strip().lower(), []))
    )
    fallback_pct = (
        activity["reviews_completed"] / total_submissions * 100.0 if total_submissions else 0.0
    )
    activity["completion_pct"] = np.where(
        activity["projects_assigned"] > 0,
        activity["reviews_completed"] / activity["projects_assigned"].replace(0, np.nan) * 100.0,
        fallback_pct,
    )
    activity["completion_pct"] = pd.to_numeric(activity["completion_pct"], errors="coerce").fillna(0.0).clip(upper=100.0)
    activity["logged_in"] = activity["login_count"] > 0
    activity = activity.sort_values(
        ["reviews_completed", "avg_score", "judge_email"],
        ascending=[False, False, True],
        na_position="last",
    )
    return activity.rename(
        columns={
            "judge_email": "Judge",
            "logged_in": "Logged In",
            "login_count": "Login Count",
            "projects_assigned": "Projects Assigned",
            "reviews_completed": "Reviews Completed",
            "completion_pct": "Completion %",
            "total_score_awarded": "Total Score Awarded",
            "avg_score": "Avg Score /20",
            "first_login_at": "First Login",
            "last_login_at": "Last Login",
            "last_review_at": "Last Review",
        }
    )[
        [
            "Judge",
            "Logged In",
            "Login Count",
            "Projects Assigned",
            "Reviews Completed",
            "Completion %",
            "Total Score Awarded",
            "Avg Score /20",
            "First Login",
            "Last Login",
            "Last Review",
        ]
    ]


def build_project_score_table(submissions: pd.DataFrame, scores: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "Member / Team",
        "Submitter",
        "AI Semantic Score /100",
        "Reviews Completed",
        "Total Score",
        "Avg Score /20",
        "Last Review",
    ]
    if submissions.empty:
        return pd.DataFrame(columns=columns)

    base_columns = [
        column
        for column in [
            "submission_id",
            "project_name",
            "submitter_name",
            "ai_score",
        ]
        if column in submissions.columns
    ]
    projects = submissions[base_columns].copy()

    if scores.empty:
        projects["Reviews Completed"] = 0
        projects["Total Score"] = np.nan
        projects["Avg Score /20"] = np.nan
        projects["Last Review"] = ""
    else:
        score_rows = scores.copy()
        score_rows["total_score"] = pd.to_numeric(score_rows.get("total_score"), errors="coerce")
        score_summary = (
            score_rows.groupby("submission_id", as_index=False)
            .agg(
                Reviews_Completed=("judge_email", "nunique"),
                Total_Score=("total_score", "sum"),
                Avg_Score=("total_score", "mean"),
                Last_Review=("updated_at", "max"),
            )
            .rename(
                columns={
                    "Reviews_Completed": "Reviews Completed",
                    "Total_Score": "Total Score",
                    "Avg_Score": "Avg Score /20",
                    "Last_Review": "Last Review",
                }
            )
        )
        projects = projects.merge(score_summary, on="submission_id", how="left")

    projects["Reviews Completed"] = pd.to_numeric(projects.get("Reviews Completed"), errors="coerce").fillna(0).astype(int)
    projects["Total Score"] = pd.to_numeric(projects.get("Total Score"), errors="coerce")
    projects["Avg Score /20"] = pd.to_numeric(projects.get("Avg Score /20"), errors="coerce")
    projects["AI Semantic Score /100"] = (
        pd.to_numeric(projects["ai_score"], errors="coerce")
        if "ai_score" in projects.columns
        else np.nan
    )
    projects["Member / Team"] = projects.get("project_name", pd.Series(dtype=str)).fillna("Untitled project")
    projects["Submitter"] = projects.get("submitter_name", pd.Series(dtype=str)).fillna("Unknown submitter")
    projects["Last Review"] = projects.get("Last Review", pd.Series(dtype=str)).fillna("")
    projects = projects.sort_values(
        ["Avg Score /20", "Total Score", "Reviews Completed", "Member / Team"],
        ascending=[False, False, False, True],
        na_position="last",
    )
    return projects[columns]


def load_my_score(submission_id: str, judge_email: str) -> Dict[str, Any]:
    defaults = {
        "accuracy": 3,
        "completeness": 3,
        "presentation": 3,
        "business_impact": 3,
        "technical_quality": 3,
        "comments": "",
    }
    if not db_configured():
        score = st.session_state.setdefault("local_judge_scores", {}).get(
            f"{submission_id}:{judge_email}", defaults
        )
        score = {**defaults, **score}
        for field in PIH_SCORE_FIELDS:
            score[field["storage_key"]] = coerce_pih_score(score.get(field["storage_key"]))
        return score
    score_df = run_db_query(
        f"""
        SELECT accuracy, completeness, presentation, business_impact, technical_quality, comments
        FROM {DB_PREFIX}.judge_scores
        WHERE submission_id = :submission_id AND lower(judge_email) = lower(:judge_email)
        LIMIT 1
        """,
        {"submission_id": submission_id, "judge_email": judge_email},
        fetch=True,
    )
    if score_df.empty:
        return defaults
    row = score_df.iloc[0].to_dict()
    score = {**defaults, **{k: row.get(k, defaults[k]) for k in defaults}}
    for field in PIH_SCORE_FIELDS:
        score[field["storage_key"]] = coerce_pih_score(score.get(field["storage_key"]))
    return score


def save_judge_score(submission_id: str, judge_email: str, values: Dict[str, Any]) -> None:
    total_score = pih_total_score(values)
    score = {
        "score_id": f"score_{uuid.uuid4().hex[:12]}",
        "submission_id": submission_id,
        "judge_email": judge_email,
        "accuracy": coerce_pih_score(values["accuracy"]),
        "completeness": coerce_pih_score(values["completeness"]),
        "presentation": coerce_pih_score(values["presentation"]),
        "business_impact": coerce_pih_score(values["business_impact"]),
        "technical_quality": coerce_pih_score(values["technical_quality"]),
        "total_score": float(total_score),
        "comments": values.get("comments", ""),
    }
    if not db_configured():
        score["updated_at"] = datetime.now().isoformat(timespec="seconds")
        st.session_state.setdefault("local_judge_scores", {})[
            f"{submission_id}:{judge_email}"
        ] = score
        load_submissions.clear()
        load_all_judge_scores.clear()
        return
    run_db_query(
        f"""
        MERGE INTO {DB_PREFIX}.judge_scores AS t
        USING (
            SELECT
                :score_id AS score_id,
                :submission_id AS submission_id,
                :judge_email AS judge_email,
                :accuracy AS accuracy,
                :completeness AS completeness,
                :presentation AS presentation,
                :business_impact AS business_impact,
                :technical_quality AS technical_quality,
                :total_score AS total_score,
                :comments AS comments
        ) AS s
        ON t.submission_id = s.submission_id AND lower(t.judge_email) = lower(s.judge_email)
        WHEN MATCHED THEN UPDATE SET
            accuracy = s.accuracy,
            completeness = s.completeness,
            presentation = s.presentation,
            business_impact = s.business_impact,
            technical_quality = s.technical_quality,
            total_score = s.total_score,
            comments = s.comments,
            updated_at = current_timestamp()
        WHEN NOT MATCHED THEN INSERT (
            score_id,
            submission_id,
            judge_email,
            accuracy,
            completeness,
            presentation,
            business_impact,
            technical_quality,
            total_score,
            comments,
            updated_at
        ) VALUES (
            s.score_id,
            s.submission_id,
            s.judge_email,
            s.accuracy,
            s.completeness,
            s.presentation,
            s.business_impact,
            s.technical_quality,
            s.total_score,
            s.comments,
            current_timestamp()
        )
        """,
        score,
    )
    load_submissions.clear()
    load_all_judge_scores.clear()


def create_submission(values: Dict[str, Any]) -> None:
    if submission_team_exists(values["project_name"]):
        raise ValueError("This team already has a submission. The first submission is used for judging.")

    correctness = score_submission_against_key(values.get("submission_json", ""))
    now = datetime.now().isoformat(timespec="seconds")
    submission = {
        "submission_id": f"sub_{uuid.uuid4().hex[:12]}",
        "project_name": values["project_name"],
        "submitter_name": values["submitter_name"],
        "submitter_email": values["submitter_email"],
        "submission_url": values["submission_url"],
        "video_url": values["video_url"],
        "description": values["description"],
        "submission_json": values.get("submission_json", ""),
        "correct_answers_json": correct_answer_key_json(),
        "correctness_score": correctness["score"],
        "correctness_summary": correctness["summary"],
        "screenshots_json": values.get("screenshots_json", "[]"),
        "created_at": now,
        "updated_at": now,
    }
    if not db_configured():
        st.session_state.setdefault("local_extra_submissions", []).append(submission)
        load_submissions.clear()
        return
    parameter_chars = estimate_databricks_parameter_chars(submission)
    if parameter_chars > SUBMISSION_PARAMETER_LIMIT_CHARS:
        raise ValueError(
            f"Submission payload is too large for Databricks SQL ({parameter_chars:,} characters). "
            f"Keep the saved payload under {SUBMISSION_PARAMETER_LIMIT_CHARS:,} characters. "
            "Please compress screenshots/sales brief, upload fewer files, or share large artifacts as links."
        )
    run_db_query(
        f"""
        INSERT INTO {DB_PREFIX}.submissions (
            submission_id,
            project_name,
            submitter_name,
            submitter_email,
            submission_url,
            video_url,
            description,
            submission_json,
            correct_answers_json,
            correctness_score,
            correctness_summary,
            screenshots_json,
            ai_score,
            ai_summary,
            status,
            created_at,
            updated_at
        ) VALUES (
            :submission_id,
            :project_name,
            :submitter_name,
            :submitter_email,
            :submission_url,
            :video_url,
            :description,
            :submission_json,
            :correct_answers_json,
            :correctness_score,
            :correctness_summary,
            :screenshots_json,
            NULL,
            'AI evaluation has not been run yet.',
            'submitted',
            current_timestamp(),
            current_timestamp()
        )
        """,
        submission,
    )
    load_submissions.clear()


def update_ai_result(submission_id: str, ai_score: float, ai_summary: str) -> None:
    if not db_configured():
        st.session_state.setdefault("local_ai_results", {})[submission_id] = {
            "ai_score": ai_score,
            "ai_summary": ai_summary,
        }
        load_submissions.clear()
        return
    run_db_query(
        f"""
        UPDATE {DB_PREFIX}.submissions
        SET ai_score = :ai_score,
            ai_summary = :ai_summary,
            status = 'ai_evaluated',
            updated_at = current_timestamp()
        WHERE submission_id = :submission_id
        """,
        {
            "submission_id": submission_id,
            "ai_score": float(ai_score),
            "ai_summary": ai_summary,
        },
    )
    load_submissions.clear()


def save_judge_credentials(judge_email: str, judge_password: str) -> bool:
    """Save judge email and password to Databricks."""
    judge_email_lower = judge_email.strip().lower()

    if not db_configured():
        local = st.session_state.setdefault("local_judges", [])
        for judge in local:
            if judge.get("judge_email") == judge_email_lower:
                judge["password"] = judge_password
                return True
        local.append({"judge_email": judge_email_lower, "password": judge_password})
        return True

    try:
        ensure_judges_table()
        run_db_query(
            f"""
            INSERT INTO {DB_PREFIX}.judges (judge_email, password, created_at)
            VALUES (:email, :password, current_timestamp())
            """,
            {
                "email": judge_email_lower,
                "password": judge_password,
            },
        )
        _fetch_judges_df.clear()
        return True
    except Exception as e:
        error_msg = str(e).lower()
        if "already exists" in error_msg or "duplicate" in error_msg:
            try:
                run_db_query(
                    f"UPDATE {DB_PREFIX}.judges SET password = :password WHERE lower(judge_email) = lower(:email)",
                    {
                        "email": judge_email_lower,
                        "password": judge_password,
                    },
                )
                _fetch_judges_df.clear()
                return True
            except Exception:
                return False
        st.error(f"❌ Error saving judge: {str(e)}")
        return False


def delete_judge_credentials(judge_email: str) -> bool:
    """Delete a judge's credentials from Databricks."""
    judge_email_lower = judge_email.strip().lower()

    if not db_configured():
        local = st.session_state.setdefault("local_judges", [])
        st.session_state["local_judges"] = [j for j in local if j.get("judge_email") != judge_email_lower]
        return True

    try:
        ensure_judges_table()
        run_db_query(
            f"DELETE FROM {DB_PREFIX}.judges WHERE lower(judge_email) = lower(:email)",
            {"email": judge_email_lower},
        )
        _fetch_judges_df.clear()
        return True
    except Exception:
        return False


def save_judge_allocation(judge_email: str, submission_id: str) -> bool:
    """Save judge-project allocation to Databricks."""
    judge_email_lower = judge_email.lower()
    submission_id_str = str(submission_id)

    if not db_configured():
        local = st.session_state.setdefault("local_judge_allocations", [])
        for alloc in local:
            if alloc.get("judge_email") == judge_email_lower and alloc.get("submission_id") == submission_id_str:
                return True
        local.append({"judge_email": judge_email_lower, "submission_id": submission_id_str})
        return True

    try:
        ensure_judge_allocations_table()
        allocation_id = f"alloc_{uuid.uuid4().hex[:12]}"

        query = f"""
        INSERT INTO {DB_PREFIX}.judge_allocations (allocation_id, judge_email, submission_id, created_at)
        VALUES (:allocation_id, :judge_email, :submission_id, current_timestamp())
        """

        run_db_query(
            query,
            {
                "allocation_id": allocation_id,
                "judge_email": judge_email_lower,
                "submission_id": submission_id_str,
            },
        )
        _fetch_allocations_from_db.clear()
        _fetch_allocations_map_from_db.clear()
        return True
    except Exception as e:
        error_msg = str(e).lower()
        if "already exists" in error_msg or "duplicate" in error_msg or "constraint" in error_msg:
            return True
        st.error(f"❌ Database Error: {str(e)}")
        return False


@st.cache_data(ttl=30, show_spinner=False)
def _fetch_allocations_from_db(judge_email_lower: str) -> List[str]:
    """Cached read of judge allocations (cleared when admin assigns/removes)."""
    query = f"SELECT submission_id FROM {DB_PREFIX}.judge_allocations"
    params = {}
    if judge_email_lower:
        query += " WHERE lower(judge_email) = lower(:judge_email)"
        params["judge_email"] = judge_email_lower
    query += " ORDER BY created_at DESC"

    result = run_db_query(query, params, fetch=True)
    if result is not None and not result.empty:
        return [str(sid) for sid in result["submission_id"].tolist()]
    return []


def load_judge_allocations(judge_email: str = "") -> List[str]:
    """Load list of submission IDs allocated to a judge."""
    if not db_configured():
        local = st.session_state.get("local_judge_allocations", [])
        if judge_email:
            return [a["submission_id"] for a in local if a.get("judge_email") == judge_email.lower()]
        return [a["submission_id"] for a in local]

    try:
        return _fetch_allocations_from_db(judge_email.strip().lower())
    except Exception:
        return []


@st.cache_data(ttl=30, show_spinner=False)
def _fetch_allocations_map_from_db() -> Dict[str, List[str]]:
    result = run_db_query(
        f"SELECT judge_email, submission_id FROM {DB_PREFIX}.judge_allocations", fetch=True
    )
    mapping: Dict[str, List[str]] = {}
    if result is not None and not result.empty:
        for _, row in result.iterrows():
            email = str(row["judge_email"]).strip().lower()
            mapping.setdefault(email, []).append(str(row["submission_id"]))
    return mapping


def load_allocations_by_judge() -> Dict[str, List[str]]:
    """Map of judge email -> list of allocated submission IDs."""
    if not db_configured():
        local = st.session_state.get("local_judge_allocations", [])
        mapping: Dict[str, List[str]] = {}
        for alloc in local:
            email = str(alloc.get("judge_email", "")).strip().lower()
            mapping.setdefault(email, []).append(str(alloc.get("submission_id")))
        return mapping

    try:
        return _fetch_allocations_map_from_db()
    except Exception:
        return {}


def delete_judge_allocation(judge_email: str, submission_id: str) -> bool:
    """Remove a judge-project allocation."""
    judge_email_lower = judge_email.strip().lower()
    submission_id_str = str(submission_id)

    if not db_configured():
        local = st.session_state.setdefault("local_judge_allocations", [])
        st.session_state["local_judge_allocations"] = [
            a
            for a in local
            if not (a.get("judge_email") == judge_email_lower and a.get("submission_id") == submission_id_str)
        ]
        return True

    try:
        ensure_judge_allocations_table()
        run_db_query(
            f"""
            DELETE FROM {DB_PREFIX}.judge_allocations
            WHERE lower(judge_email) = lower(:judge_email) AND submission_id = :submission_id
            """,
            {
                "judge_email": judge_email_lower,
                "submission_id": submission_id_str,
            },
        )
        _fetch_allocations_from_db.clear()
        _fetch_allocations_map_from_db.clear()
        return True
    except Exception as e:
        st.error(f"❌ Error removing allocation: {str(e)}")
        return False


def run_standard_submission_evaluation(selected: Dict[str, Any]):
    data = load_evaluation_dataset()
    evaluator = create_ai_evaluator()
    project_name = normalize_text(selected.get("project_name"))

    if "horizon" in project_name:
        hallucination_case = data.get("hallucination_cases", [None])[0]
        return evaluator.run_evaluation(
            hallucination_data={
                "generated_answer": hallucination_case.get("generated_answer") if hallucination_case else "",
                "evidence_texts": hallucination_case.get("evidence_texts") if hallucination_case else [],
            }
            if hallucination_case
            else None
        )

    extraction_case = data.get("extraction_cases", [None])[0]
    retrieval_case = data.get("retrieval_cases", [None])[0]
    rag_case = data.get("rag_cases", [None])[0]
    sales_case = data.get("sales_brief_cases", [None])[0]
    return evaluator.run_evaluation(
        extraction_data=extraction_case,
        retrieval_data=retrieval_case,
        rag_data=rag_case,
        sales_brief_data=sales_case,
    )


def should_fallback_to_standard_evaluation(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(
        signal in message
        for signal in [
            "http error 404",
            "http error 405",
            "method not allowed",
            "not found",
            "expecting value",
        ]
    )


def encode_submission_files(screenshot_files, sales_brief_file=None) -> str:
    files = []
    total_bytes = 0
    combined_upload_bytes = total_uploaded_file_size(screenshot_files, sales_brief_file)
    if combined_upload_bytes > MAX_COMBINED_UPLOAD_BYTES:
        raise ValueError(
            f"Uploaded files total {format_file_size(combined_upload_bytes)}. "
            f"Keep screenshots plus sales brief under {format_file_size(MAX_COMBINED_UPLOAD_BYTES)} total, "
            "or share large files as links."
        )
    if len(screenshot_files or []) > MAX_SCREENSHOTS:
        raise ValueError(f"Upload {MAX_SCREENSHOTS} screenshots or fewer.")
    for uploaded_file in screenshot_files or []:
        content = uploaded_file.getvalue()
        if len(content) > MAX_SINGLE_SCREENSHOT_BYTES:
            raise ValueError(
                f"{uploaded_file.name} is {format_file_size(len(content))}. "
                f"Each screenshot must be {format_file_size(MAX_SINGLE_SCREENSHOT_BYTES)} or less."
            )
        total_bytes += len(content)
        if total_bytes > MAX_SCREENSHOT_BYTES:
            raise ValueError(
                f"Screenshot uploads must be {format_file_size(MAX_SCREENSHOT_BYTES)} or less in total."
            )
        files.append(
            {
                "name": uploaded_file.name,
                "mime_type": uploaded_file.type or "image/png",
                "size_bytes": len(content),
                "data_base64": base64.b64encode(content).decode("ascii"),
                "category": "screenshot",
            }
        )

    if sales_brief_file is not None:
        content = sales_brief_file.getvalue()
        if len(content) > MAX_SALES_BRIEF_BYTES:
            raise ValueError(f"Sales brief upload must be {format_file_size(MAX_SALES_BRIEF_BYTES)} or less.")
        files.append(
            {
                "name": sales_brief_file.name,
                "mime_type": sales_brief_file.type or "application/octet-stream",
                "size_bytes": len(content),
                "data_base64": base64.b64encode(content).decode("ascii"),
                "category": "sales_brief",
            }
        )
    return json.dumps(files)


def estimate_databricks_parameter_chars(parameters: Dict[str, Any]) -> int:
    return sum(len("" if value is None else str(value)) for value in parameters.values())


def encode_screenshots(uploaded_files) -> str:
    return encode_submission_files(uploaded_files)


def decode_screenshots(screenshots_json: str) -> List[Dict[str, Any]]:
    if not screenshots_json:
        return []
    try:
        screenshots = json.loads(screenshots_json)
    except Exception:
        return []
    if not isinstance(screenshots, list):
        return []
    return screenshots


def normalize_video_url(video_url: str) -> str:
    video_url = (video_url or "").strip()
    youtube_match = re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]+)", video_url)
    if youtube_match:
        return f"https://www.youtube.com/embed/{youtube_match.group(1)}"
    return video_url


def render_submission_json(submission_json: str) -> None:
    if not submission_json:
        st.caption("No JSON payload submitted.")
        return

    submitted_answers = extract_submitted_answers(submission_json)
    size_kb = len(submission_json.encode("utf-8")) / 1024
    payload = parse_submission_payload(submission_json)
    is_clean_json = not isinstance(payload, str)

    if submitted_answers:
        st.caption(f"{len(submitted_answers)} answer(s) detected. Use the comparison below for review.")
    else:
        # Non-standard / unmatched format: still surface everything for the judge.
        if is_clean_json:
            st.warning(
                "This submission is valid JSON but not in the expected numbered-answer format. "
                "Showing all submitted content below so you can still review it."
            )
        else:
            st.warning(
                "This submission could not be read as standard JSON. "
                "Showing the raw submitted content below so you can still review it."
            )
        qa_pairs = extract_qa_pairs(submission_json)
        if qa_pairs:
            st.caption(f"{len(qa_pairs)} answer(s) detected in a non-standard layout.")
            st.dataframe(
                pd.DataFrame(
                    [{"Question / Field": pair["label"], "Submitted Answer": pair["answer"]} for pair in qa_pairs]
                ),
                use_container_width=True,
                hide_index=True,
            )
        with st.expander("View full submitted content", expanded=not qa_pairs):
            if is_clean_json:
                st.json(payload)
            else:
                st.text_area(
                    "Raw submission",
                    value=submission_json,
                    height=300,
                    disabled=True,
                    key=f"raw_submission_{len(submission_json)}_{int(size_kb * 100)}",
                )

    st.download_button(
        "Download submitted JSON",
        data=submission_json,
        file_name="submitted_project_answers.json",
        mime="application/json",
        help="Download only if you need to inspect the raw participant payload.",
        use_container_width=True,
        key=f"submitted_json_download_{len(submission_json)}_{int(size_kb * 100)}",
    )


ASK_SYSTEM = (
    "You answer questions about one PIH hackathon submission. Use only the grading context provided. "
    "Cite question numbers such as Q7. If the submission does not contain the answer, say so plainly. "
    "Keep the answer under 120 words."
)
LIVE_EVAL_SYSTEM = (
    "You are a senior evaluator for the PIH hackathon. Grade the submission against the source answers. "
    "A claim is 'Supported' only if the submitted answer matches the source answer in meaning. "
    "Use 'Partially supported' when the answer is incomplete or paraphrases figures without the specifics, "
    "and 'Not in source' when it is missing or cannot be traced to the source. "
    "Give each judging criterion a mark from 1 to 4 with a one-sentence rationale that cites question numbers. "
    "Criteria: accuracy, completeness, presentation, business_impact, technical_quality. "
    "Scores in the criteria list are 0 to 100."
)
MARK_LABELS = {
    "accuracy": "Accuracy",
    "completeness": "Completeness",
    "presentation": "Presentation",
    "business_impact": "Business impact",
    "technical_quality": "Technical quality",
}


class LiveCriterion(BaseModel):
    name: str
    score: int = Field(ge=0, le=100)
    note: str


class LiveClaim(BaseModel):
    q: int
    verdict: Literal["Supported", "Partially supported", "Not in source"]
    submitted: str
    evidence: str


class LiveMark(BaseModel):
    criterion: Literal["accuracy", "completeness", "presentation", "business_impact", "technical_quality"]
    score: int = Field(ge=1, le=4)
    rationale: str


class LiveEvaluation(BaseModel):
    criteria: List[LiveCriterion]
    claims: List[LiveClaim]
    suggested_marks: List[LiveMark]
    suggested_comment: str


class LiveCohortBrief(BaseModel):
    headline: str
    top_teams: List[str]
    at_risk_teams: List[str]
    patterns: List[str]
    next_actions: List[str]


def live_ai_enabled() -> bool:
    """True when a real Anthropic key is configured and the app is in demo (no-backend) mode."""
    return (not db_configured()) and bool(get_secret("ANTHROPIC_API_KEY").strip())


def _chat_model(max_tokens: int):
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        model=get_secret("ANTHROPIC_MODEL") or "claude-sonnet-5-5",
        anthropic_api_key=get_secret("ANTHROPIC_API_KEY"),
        max_tokens=max_tokens,
    )


def claude_text(system: str, user: str, max_tokens: int = 600) -> str:
    content = _chat_model(max_tokens).invoke([("system", system), ("user", user)]).content
    if isinstance(content, list):
        return "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content).strip()
    return str(content).strip()


def build_grading_context(submission_json: str) -> str:
    key = load_correct_answer_key(detect_question_count(submission_json))
    submitted = extract_submitted_answers(submission_json)
    lines = []
    for item in key:
        q = item["question_number"]
        lines.append(
            f"Q{q}: {item.get('question', '')}\n"
            f"  Submitted: {submitted.get(q, '(missing)')}\n"
            f"  Source answer: {item.get('answer', '')}"
        )
    return "\n".join(lines)


@st.cache_data(ttl=86400, show_spinner=False)
def live_evaluation(submission_json: str) -> Dict[str, Any]:
    """Live Claude grading of one submission (cached per submission content)."""
    model = _chat_model(4000).with_structured_output(LiveEvaluation, method="json_schema")
    result = model.invoke([
        ("system", LIVE_EVAL_SYSTEM),
        ("user", "Grading context:\n" + build_grading_context(submission_json)),
    ])
    return result.model_dump()


@st.cache_data(ttl=3600, show_spinner=False)
def live_cohort_brief(table_text: str) -> Dict[str, Any]:
    model = _chat_model(2000).with_structured_output(LiveCohortBrief, method="json_schema")
    result = model.invoke([
        (
            "system",
            "You are the programme lead briefing the PIH hackathon admin. Use only the data provided. "
            "Name teams and quote their numbers. Keep each list item to one sentence.",
        ),
        ("user", table_text),
    ])
    return result.model_dump()


def precomputed_cohort_brief(subs: pd.DataFrame) -> Dict[str, Any]:
    ranked = subs.sort_values("ai_score", ascending=False)
    flagged = 0
    for raw in subs.get("ai_eval_json", pd.Series(dtype=str)).dropna():
        try:
            flagged += sum(1 for c in json.loads(raw).get("claims", []) if c.get("verdict") == "Not in source")
        except Exception:
            pass
    return {
        "headline": f"{len(subs)} teams reviewed. Strongest evidence from the top three; most gaps sit in the bottom three.",
        "top_teams": [f"{r.project_name} (AI {r.ai_score})" for r in ranked.head(3).itertuples()],
        "at_risk_teams": [f"{r.project_name} (AI {r.ai_score})" for r in ranked.tail(3).itertuples()],
        "patterns": [
            f"{flagged} answers across the cohort could not be traced to the source pack.",
            "Teams with the highest correctness scores also have the strongest business framing.",
        ],
        "next_actions": [
            "Ask the lowest-scoring teams to cite the source for each figure they quote.",
            "Re-check numeric claims on the two teams with the most unsupported answers before final marks.",
        ],
    }


def _normalise_marks(raw: Any) -> List[Dict[str, Any]]:
    if isinstance(raw, dict):
        return [{"Criterion": MARK_LABELS.get(k, k), "Suggested (1-4)": v, "Rationale": ""} for k, v in raw.items()]
    return [
        {
            "Criterion": MARK_LABELS.get(m.get("criterion"), m.get("criterion")),
            "Suggested (1-4)": m.get("score"),
            "Rationale": m.get("rationale", ""),
        }
        for m in raw or []
    ]


def render_ai_ask(submission_json: str, context: str, sid: str) -> None:
    st.markdown("**Ask the AI about this team**")
    if not live_ai_enabled():
        st.caption("Live questions need ANTHROPIC_API_KEY. Add it to .env (or Streamlit secrets) to turn this on.")
        return
    history_key = f"ai_chat_{context}_{sid}"
    history = st.session_state.setdefault(history_key, [])
    question = st.text_input(
        "Your question",
        key=f"ai_q_{context}_{sid}",
        placeholder="e.g. Which answers depend on numbers that are not in the source pack?",
    )
    if st.button("Ask", key=f"ai_ask_{context}_{sid}") and question.strip():
        try:
            answer = claude_text(
                ASK_SYSTEM,
                "Grading context:\n" + build_grading_context(submission_json) + "\n\nQuestion: " + question.strip(),
            )
            history.append((question.strip(), answer))
        except Exception as exc:
            st.error(f"Live AI call failed: {exc}")
    for q, a in history[-5:]:
        st.markdown(f"**You:** {q}")
        st.markdown(f"**AI:** {a}")


def render_ai_showcase(row: Any, context: str) -> None:
    """AI evaluation panel: live Claude grading when a key is set, pre-computed replay otherwise."""
    if db_configured():
        return
    raw = row.get("ai_eval_json") if hasattr(row, "get") else None
    if not raw:
        return
    try:
        precomputed = json.loads(raw)
    except Exception:
        return

    sid = str(row.get("submission_id") or "")
    submission_json = row.get("submission_json") or ""
    result_key = f"ai_result_{context}_{sid}"
    live = live_ai_enabled()

    st.markdown('<div class="section-header">AI Evaluation</div>', unsafe_allow_html=True)
    if live:
        st.caption("Live: Claude grades this submission against the source pack.")
    else:
        st.caption("Demo: replays a pre-computed result. Add ANTHROPIC_API_KEY for a live run.")

    if st.button("✨ Run AI evaluation", key=f"ai_showcase_run_{context}_{sid}", type="primary", use_container_width=True):
        steps = [
            "Reading the submitted answers",
            "Matching each answer against the source pack",
            "Grading meaning with Claude" if live else "Grading meaning",
            "Checking claims for unsupported statements",
            "Drafting rubric marks and judge notes",
        ]
        result = precomputed
        with st.status("Running AI evaluation…", expanded=True) as status:
            for step in steps:
                st.write(f"✓ {step}")
                time.sleep(0.4 if live else 0.6)
            if live:
                try:
                    result = live_evaluation(submission_json)
                    status.update(label="AI evaluation complete (live)", state="complete", expanded=False)
                except Exception as exc:
                    st.error(f"Live AI call failed, showing the pre-computed result instead. Details: {exc}")
                    status.update(label="Showing pre-computed result", state="error", expanded=True)
            else:
                status.update(label="AI evaluation complete", state="complete", expanded=False)
        st.session_state[result_key] = result

    result = st.session_state.get(result_key)
    if result:
        st.markdown("**Scorecard**")
        for item in result.get("criteria", []):
            score = int(item.get("score", 0))
            st.caption(f"{item.get('name')} · {score}/100")
            st.progress(max(0, min(100, score)) / 100)

        claims = result.get("claims", [])
        verdict_label = {
            "Supported": "✅ Supported",
            "Partially supported": "🟡 Partially supported",
            "Not in source": "❌ Not in source",
        }
        if claims:
            st.markdown("**Claim check**")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Q#": c.get("q"),
                            "Verdict": verdict_label.get(c.get("verdict"), c.get("verdict")),
                            "Submitted answer": c.get("submitted"),
                            "Source evidence": c.get("evidence"),
                        }
                        for c in claims
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

        marks = _normalise_marks(result.get("suggested_marks"))
        if marks:
            st.markdown("**Suggested marks (for the judge to confirm)**")
            st.dataframe(pd.DataFrame(marks), use_container_width=True, hide_index=True)
        if result.get("suggested_comment"):
            st.info(f"AI note: {result['suggested_comment']}")

    render_ai_ask(submission_json, context, sid)


def render_cohort_ai_brief() -> None:
    """Admin-level brief across all teams: live Claude when a key is set, pre-computed otherwise."""
    if db_configured():
        return
    subs = load_submissions()
    if subs.empty or "ai_score" not in subs.columns:
        return
    st.markdown('<div class="section-header">AI Cohort Brief</div>', unsafe_allow_html=True)
    if live_ai_enabled():
        table = "\n".join(
            f"- {r.get('project_name')} | AI score {r.get('ai_score')} | correctness {r.get('correctness_score')} "
            f"| judge average {r.get('avg_judge_score')} | AI note: {r.get('ai_summary')}"
            for _, r in subs.iterrows()
        )
        if st.button("✨ Generate live cohort brief", key="cohort_live_btn", type="primary"):
            try:
                st.session_state["cohort_brief"] = live_cohort_brief(table)
            except Exception as exc:
                st.error(f"Live brief failed: {exc}")
        brief = st.session_state.get("cohort_brief")
        if not brief:
            st.caption("Claude reads all teams at once and writes the admin brief.")
            return
        st.caption("Live: written by Claude from all teams.")
    else:
        brief = precomputed_cohort_brief(subs)
        st.caption("Pre-computed brief. Add ANTHROPIC_API_KEY to generate a live one.")

    st.markdown(f"**{brief.get('headline', '')}**")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Strongest teams**")
        for item in brief.get("top_teams", []):
            st.markdown(f"- {item}")
        st.markdown("**Patterns**")
        for item in brief.get("patterns", []):
            st.markdown(f"- {item}")
    with col2:
        st.markdown("**Teams needing attention**")
        for item in brief.get("at_risk_teams", []):
            st.markdown(f"- {item}")
        st.markdown("**Next actions**")
        for item in brief.get("next_actions", []):
            st.markdown(f"- {item}")


def render_correctness_assessment(
    submission_json: str,
    stored_summary: str = "",
    stored_score: Any = None,
    submission_id: str = "",
) -> None:
    render_semantic_correctness_section(submission_json, submission_id)


def render_semantic_correctness_section(
    submission_json: str, submission_id: str = "", context: str = "inline", judge_email: str = ""
) -> None:
    """AI (semantic) correctness scoring for the current submission.

    Runs automatically (and is cached per submission) so judges always see a
    meaning-based score without having to trigger it. The LLM judges whether each
    submitted answer matches the correct answer in meaning, not by keyword overlap.
    """
    if not (submission_json or "").strip():
        st.caption("No submitted answers to grade.")
        return

    cache = st.session_state.setdefault("semantic_correctness_cache", {})
    cache_key = f"{submission_id}:{len(submission_json)}:{hash(submission_json)}"

    if cache_key not in cache:
        with st.spinner("AI is grading the answers by meaning…"):
            try:
                cache[cache_key] = compute_semantic_correctness(submission_json)
            except Exception as exc:
                st.error(f"AI scoring failed: {exc}")
                return

    ai_result = cache.get(cache_key)
    if not ai_result:
        return

    ai_score = ai_result.get("score")
    st.metric("AI Semantic Correctness Score", "N/A" if ai_score is None else f"{float(ai_score):.1f}/100")
    if ai_result.get("summary"):
        st.info(ai_result["summary"])

    ai_details = ai_result.get("details", [])
    if ai_details:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Q#": detail["question_number"],
                        "Question": detail.get("question", ""),
                        "Submitted Answer": detail["submitted_answer"],
                        "Correct Answer": detail["correct_answer"],
                        "AI Score": detail["score"],
                        "Verdict": detail.get("verdict", ""),
                        "Reasoning": detail.get("reasoning", ""),
                    }
                    for detail in ai_details
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

    if is_admin_email(judge_email):
        if st.button("Refresh AI Grading", key=f"ai_regrade_{context}_{cache_key}"):
            if db_configured():
                cache.pop(cache_key, None)
                st.rerun()
            else:
                st.info("Demo: AI grading is pre-computed. No live model is called.")


@st.dialog("AI Evaluation Metrics", width="large")
def render_evaluation_dialog(selected: Dict[str, Any]) -> None:
    """Popup that gathers all evaluation metrics for a submission in one place."""
    st.subheader(selected.get("project_name") or "Untitled project")
    st.markdown("#### AI Semantic Correctness")
    render_semantic_correctness_section(
        selected.get("submission_json") or "",
        str(selected.get("submission_id") or ""),
        context="dialog",
    )


def render_floating_eval_button(selected: Dict[str, Any]) -> None:
    """Render a fixed floating button that opens the evaluation metrics popup."""
    st.markdown(
        """
        <style>
            .st-key-floating_eval_btn {
                position: fixed;
                right: 32px;
                bottom: 32px;
                z-index: 1000;
                width: auto;
            }
            .st-key-floating_eval_btn button {
                border-radius: 999px;
                padding: 0.8rem 1.5rem;
                font-weight: 700;
                color: #ffffff;
                border: none;
                background: linear-gradient(135deg, #14b8a6, #0ea5e9);
                box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
            }
            .st-key-floating_eval_btn button:hover {
                filter: brightness(1.08);
                color: #ffffff;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if st.button("📊 View Evaluation", key="floating_eval_btn"):
        render_evaluation_dialog(selected)


def render_screenshots(screenshots_json: str) -> None:
    screenshots = [
        item
        for item in decode_screenshots(screenshots_json)
        if item.get("category", "screenshot") == "screenshot"
    ]
    if not screenshots:
        st.caption("No screenshots submitted.")
        return
    for screenshot in screenshots:
        name = screenshot.get("name", "screenshot")
        encoded = screenshot.get("data_base64", "")
        try:
            image_bytes = base64.b64decode(encoded)
        except Exception:
            st.caption(f"{name}: could not decode image data.")
            continue
        st.image(image_bytes, caption=name, use_container_width=True)


def extract_docx_text(file_bytes: bytes) -> str:
    try:
        with zipfile.ZipFile(BytesIO(file_bytes)) as docx:
            document_xml = docx.read("word/document.xml")
    except Exception:
        return ""

    try:
        root = ET.fromstring(document_xml)
    except Exception:
        return ""

    paragraphs = []
    for paragraph in root.iter():
        if not paragraph.tag.endswith("}p"):
            continue
        text_parts = [
            node.text
            for node in paragraph.iter()
            if node.tag.endswith("}t") and node.text
        ]
        paragraph_text = "".join(text_parts).strip()
        if paragraph_text:
            paragraphs.append(paragraph_text)

    return "\n\n".join(paragraphs)


def render_pdf_preview(file_bytes: bytes, name: str) -> None:
    pdf_base64 = base64.b64encode(file_bytes).decode("ascii")
    title = html.escape(f"Sales brief preview: {name}", quote=True)
    components.html(
        f"""
        <iframe
            title="{title}"
            src="data:application/pdf;base64,{pdf_base64}"
            style="width: 100%; height: 720px; border: 1px solid #d9dee7; border-radius: 8px;"
        ></iframe>
        """,
        height=740,
        scrolling=False,
    )


def render_docx_preview(file_bytes: bytes, name: str) -> None:
    preview_text = extract_docx_text(file_bytes)
    if not preview_text:
        st.warning(f"{name}: DOCX preview could not be generated.")
        return

    st.text_area(
        "Sales brief preview",
        value=preview_text,
        height=560,
        disabled=True,
        label_visibility="collapsed",
        key=f"sales_brief_docx_preview_{name}_{len(file_bytes)}",
    )


def get_sales_brief_bytes(screenshots_json: str) -> Optional[tuple]:
    """Extract first sales brief file as (name, bytes) or return None."""
    sales_briefs = [
        item
        for item in decode_screenshots(screenshots_json)
        if item.get("category") == "sales_brief"
    ]
    if not sales_briefs:
        return None

    sales_brief = sales_briefs[0]
    name = sales_brief.get("name", "sales_brief")
    encoded = sales_brief.get("data_base64", "")
    try:
        file_bytes = base64.b64decode(encoded)
        return (name, file_bytes)
    except Exception:
        return None


def render_sales_brief_upload(screenshots_json: str) -> None:
    sales_briefs = [
        item
        for item in decode_screenshots(screenshots_json)
        if item.get("category") == "sales_brief"
    ]
    if not sales_briefs:
        st.caption("No sales brief file submitted.")
        return

    for sales_brief in sales_briefs:
        name = sales_brief.get("name", "sales_brief")
        encoded = sales_brief.get("data_base64", "")
        try:
            file_bytes = base64.b64decode(encoded)
            file_size = format_file_size(len(file_bytes))
            st.caption(f"📄 {name} ({file_size})")
        except Exception:
            st.caption(f"{name}: could not decode file data.")


def render_public_submission() -> None:
    st.markdown('<div class="main-title">Project Submission</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">Submit your project details, video, JSON output, screenshots, and sales brief for judge review.</div>',
        unsafe_allow_html=True,
    )

    st.caption("Fields marked * are required.")
    participant_template_path = Path(APP_ROOT) / "docs" / "participant_submission_template.json"
    if participant_template_path.exists():
        st.download_button(
            "Download answer JSON template",
            data=participant_template_path.read_bytes(),
            file_name=participant_template_path.name,
            mime="application/json",
            use_container_width=True,
        )

    with st.form("public_submission_form"):
        st.markdown("#### Team and Links")
        c1, c2 = st.columns(2)
        with c1:
            project_name = st.text_input(
                "Team name *",
                help="Use the exact team name shared by the organizers.",
            )
            submitter_name = st.text_input("Your name *")
            submitter_email = st.text_input("Your email *", placeholder="name@company.com")
            submission_url = st.text_input("Prototype or app URL (optional)")
        with c2:
            source_code_url = st.text_input("GitHub / source code URL (optional)")
            video_url = st.text_input(
                "Demo video URL *",
                placeholder="OneDrive, YouTube, Loom, or direct video URL",
                help="Required so judges can verify the working demo.",
            )

        st.markdown("#### Submission Artifacts")
        evidence_col, brief_col = st.columns(2)
        with evidence_col:
            screenshots = st.file_uploader(
                f"Screenshots (optional, max {format_file_size(MAX_SINGLE_SCREENSHOT_BYTES)} each)",
                type=["png", "jpg", "jpeg", "webp"],
                accept_multiple_files=True,
                help=(
                    f"Upload up to {MAX_SCREENSHOTS} compressed screenshots. "
                    f"Each screenshot must be {format_file_size(MAX_SINGLE_SCREENSHOT_BYTES)} or less."
                ),
            )
        with brief_col:
            sales_brief_file = st.file_uploader(
                f"Sales brief / one-pager * (max {format_file_size(MAX_SALES_BRIEF_BYTES)})",
                type=["pdf", "docx", "png", "jpg", "jpeg", "webp"],
                accept_multiple_files=False,
                help=(
                    "Submit the generated sales brief as PDF, DOCX, or image so judges can view it in the portal. "
                    f"Keep it {format_file_size(MAX_SALES_BRIEF_BYTES)} or less."
                ),
            )
        current_upload_bytes = total_uploaded_file_size(screenshots, sales_brief_file)
        st.caption(
            f"File limits: each screenshot <= {format_file_size(MAX_SINGLE_SCREENSHOT_BYTES)}, "
            f"sales brief <= {format_file_size(MAX_SALES_BRIEF_BYTES)}, and all uploads together <= "
            f"{format_file_size(MAX_COMBINED_UPLOAD_BYTES)}. Databricks allows about "
            f"{DATABRICKS_PARAMETER_LIMIT_CHARS:,} characters per insert, and uploaded files expand when stored."
        )
        if current_upload_bytes:
            size_message = (
                f"Selected upload size: {format_file_size(current_upload_bytes)} / "
                f"{format_file_size(MAX_COMBINED_UPLOAD_BYTES)} app limit."
            )
            if current_upload_bytes > MAX_COMBINED_UPLOAD_BYTES:
                st.warning(size_message + " Please compress files or use links before submitting.")
            else:
                st.caption(size_message)

        description = st.text_area(
            "Short project description *",
            height=110,
            placeholder="Briefly describe what your project does and how judges should test it.",
        )

        st.markdown("#### Answer JSON")
        uploaded_json_file = st.file_uploader(
            "Upload completed answer JSON file",
            type=["json"],
            accept_multiple_files=False,
            help="Upload the completed participant_submission_template.json file, or paste the JSON below.",
        )
        submission_json = st.text_area(
            "Or paste completed answer JSON",
            height=220,
            placeholder='{\n  "answers": [\n    {\n      "question_number": 1,\n      "question": "...",\n      "answer": "..."\n    }\n  ]\n}',
            help="Paste the completed participant_submission_template.json content. Judges will see the comparison, not the full raw JSON.",
        )

        submitted = st.form_submit_button("Submit for judging", use_container_width=True)

    if not submitted:
        return

    final_submission_json = submission_json.strip()
    if uploaded_json_file is not None:
        try:
            final_submission_json = uploaded_json_file.getvalue().decode("utf-8").strip()
        except UnicodeDecodeError:
            final_submission_json = ""
            errors = ["Uploaded JSON file must be UTF-8 text."]
        else:
            errors = []
    else:
        errors = []

    if not project_name.strip():
        errors.append("Team name is required. Use the exact team name shared by the organizers.")
    if not submitter_name.strip():
        errors.append("Your name is required.")
    if not submitter_email.strip():
        errors.append("Your email is required.")
    elif not is_email(submitter_email):
        errors.append("Enter a valid email address.")
    if not video_url.strip():
        errors.append("Video URL is required.")
    elif not is_url(video_url):
        errors.append("Video URL must start with http:// or https://.")
    if submission_url.strip() and not is_url(submission_url):
        errors.append("Prototype/app URL must start with http:// or https://.")
    if source_code_url.strip() and not is_url(source_code_url):
        errors.append("GitHub/source code URL must start with http:// or https://.")
    if sales_brief_file is None:
        errors.append("Sales brief / one-pager is required.")
    if not description.strip():
        errors.append("Short project description is required.")
    if len(description) > MAX_TEXT_CHARS:
        errors.append(f"Description must be {MAX_TEXT_CHARS:,} characters or fewer.")
    if not final_submission_json:
        errors.append("Completed answer JSON is required. Upload a JSON file or paste the JSON.")
    if len(final_submission_json) > MAX_JSON_CHARS:
        errors.append(f"JSON payload must be {MAX_JSON_CHARS:,} characters or fewer.")
    if final_submission_json:
        try:
            json.loads(final_submission_json)
        except Exception:
            errors.append("The submitted JSON is not valid JSON.")

    screenshots_json = "[]"
    try:
        screenshots_json = encode_submission_files(screenshots, sales_brief_file)
    except ValueError as exc:
        errors.append(str(exc))

    if errors:
        for error in errors:
            st.error(error)
        return

    try:
        create_submission(
            {
                "project_name": project_name.strip(),
                "submitter_name": submitter_name.strip(),
                "submitter_email": submitter_email.strip(),
                "submission_url": submission_url.strip(),
                "video_url": video_url.strip(),
                "description": combine_description_with_source_link(description, source_code_url),
                "submission_json": final_submission_json,
                "screenshots_json": screenshots_json,
            }
        )
    except ValueError as exc:
        st.error(str(exc))
        return
    except Exception as exc:
        st.error(f"Could not save submission: {exc}")
        return

    st.success("Submission saved. Judges will see it on their dashboard.")
    st.balloons()


DEMO_DATA_PATH = Path(APP_ROOT) / "docs" / "demo_data.json"


def seed_demo_data() -> None:
    """Load fictional judges, teams, allocations and scores into this browser session.

    Only runs in no-database mode. The data is fake and exists so the demo looks populated.
    """
    if db_configured() or st.session_state.get("demo_data_loaded") or not DEMO_DATA_PATH.exists():
        return
    try:
        demo = json.loads(DEMO_DATA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return

    st.session_state.setdefault("local_judges", []).extend(
        {"judge_email": j["judge_email"].lower(), "password": j["password"]} for j in demo.get("judges", [])
    )
    st.session_state.setdefault("local_judge_allocations", []).extend(
        {"judge_email": a["judge_email"].lower(), "submission_id": a["submission_id"]}
        for a in demo.get("allocations", [])
    )
    scores = st.session_state.setdefault("local_judge_scores", {})
    for s in demo.get("scores", []):
        email = s["judge_email"].lower()
        scores[f"{s['submission_id']}:{email}"] = {**s, "judge_email": email}
    st.session_state.setdefault("local_extra_submissions", []).extend(demo.get("submissions", []))

    logins = st.session_state.setdefault("local_judge_logins", {})
    for entry in demo.get("logins", []):
        email = entry["judge_email"].lower()
        logins[email] = {**entry, "judge_email": email}

    # Pre-fill the AI correctness cache so the demo never calls a live LLM.
    # Grades come from comparing each demo answer with the answer key.
    cache = st.session_state.setdefault("semantic_correctness_cache", {})
    key = {str(item["question_number"]): item for item in load_correct_answer_key()}
    for sub in demo.get("submissions", []):
        submission_json = sub.get("submission_json", "")
        if not submission_json:
            continue
        details = []
        for answer in json.loads(submission_json).get("answers", []):
            expected = key.get(str(answer["question_number"]), {})
            correct_text = expected.get("answer", "")
            submitted = answer.get("answer", "")
            if submitted == correct_text:
                score, verdict = 100.0, "Correct"
                reasoning = "The submitted answer matches the key."
            elif submitted and not submitted.startswith("Not confirmed"):
                score, verdict = 50.0, "Partially correct"
                reasoning = "The answer captures part of the key but omits details."
            else:
                score, verdict = 0.0, "Incorrect"
                reasoning = "The answer was not supported by the materials."
            details.append({
                "question_number": answer["question_number"],
                "question": answer.get("question", ""),
                "submitted_answer": submitted,
                "correct_answer": correct_text,
                "score": score,
                "verdict": verdict,
                "reasoning": reasoning,
            })
        overall = round(sum(d["score"] for d in details) / len(details), 1) if details else 0.0
        correct = sum(1 for d in details if d["verdict"] == "Correct")
        partial = sum(1 for d in details if d["verdict"] == "Partially correct")
        result = {
            "score": overall,
            "summary": f"Graded {len(details)} answers by meaning: {correct} fully correct, {partial} partially correct.",
            "details": details,
        }
        cache[f"{sub['submission_id']}:{len(submission_json)}:{hash(submission_json)}"] = result

    st.session_state["demo_data_loaded"] = True


def render_login() -> None:
    st.markdown('<div class="main-title">Judge Portal</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">Sign in with your Blend360 email to access the Judge Portal or Admin Dashboard.</div>',
        unsafe_allow_html=True,
    )
    with st.form("judge_login_form"):
        email = st.text_input("Company email", placeholder="Saisrisatya.Padala@blend360.com")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in", use_container_width=True)
    if submitted:
        normalized_email = email.strip().lower()
        error_message = None

        if not is_company_email(normalized_email):
            error_message = "Use a Blend360 company email address."
        else:
            admin_credentials = load_admin_credentials()
            judge_credentials = load_judge_credentials()

            if admin_credentials and normalized_email in admin_credentials:
                if password != admin_credentials[normalized_email]:
                    error_message = "Incorrect password."
                else:
                    st.session_state["judge_email"] = normalized_email
                    st.session_state["judge_logged_in"] = True
                    st.rerun()
            elif judge_credentials and normalized_email in judge_credentials:
                if password != judge_credentials[normalized_email]:
                    error_message = "Incorrect password."
                else:
                    st.session_state["judge_email"] = normalized_email
                    st.session_state["judge_logged_in"] = True
                    st.rerun()
            elif admin_credentials or judge_credentials:
                error_message = "This email is not registered. Ask the admin to add you."
            else:
                if password != PORTAL_PASSWORD:
                    error_message = "Incorrect password."
                else:
                    st.session_state["judge_email"] = normalized_email
                    st.session_state["judge_logged_in"] = True
                    st.rerun()

        if error_message:
            st.error(error_message)


def show_video_or_link(video_url: str) -> None:
    if not video_url:
        st.caption("No video URL submitted.")
        return
    st.link_button("Open demo video", video_url, use_container_width=True)


def format_optional_number(value: Any, suffix: str = "", decimals: int = 1) -> str:
    try:
        if pd.isna(value):
            return "N/A"
        return f"{float(value):.{decimals}f}{suffix}"
    except (TypeError, ValueError):
        return "N/A"


def render_llm_fallback_status_sidebar() -> None:
    openai_key_set = bool(get_secret("OPENAI_API_KEY").strip())
    anthropic_key_set = bool(get_secret("ANTHROPIC_API_KEY").strip())
    st.sidebar.caption(
        "LLM fallback: OpenAI first, Anthropic second. "
        f"OpenAI key: {'present' if openai_key_set else 'missing'}; "
        f"Anthropic key: {'present' if anthropic_key_set else 'missing'}."
    )


def render_admin_dashboard(judge_email: str) -> None:
    if not is_admin_email(judge_email):
        st.error("Admin dashboard access is restricted.")
        return

    st.markdown('<div class="main-title">Admin Dashboard</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">Monitor judge logins, review completion, project rankings, and all saved scorecards.</div>',
        unsafe_allow_html=True,
    )

    render_starter_warehouse_sidebar()
    if st.sidebar.button("Refresh admin data", use_container_width=True):
        load_submissions.clear()
        load_all_judge_scores.clear()
        st.rerun()

    if st.sidebar.button("⚡ Batch Compute All AI Scores", use_container_width=True):
        if db_configured():
            st.session_state["start_batch_ai_compute"] = True
        else:
            st.sidebar.info("Demo: AI scores are pre-computed. No live model is called.")

    auto_refresh = st.sidebar.toggle("Auto-refresh admin", value=False)
    if auto_refresh:
        try:
            from streamlit_autorefresh import st_autorefresh

            st_autorefresh(interval=30000, key="admin_dashboard_autorefresh")
        except Exception:
            st.sidebar.caption("Auto-refresh package is unavailable in this environment.")


    login_tracking_error = st.session_state.get("login_tracking_error")
    if login_tracking_error:
        st.warning(f"Judge login tracking could not be saved: {login_tracking_error}")

    render_warehouse_wait_notice()

    try:
        submissions = load_submissions()
    except Exception as exc:
        st.error(f"Could not load submissions from Databricks: {exc}")
        submissions = local_submissions()

    try:
        scores = load_all_judge_scores()
    except Exception as exc:
        st.error(f"Could not load judge scores: {exc}")
        scores = empty_score_details()

    project_scores = build_project_score_table(submissions, scores)
    judge_activity = build_judge_activity_table(scores, len(submissions))

    total_submissions = len(submissions)
    total_judges = len(judge_activity)
    logged_in_judges = (
        int((pd.to_numeric(judge_activity["Login Count"], errors="coerce").fillna(0) > 0).sum())
        if not judge_activity.empty and "Login Count" in judge_activity.columns
        else 0
    )
    completed_reviews = (
        int(judge_activity["Reviews Completed"].sum())
        if not judge_activity.empty and "Reviews Completed" in judge_activity.columns
        else 0
    )
    if (
        not judge_activity.empty
        and "Projects Assigned" in judge_activity.columns
        and judge_activity["Projects Assigned"].sum() > 0
    ):
        judges_complete = int(
            (
                (judge_activity["Projects Assigned"] > 0)
                & (judge_activity["Reviews Completed"] >= judge_activity["Projects Assigned"])
            ).sum()
        )
    else:
        judges_complete = (
            int((judge_activity["Reviews Completed"] >= total_submissions).sum())
            if total_submissions and not judge_activity.empty
            else 0
        )
    scored_projects = (
        int((project_scores["Reviews Completed"] > 0).sum())
        if not project_scores.empty and "Reviews Completed" in project_scores.columns
        else 0
    )
    avg_score = pd.to_numeric(scores.get("total_score"), errors="coerce").mean() if not scores.empty else np.nan

    kpi_cols = st.columns(5)
    kpi_cols[0].metric("Submissions", total_submissions)
    kpi_cols[1].metric("Judges Logged In", logged_in_judges)
    kpi_cols[2].metric("Completed Reviews", completed_reviews)
    kpi_cols[3].metric("Judges Complete", f"{judges_complete}/{total_judges}")
    kpi_cols[4].metric("Avg Score /20", format_optional_number(avg_score))

    st.markdown('<div class="section-header">Final Rankings — 60% Judges + 40% AI Semantic Score</div>', unsafe_allow_html=True)
    st.caption(
        "Final Score = 60% × average judge score (scaled to 100) + 40% × AI semantic correctness score. "
        "Missing scores count as 0 — run '⚡ Batch Compute All AI Scores' and ensure judges finish reviews for accurate rankings."
    )
    if project_scores.empty:
        st.caption("No submissions available yet.")
    else:
        ranking = project_scores[
            ["Member / Team", "Submitter", "Avg Score /20", "AI Semantic Score /100", "Reviews Completed"]
        ].copy()
        ranking["Judge Score /100"] = (
            pd.to_numeric(ranking["Avg Score /20"], errors="coerce") / PIH_SCORE_MAX * 100.0
        ).round(1)
        ranking["AI Semantic Score /100"] = pd.to_numeric(
            ranking["AI Semantic Score /100"], errors="coerce"
        ).round(1)

        ranking["Final Score /100"] = (
            0.6 * ranking["Judge Score /100"].fillna(0.0)
            + 0.4 * ranking["AI Semantic Score /100"].fillna(0.0)
        ).round(1)
        ranking = ranking.sort_values(
            ["Final Score /100", "Judge Score /100", "Member / Team"],
            ascending=[False, False, True],
        ).reset_index(drop=True)
        ranking.insert(0, "Rank", range(1, len(ranking) + 1))
        st.dataframe(
            ranking[
                [
                    "Rank",
                    "Member / Team",
                    "Submitter",
                    "Judge Score /100",
                    "AI Semantic Score /100",
                    "Final Score /100",
                    "Reviews Completed",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )

    st.markdown('<div class="section-header">Member / Team Scoreboard</div>', unsafe_allow_html=True)
    project_display = project_scores.copy()
    if not project_display.empty:
        project_display["AI Semantic Score /100"] = pd.to_numeric(
            project_display["AI Semantic Score /100"],
            errors="coerce",
        ).round(1)
        project_display["Total Score"] = pd.to_numeric(project_display["Total Score"], errors="coerce").round(1)
        project_display["Avg Score /20"] = pd.to_numeric(project_display["Avg Score /20"], errors="coerce").round(1)
    st.dataframe(project_display, use_container_width=True, hide_index=True)
    if total_submissions and scored_projects < total_submissions:
        st.caption(f"{scored_projects}/{total_submissions} member/team submissions have at least one judge score.")

    st.markdown('<div class="section-header">AI Semantic Correctness - Review & Refresh</div>', unsafe_allow_html=True)
    st.caption("View and refresh AI semantic correctness scores for individual projects.")

    ai_scores_visible = judges_can_see_ai_scores()
    toggle_value = st.toggle(
        "Show AI scores to judges",
        value=ai_scores_visible,
        help="When on, judges see the AI Semantic Correctness section for their assigned projects. Stored in Databricks, applies to all judges.",
        key="show_ai_scores_toggle",
    )
    if toggle_value != ai_scores_visible:
        if save_app_setting("show_ai_scores_to_judges", "true" if toggle_value else "false"):
            st.success(f"✅ Judges can {'now' if toggle_value else 'no longer'} see AI scores.")
            st.rerun()

    if not submissions.empty:
        project_options = submissions[submissions["submission_json"].notna() & (submissions["submission_json"] != "")].copy()
        if not project_options.empty:
            selected_project_name = st.selectbox(
                "Select a project to review/refresh AI score:",
                project_options["project_name"].unique(),
                key="admin_project_select"
            )

            if selected_project_name:
                project_submissions = project_options[project_options["project_name"] == selected_project_name]
                if not project_submissions.empty:
                    selected_submission = project_submissions.iloc[0]
                    submission_json = selected_submission.get("submission_json") or ""

                    col1, col2 = st.columns([3, 1])
                    with col1:
                        st.write(f"**Project:** {selected_project_name}")
                        st.write(f"**Submitter:** {selected_submission.get('submitter_name') or 'Unknown'}")

                    with col2:
                        if st.button("Refresh AI Score", key="admin_refresh_ai_score", use_container_width=True):
                            if db_configured():
                                st.session_state.setdefault("semantic_correctness_cache", {}).clear()
                                st.success("Cache cleared. Score will be recalculated on refresh.")
                                st.rerun()
                            else:
                                st.info("Demo: AI scores are pre-computed. No live model is called.")

                    st.markdown("---")
                    st.markdown("#### AI Semantic Correctness Evaluation")
                    render_semantic_correctness_section(
                        submission_json,
                        str(selected_submission.get("submission_id") or ""),
                        context="admin",
                        judge_email=judge_email
                    )
                    render_ai_showcase(selected_submission, context="admin")
        else:
            st.info("No submissions with JSON payloads available yet.")
    else:
        st.info("No submissions available yet.")

    st.markdown('<div class="section-header">Judge Management</div>', unsafe_allow_html=True)
    st.caption("Add, edit, or remove judge credentials.")

    judge_mgmt_col1, judge_mgmt_col2 = st.columns(2)

    with judge_mgmt_col1:
        with st.form("add_judge_form"):
            st.subheader("Add New Judge")
            new_judge_email = st.text_input("Judge Email:", placeholder="judge@example.com").strip().lower()
            new_judge_password = st.text_input("Password:", type="password", placeholder="Enter password")
            if st.form_submit_button("Add Judge", use_container_width=True):
                if new_judge_email and new_judge_password:
                    current_judges = load_judge_credentials()
                    if new_judge_email in current_judges:
                        st.error(f"⚠️ Judge {new_judge_email} already exists. Use 'Remove Judge' to delete first, or update password directly.")
                    elif save_judge_credentials(new_judge_email, new_judge_password):
                        st.success(f"✅ Judge {new_judge_email} added successfully!")
                        st.rerun()
                    else:
                        st.error("Failed to add judge.")
                else:
                    st.error("Please enter both email and password.")

    with judge_mgmt_col2:
        st.subheader("Remove Judge")
        current_judges = load_judge_credentials()
        if current_judges:
            judge_to_delete = st.selectbox("Select judge to remove:", list(current_judges.keys()), key="delete_judge_select")
            if st.button("Remove Judge", use_container_width=True):
                if delete_judge_credentials(judge_to_delete):
                    st.success(f"✅ Judge {judge_to_delete} removed.")
                    st.rerun()
                else:
                    st.error("Failed to remove judge.")
        else:
            st.caption("No judges configured yet.")

    st.markdown("**Current Judges:**")
    current_judges = load_judge_credentials()
    if current_judges:
        judges_df = pd.DataFrame([{"Email": email} for email in current_judges.keys()])
        st.dataframe(judges_df, use_container_width=True, hide_index=True)
    else:
        st.caption("No judges configured.")

    st.markdown('<div class="section-header">Project Allocation to Judges</div>', unsafe_allow_html=True)
    st.caption("Assign projects to specific judges. Judges will only see their assigned projects.")

    if not submissions.empty and current_judges:
        # A project can only be assigned to one judge: hide already-assigned projects.
        all_allocated_ids = {str(sid) for sid in load_judge_allocations()}
        unassigned_submissions = submissions[
            ~submissions["submission_id"].astype(str).isin(all_allocated_ids)
        ]

        alloc_col1, alloc_col2 = st.columns(2)

        with alloc_col1:
            selected_judge = st.selectbox("Select Judge:", list(current_judges.keys()), key="alloc_judge_select")

        with alloc_col2:
            if unassigned_submissions.empty:
                selected_project = None
                st.selectbox("Select Project:", ["All projects are already assigned"], disabled=True, key="alloc_project_select_empty")
            else:
                selected_project = st.selectbox(
                    "Select Project:",
                    unassigned_submissions["project_name"].unique(),
                    key="alloc_project_select"
                )

        if st.button("Assign Project to Judge", use_container_width=True, disabled=selected_project is None):
            project_submission = unassigned_submissions[unassigned_submissions["project_name"] == selected_project]
            if not project_submission.empty:
                submission_id = str(project_submission.iloc[0]["submission_id"])
                try:
                    if save_judge_allocation(selected_judge, submission_id):
                        st.success(f"✅ {selected_project} assigned to {selected_judge}")
                        st.rerun()
                    else:
                        st.error("Failed to assign project. Check database connection.")
                except Exception as e:
                    st.error(f"Error assigning project: {str(e)}")
            else:
                st.error("Project not found in submissions.")

        st.markdown("**Remove Assigned Project:**")
        remove_col1, remove_col2 = st.columns(2)
        with remove_col1:
            remove_judge = st.selectbox("Judge:", list(current_judges.keys()), key="remove_alloc_judge_select")
        judge_allocated_ids = [str(sid) for sid in load_judge_allocations(remove_judge)]
        judge_projects = submissions[submissions["submission_id"].astype(str).isin(judge_allocated_ids)]
        with remove_col2:
            if judge_projects.empty:
                remove_project = None
                st.selectbox("Assigned Project:", ["No projects assigned"], disabled=True, key="remove_alloc_project_empty")
            else:
                remove_project = st.selectbox(
                    "Assigned Project:",
                    judge_projects["project_name"].unique(),
                    key="remove_alloc_project_select"
                )
        if st.button("Remove Assignment", use_container_width=True, disabled=remove_project is None):
            remove_submission = judge_projects[judge_projects["project_name"] == remove_project]
            if not remove_submission.empty:
                remove_submission_id = str(remove_submission.iloc[0]["submission_id"])
                if delete_judge_allocation(remove_judge, remove_submission_id):
                    st.success(f"✅ Removed {remove_project} from {remove_judge}")
                    st.rerun()
                else:
                    st.error("Failed to remove assignment.")

        st.markdown("**Current Allocations by Judge:**")
        all_judges = list(current_judges.keys())
        for judge_email in all_judges:
            allocated_submission_ids = load_judge_allocations(judge_email)
            if allocated_submission_ids:
                allocated_projects = submissions[
                    submissions["submission_id"].astype(str).isin([str(sid) for sid in allocated_submission_ids])
                ]
                if not allocated_projects.empty:
                    st.write(f"**{judge_email}:**")
                    st.dataframe(
                        allocated_projects[["project_name", "submitter_name"]].rename(columns={
                            "project_name": "Project",
                            "submitter_name": "Submitter"
                        }),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.caption(f"{judge_email}: Allocated IDs don't match any projects")
            else:
                st.caption(f"{judge_email}: No projects assigned")

    elif not current_judges:
        st.info("Add judges first using the Judge Management section above.")
    else:
        st.info("No submissions available.")

    st.markdown('<div class="section-header">Judge Review Completion</div>', unsafe_allow_html=True)
    judge_display = judge_activity.copy()
    if not judge_display.empty:
        judge_display["Completion %"] = pd.to_numeric(judge_display["Completion %"], errors="coerce").round(1)
        judge_display["Total Score Awarded"] = pd.to_numeric(
            judge_display["Total Score Awarded"], errors="coerce"
        ).round(1)
        judge_display["Avg Score /20"] = pd.to_numeric(judge_display["Avg Score /20"], errors="coerce").round(1)
    st.dataframe(
        judge_display,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Completion %": st.column_config.ProgressColumn(
                "Completion %",
                min_value=0,
                max_value=100,
                format="%.1f%%",
            )
        },
    )

    st.markdown('<div class="section-header">All Judge Scorecards</div>', unsafe_allow_html=True)
    if scores.empty:
        st.caption("No judge scorecards have been saved yet.")
        return

    score_rows = scores.copy()
    score_rows["judge_email"] = score_rows["judge_email"].fillna("").astype(str)
    score_rows["project_name"] = score_rows["project_name"].fillna("Untitled project").astype(str)
    score_rows["total_score"] = pd.to_numeric(score_rows["total_score"], errors="coerce")

    filter_cols = st.columns(2)
    with filter_cols[0]:
        selected_judges = st.multiselect(
            "Filter judges",
            sorted([judge for judge in score_rows["judge_email"].dropna().unique() if judge]),
        )
    with filter_cols[1]:
        selected_projects = st.multiselect(
            "Filter members / teams",
            sorted([project for project in score_rows["project_name"].dropna().unique() if project]),
        )

    if selected_judges:
        score_rows = score_rows[score_rows["judge_email"].isin(selected_judges)]
    if selected_projects:
        score_rows = score_rows[score_rows["project_name"].isin(selected_projects)]

    score_display = score_rows.rename(
        columns={
            "judge_email": "Judge",
            "project_name": "Member / Team",
            "submitter_name": "Submitter",
            "accuracy": "Creativity",
            "completeness": "Grounded Answers",
            "presentation": "Gap Capture",
            "business_impact": "Usability",
            "technical_quality": "Impact",
            "total_score": "Total /20",
            "comments": "Comments",
            "updated_at": "Updated",
        }
    )
    display_columns = [
        "Judge",
        "Member / Team",
        "Submitter",
        "Total /20",
        "Creativity",
        "Grounded Answers",
        "Gap Capture",
        "Usability",
        "Impact",
        "Comments",
        "Updated",
    ]
    existing_columns = [column for column in display_columns if column in score_display.columns]
    st.dataframe(
        score_display[existing_columns].sort_values(
            ["Updated", "Judge"],
            ascending=[False, True],
            na_position="last",
        ),
        use_container_width=True,
        hide_index=True,
    )

    if st.session_state.get("start_batch_ai_compute"):
        st.markdown('<div class="section-header">Batch AI Semantic Correctness Computation</div>', unsafe_allow_html=True)
        st.info(
            "Computing AI semantic correctness scores for all submissions. "
            "This may take several minutes (1-2 minutes per 30 submissions). Scores will be saved to Databricks."
        )

        progress_bar = st.progress(0)
        status_text = st.empty()

        to_process = submissions[submissions["submission_json"].notna() & (submissions["submission_json"] != "")].copy()
        total = len(to_process)

        if total == 0:
            st.warning("No submissions with JSON payloads to process.")
        else:
            computed = 0
            skipped = 0

            for idx, (_, submission) in enumerate(to_process.iterrows()):
                submission_id = str(submission.get("submission_id") or "")
                project_name = submission.get("project_name") or "Untitled"
                submission_json = submission.get("submission_json") or ""

                status_text.text(f"Computing {idx + 1}/{total}: {project_name}...")
                progress_bar.progress((idx + 1) / total)

                try:
                    ai_result = compute_semantic_correctness(submission_json)
                    if ai_result and ai_result.get("score") is not None:
                        update_ai_result(
                            submission_id,
                            float(ai_result["score"]),
                            ai_result.get("summary", "")
                        )
                        computed += 1
                    else:
                        skipped += 1
                except Exception as e:
                    st.warning(f"Error computing score for {project_name}: {str(e)[:100]}")
                    skipped += 1

            load_submissions.clear()
            load_all_judge_scores.clear()

            st.session_state.pop("start_batch_ai_compute", None)
            st.success(
                f"✅ Batch computation complete! Computed {computed} scores, skipped {skipped}. "
                f"Scores saved to Databricks. Judges will see instant scores on next view."
            )
            st.rerun()


def render_submission_quality_dashboard(judge_email: str) -> None:
    st.sidebar.markdown("## Live Submission Data")
    render_llm_fallback_status_sidebar()
    render_starter_warehouse_sidebar()
    if st.sidebar.button("Refresh dashboard", use_container_width=True):
        load_submissions.clear()
        load_all_judge_scores.clear()
        st.rerun()


    st.markdown('<div class="main-title">Project Intelligence Hub (PIH)</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">Live submission, judge review, and scoring monitor.</div>',
        unsafe_allow_html=True,
    )

    render_warehouse_wait_notice()

    try:
        submissions = load_submissions()
    except Exception as exc:
        st.error(f"Could not load submissions from Databricks: {exc}")
        submissions = local_submissions()

    try:
        scores = load_all_judge_scores()
    except Exception as exc:
        st.error(f"Could not load judge scores: {exc}")
        scores = empty_score_details()

    project_scores = build_project_score_table(submissions, scores)
    judge_activity = build_judge_activity_table(scores, len(submissions))

    total_submissions = len(submissions)
    scored_submissions = (
        int((project_scores["Reviews Completed"] > 0).sum())
        if not project_scores.empty and "Reviews Completed" in project_scores.columns
        else 0
    )
    pending_first_review = max(total_submissions - scored_submissions, 0)
    judges_logged_in = (
        int((pd.to_numeric(judge_activity["Login Count"], errors="coerce").fillna(0) > 0).sum())
        if not judge_activity.empty and "Login Count" in judge_activity.columns
        else 0
    )
    completed_reviews = (
        int(judge_activity["Reviews Completed"].sum())
        if not judge_activity.empty and "Reviews Completed" in judge_activity.columns
        else 0
    )
    avg_judge_score = (
        pd.to_numeric(scores.get("total_score"), errors="coerce").mean()
        if not scores.empty
        else np.nan
    )
    overall_quality = avg_judge_score / PIH_SCORE_MAX * 100.0 if not pd.isna(avg_judge_score) else np.nan
    overall_source = "Avg judge score scaled to 100"

    metric_cols = st.columns(5)
    with metric_cols[0]:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">Overall System Quality</div>
                <div class="metric-value">{format_optional_number(overall_quality)}</div>
                <div class="metric-delta delta-positive">{overall_source}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with metric_cols[1]:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">Members Submitted</div>
                <div class="metric-value">{total_submissions}</div>
                <div class="metric-delta delta-positive">Real submission rows</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with metric_cols[2]:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">Judges Logged In</div>
                <div class="metric-value">{judges_logged_in}</div>
                <div class="metric-delta delta-positive">Tracked judge logins</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with metric_cols[3]:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">Completed Reviews</div>
                <div class="metric-value">{completed_reviews}</div>
                <div class="metric-delta delta-positive">Saved judge scorecards</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with metric_cols[4]:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">Avg Judge Score</div>
                <div class="metric-value">{format_optional_number(avg_judge_score)}</div>
                <div class="metric-delta delta-positive">Out of {PIH_SCORE_MAX}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    tab_overview, tab_details, tab_judges = st.tabs(
        ["Overview & Trends", "Deep-Dive Metrics", "Judge Monitoring"]
    )

    with tab_overview:
        g_col1, g_col2 = st.columns([1, 1])
        with g_col1:
            st.markdown('<div class="section-header">Submission Review Status</div>', unsafe_allow_html=True)
            status_df = pd.DataFrame(
                [
                    {"Metric": "Submitted", "Count": total_submissions},
                    {"Metric": "Scored", "Count": scored_submissions},
                    {"Metric": "Pending First Review", "Count": pending_first_review},
                    {"Metric": "Completed Reviews", "Count": completed_reviews},
                    {"Metric": "Judges Logged In", "Count": judges_logged_in},
                ]
            )
            fig_status = px.bar(
                status_df,
                x="Metric",
                y="Count",
                text="Count",
                color="Metric",
                color_discrete_sequence=["#14b8a6", "#3b82f6", "#f59e0b", "#8b5cf6", "#10b981"],
            )
            fig_status.update_layout(
                showlegend=False,
                margin=dict(l=20, r=20, t=10, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig_status, use_container_width=True)

        with g_col2:
            st.markdown('<div class="section-header">Judge Score Trend</div>', unsafe_allow_html=True)
            if project_scores.empty:
                st.info("No submissions are available yet.")
            else:
                trend_df = project_scores.copy()
                trend_df["Avg Judge Score /100"] = (
                    pd.to_numeric(trend_df["Avg Score /20"], errors="coerce") / PIH_SCORE_MAX * 100.0
                )
                trend_df = trend_df[["Member / Team", "Avg Judge Score /100"]].dropna()
                if trend_df.empty:
                    st.info("No judge scores have been recorded yet.")
                else:
                    fig_trend = px.line(
                        trend_df,
                        x="Member / Team",
                        y="Avg Judge Score /100",
                        markers=True,
                        color_discrete_sequence=["#3b82f6"],
                    )
                    fig_trend.update_layout(
                        yaxis=dict(range=[0, 105]),
                        margin=dict(l=20, r=20, t=10, b=20),
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                    )
                    st.plotly_chart(fig_trend, use_container_width=True)

    with tab_details:
        st.markdown('<div class="section-header">Member / Team Scoreboard</div>', unsafe_allow_html=True)
        project_display = project_scores.copy()
        if not project_display.empty:
            project_display["AI Semantic Score /100"] = pd.to_numeric(
                project_display["AI Semantic Score /100"],
                errors="coerce",
            ).round(1)
            project_display["Total Score"] = pd.to_numeric(project_display["Total Score"], errors="coerce").round(1)
            project_display["Avg Score /20"] = pd.to_numeric(project_display["Avg Score /20"], errors="coerce").round(1)
        st.dataframe(project_display, use_container_width=True, hide_index=True)

        st.markdown('<div class="section-header">All Judge Scorecards</div>', unsafe_allow_html=True)
        if scores.empty:
            st.caption("No judge scorecards have been saved yet.")
        else:
            score_display = scores.copy().rename(
                columns={
                    "judge_email": "Judge",
                    "project_name": "Member / Team",
                    "submitter_name": "Submitter",
                    "accuracy": "Creativity",
                    "completeness": "Grounded Answers",
                    "presentation": "Gap Capture",
                    "business_impact": "Usability",
                    "technical_quality": "Impact",
                    "total_score": "Total /20",
                    "comments": "Comments",
                    "updated_at": "Updated",
                }
            )
            display_columns = [
                "Judge",
                "Member / Team",
                "Submitter",
                "Total /20",
                "Creativity",
                "Grounded Answers",
                "Gap Capture",
                "Usability",
                "Impact",
                "Comments",
                "Updated",
            ]
            st.dataframe(
                score_display[[column for column in display_columns if column in score_display.columns]],
                use_container_width=True,
                hide_index=True,
            )

    with tab_judges:
        st.markdown('<div class="section-header">Judge Review Completion</div>', unsafe_allow_html=True)
        judge_display = judge_activity.copy()
        if not judge_display.empty:
            judge_display["Completion %"] = pd.to_numeric(judge_display["Completion %"], errors="coerce").round(1)
            judge_display["Total Score Awarded"] = pd.to_numeric(
                judge_display["Total Score Awarded"], errors="coerce"
            ).round(1)
            judge_display["Avg Score /20"] = pd.to_numeric(judge_display["Avg Score /20"], errors="coerce").round(1)
        st.dataframe(
            judge_display,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Completion %": st.column_config.ProgressColumn(
                    "Completion %",
                    min_value=0,
                    max_value=100,
                    format="%.1f%%",
                )
            },
        )

        if total_submissions:
            st.caption(
                f"{scored_submissions}/{total_submissions} submitted member/team entries have at least one saved judge score."
            )


def render_judge_portal(judge_email: str) -> None:
    render_hackathon_scoring_guide()
    st.markdown('<div class="main-title">Judge Portal</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">Review PIH hackathon submissions using the five-criteria, 20-point scorecard.</div>',
        unsafe_allow_html=True,
    )

    selected_review_id = st.session_state.get("selected_review_submission_id")
    auto_refresh = st.sidebar.toggle("Auto-refresh list", value=False)
    if auto_refresh and not selected_review_id:
        try:
            from streamlit_autorefresh import st_autorefresh

            st_autorefresh(interval=30000, key="judge_portal_autorefresh")
        except Exception:
            st.sidebar.caption("Auto-refresh package is unavailable in this environment.")

    render_llm_fallback_status_sidebar()
    render_starter_warehouse_sidebar()


    if st.sidebar.button("Refresh data", use_container_width=True):
        load_submissions.clear()
        st.rerun()

    render_warehouse_wait_notice()


    try:
        submissions = load_submissions()
    except Exception as exc:
        st.error(f"Could not load submissions from Databricks: {exc}")
        submissions = local_submissions()

    allocated_submission_ids = load_judge_allocations(judge_email)

    if allocated_submission_ids:
        submissions = submissions[
            submissions["submission_id"].astype(str).isin([str(sid) for sid in allocated_submission_ids])
        ]
        st.info(f"📋 You are assigned to {len(submissions)} project(s).")
    elif not db_configured() and is_admin_email(judge_email):
        st.info("📋 Admin preview: showing all demo projects.")
    else:
        st.warning("❌ No projects assigned to you. Please contact the admin to assign projects.")
        st.stop()

    try:
        my_reviews = load_my_review_summary(judge_email)
    except Exception:
        my_reviews = pd.DataFrame(columns=["submission_id", "total_score", "updated_at"])

    visible_submission_ids = set(
        submissions.get("submission_id", pd.Series(dtype=str)).dropna().astype(str).tolist()
    )
    if not my_reviews.empty and "submission_id" in my_reviews.columns:
        my_reviews = my_reviews[my_reviews["submission_id"].astype(str).isin(visible_submission_ids)]

    reviewed_ids = set(my_reviews.get("submission_id", pd.Series(dtype=str)).dropna().astype(str).tolist())
    my_score_by_submission = {}
    if not my_reviews.empty:
        for review in my_reviews.to_dict("records"):
            my_score_by_submission[str(review.get("submission_id"))] = review

    total_submissions = len(submissions)
    reviewed_submissions = len(reviewed_ids)
    pending_submissions = max(total_submissions - reviewed_submissions, 0)

    kpi1, kpi2, kpi3 = st.columns(3)
    kpi1.metric("Submitted", total_submissions)
    kpi2.metric("Reviewed", reviewed_submissions)
    kpi3.metric("Pending", pending_submissions)

    if submissions.empty:
        st.info("No project submissions are available yet.")
        return

    if selected_review_id:
        selected_rows = submissions[submissions["submission_id"] == selected_review_id]
        if selected_rows.empty:
            st.session_state.pop("selected_review_submission_id", None)
            st.warning("That submission is no longer available.")
            st.rerun()
        selected_id = selected_review_id
        selected = selected_rows.iloc[0].to_dict()

        # Top navigation and status bar
        top_col1, top_col2 = st.columns([0.1, 0.9])
        with top_col1:
            if st.button("← Back", use_container_width=True, key="back_to_list"):
                st.session_state.pop("selected_review_submission_id", None)
                st.rerun()
        with top_col2:
            review = my_score_by_submission.get(selected_id)
            if review:
                st.success(f"You reviewed this project. Your score: {float(review.get('total_score') or 0):.1f}/20")
            else:
                st.info("You have not reviewed this project yet.")

        # Three action buttons at top
        action_cols = st.columns(3)
        with action_cols[0]:
            if selected.get("video_url"):
                st.link_button("▶ Open video", selected["video_url"], use_container_width=True)
            else:
                st.button("▶ Open video", disabled=True, use_container_width=True)
        with action_cols[1]:
            brief_data = get_sales_brief_bytes(selected.get("screenshots_json") or "")
            if brief_data:
                name, file_bytes = brief_data
                st.download_button(
                    "📄 Open one-pager",
                    data=file_bytes,
                    file_name=name,
                    use_container_width=True,
                )
            else:
                st.button("📄 Open one-pager", disabled=True, use_container_width=True)
        with action_cols[2]:
            if selected.get("submission_url"):
                st.link_button("🔗 Open prototype", selected["submission_url"], use_container_width=True)
            else:
                st.button("🔗 Open prototype", disabled=True, use_container_width=True)

        st.divider()
        show_ai_to_this_user = is_admin_email(judge_email) or judges_can_see_ai_scores()
        if show_ai_to_this_user:
            render_floating_eval_button(selected)
    else:
        st.markdown('<div class="section-header">All Submissions</div>', unsafe_allow_html=True)
        filter_col, status_col = st.columns([0.65, 0.35])
        with filter_col:
            search_text = st.text_input("Search projects", placeholder="Search by project, submitter, or status")
        with status_col:
            status_filter = st.radio(
                "Review status",
                ["All", "Pending", "Reviewed"],
                index=0,
                horizontal=True,
            )

        filtered = submissions.copy()
        if search_text.strip():
            needle = search_text.strip().lower()
            searchable = (
                filtered["project_name"].fillna("")
                + " "
                + filtered["submitter_name"].fillna("")
                + " "
                + filtered["status"].fillna("")
            ).str.lower()
            filtered = filtered[searchable.str.contains(re.escape(needle), na=False)]
        if status_filter == "Pending":
            filtered = filtered[~filtered["submission_id"].astype(str).isin(reviewed_ids)]
        elif status_filter == "Reviewed":
            filtered = filtered[filtered["submission_id"].astype(str).isin(reviewed_ids)]

        if filtered.empty:
            st.info("No submissions match the current filters.")
            return

        for _, row in filtered.iterrows():
            submission_id = str(row["submission_id"])
            reviewed = submission_id in reviewed_ids
            ai_value = row.get("ai_score")
            avg_judge = row.get("avg_judge_score")
            with st.container(border=True):
                top_cols = st.columns([0.6, 0.2, 0.2])
                with top_cols[0]:
                    st.subheader(row.get("project_name") or "Untitled project")
                    if is_admin_email(judge_email):
                        st.caption(f"{row.get('submitter_name') or 'Unknown submitter'} | {row.get('status') or 'submitted'}")
                    else:
                        st.caption(f"{row.get('status') or 'submitted'}")
                    description = row.get("description") or ""
                    if description:
                        st.write(description[:240] + ("..." if len(description) > 240 else ""))
                with top_cols[1]:
                    st.metric("Judge Avg /20", "N/A" if pd.isna(avg_judge) else f"{float(avg_judge):.1f}")
                with top_cols[2]:
                    badge_class = "review-status-reviewed" if reviewed else "review-status-pending"
                    badge_label = "Reviewed" if reviewed else "Pending"
                    st.markdown(
                        f'<div class="review-status-badge {badge_class}">{badge_label}</div>',
                        unsafe_allow_html=True,
                    )
                    if st.button("Review", key=f"review_{submission_id}", use_container_width=True):
                        st.session_state["selected_review_submission_id"] = submission_id
                        st.rerun()
        return

    detail_col, score_col = st.columns([1.1, 0.9])
    with detail_col:
        st.markdown('<div class="section-header">Submission</div>', unsafe_allow_html=True)
        st.subheader(selected.get("project_name") or "Untitled project")
        if is_admin_email(judge_email):
            st.caption(f"Submitter: {selected.get('submitter_name') or 'Unknown'}")
        st.write(selected.get("description") or "No description submitted.")

        submission_json = selected.get("submission_json") or ""
        question_count = detect_question_count(submission_json)
        if question_count == 20:
            st.warning(
                "⚠️ **Non-Compliant Submission:** This team submitted only 20 questions instead of the required 30. "
                "The submission will be scored using the 20-question answer key. "
                "Note: All teams were instructed to submit 30 questions."
            )

        st.markdown('<div class="section-header">Submitted JSON</div>', unsafe_allow_html=True)
        render_submission_json(submission_json)

        if show_ai_to_this_user:
            st.markdown('<div class="section-header">AI Semantic Correctness</div>', unsafe_allow_html=True)
            render_correctness_assessment(
                selected.get("submission_json") or "",
                selected.get("correctness_summary") or "",
                selected.get("correctness_score"),
                submission_id=str(selected.get("submission_id") or ""),
            )

        render_ai_showcase(selected, context="judge")

        st.markdown('<div class="section-header">Sales Brief / One-Pager</div>', unsafe_allow_html=True)
        render_sales_brief_upload(selected.get("screenshots_json") or "")

        st.markdown('<div class="section-header">Screenshots</div>', unsafe_allow_html=True)
        render_screenshots(selected.get("screenshots_json") or "")

    with score_col:
        st.markdown('<div class="section-header">Your Marks</div>', unsafe_allow_html=True)
        st.caption("PIH Hackathon scorecard: five criteria, 1-4 points each, 20 points total.")
        st.caption("Scale: 1 Underachieving · 2 Average · 3 Proficient · 4 Exceptional")
        current_score = load_my_score(selected_id, judge_email)
        with st.form("judge_score_form"):
            score_values = {}
            for field in PIH_SCORE_FIELDS:
                score_values[field["storage_key"]] = st.slider(
                    field["display"],
                    1,
                    4,
                    coerce_pih_score(current_score[field["storage_key"]]),
                    1,
                    help=field["help"],
                )
                with st.expander(f"Scoring guide — {field['display']}"):
                    for level in (1, 2, 3, 4):
                        st.markdown(
                            f"**{level} · {PIH_SCORE_LEVEL_NAMES[level]}** — {field['levels'][level]}"
                        )
            total_preview = pih_total_score(score_values)
            st.metric("Total score", f"{total_preview:.0f}/20")
            comments = st.text_area("Comments", value=current_score.get("comments") or "", height=140)
            if st.form_submit_button("Save marks", use_container_width=True):
                try:
                    save_judge_score(
                        selected_id,
                        judge_email,
                        {
                            **score_values,
                            "comments": comments,
                        },
                    )
                    st.success("Marks saved.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not save marks: {exc}")

        st.markdown('<div class="section-header">Judge Responses</div>', unsafe_allow_html=True)
        try:
            scores_df = load_scores(selected_id)
            if scores_df.empty:
                st.caption("No judge responses yet.")
            else:
                st.dataframe(format_judge_scores_for_display(scores_df), use_container_width=True, hide_index=True)
        except Exception as exc:
            st.error(f"Could not load judge responses: {exc}")


requested_page = str(st.query_params.get("page", "judge")).lower()

# Redirect old submission page to judge portal
if requested_page == "submit":
    requested_page = "judge"

seed_demo_data()


def render_demo_banner() -> None:
    st.markdown(
        '<div style="background:#fff3cd;color:#664d03;border:1px solid #ffe69c;border-radius:8px;'
        'padding:8px 14px;margin-bottom:12px;font-weight:600;">'
        'DEMO</div>',
        unsafe_allow_html=True,
    )


def _demo_identities() -> dict:
    """Admin entry plus one entry per demo judge, read from docs/demo_data.json."""
    identities = {"Admin dashboard (full access)": ADMIN_JUDGE_EMAIL}
    try:
        judges = json.loads(DEMO_DATA_PATH.read_text(encoding="utf-8")).get("judges", [])
    except Exception:
        judges = []
    for index, judge in enumerate(judges, 1):
        identities[f"Judge {index} ({judge['name']})"] = judge["judge_email"].lower()
    return identities


DEMO_IDENTITIES = _demo_identities()


def render_demo_entry() -> None:
    """No-password entry for the demo: pick who you are and go in."""
    st.markdown('<div class="main-title">Judge Portal</div>', unsafe_allow_html=True)
    render_demo_banner()
    choice = st.selectbox("Continue as", list(DEMO_IDENTITIES.keys()), key="demo_identity")
    if st.button("Enter demo", type="primary", use_container_width=True):
        st.session_state["judge_email"] = DEMO_IDENTITIES[choice]
        st.session_state["judge_logged_in"] = True
        st.rerun()


if not st.session_state.get("judge_logged_in"):
    if db_configured():
        render_login()
    else:
        render_demo_entry()
    st.stop()

if not db_configured():
    render_demo_banner()

judge_email = st.session_state["judge_email"]

if not st.session_state.get("judge_login_recorded"):
    sql_server_working = False
    try:
        import threading
        def record_login_with_timeout():
            try:
                record_judge_login(judge_email)
                return True
            except Exception:
                return False

        thread = threading.Thread(target=record_login_with_timeout, daemon=True)
        thread.start()
        # Fire-and-forget: don't block the login on Databricks login tracking.
        thread.join(timeout=0.5)
        sql_server_working = not st.session_state.get("login_tracking_error")
        st.session_state.pop("login_tracking_error", None)
    except Exception as exc:
        st.session_state["login_tracking_error"] = str(exc)
        sql_server_working = False

    st.session_state["judge_login_recorded"] = True
    st.session_state["sql_server_working"] = sql_server_working

st.sidebar.markdown(f"Signed in as `{judge_email}`")
if db_configured() and not st.session_state.get("sql_server_working", False):
    st.sidebar.warning("⏳ SQL Server is starting up. Please wait 3-4 minutes for full features to be available.")
if st.sidebar.button("Log out", use_container_width=True):
    st.session_state.clear()
    st.rerun()

view_options = ["Judge Portal"]
if is_admin_email(judge_email):
    view_options.append("Admin Dashboard")
view_options.append("AI Evaluation Dashboard")

default_view = "Judge Portal"
if requested_page == "admin" and "Admin Dashboard" in view_options:
    default_view = "Admin Dashboard"
elif requested_page in {"ai", "dashboard", "evaluation"}:
    default_view = "AI Evaluation Dashboard"

portal_view = st.sidebar.radio(
    "View",
    view_options,
    index=view_options.index(default_view),
)

if portal_view == "Judge Portal":
    render_judge_portal(judge_email)
    st.stop()

if portal_view == "Admin Dashboard":
    render_admin_dashboard(judge_email)
    st.stop()

if portal_view == "AI Evaluation Dashboard":
    render_submission_quality_dashboard(judge_email)
    render_cohort_ai_brief()
    st.stop()

