"""Central configuration. All values are environment-overridable."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("FINTRUST_DATA_DIR", BASE_DIR / "data"))
POLICY_DIR = Path(os.getenv("FINTRUST_POLICY_DIR", DATA_DIR / "policies"))
SEED_FILE = Path(os.getenv("FINTRUST_SEED_FILE", DATA_DIR / "seed_data.json"))
DB_PATH = Path(os.getenv("FINTRUST_DB_PATH", DATA_DIR / "fintrust.db"))

# GenAI provider: "heuristic" (offline deterministic default) or "gemini".
LLM_PROVIDER = os.getenv("FINTRUST_LLM_PROVIDER", "heuristic")
GEMINI_MODEL = os.getenv("FINTRUST_GEMINI_MODEL", "gemini-2.0-flash")

# Simple credential map for the demo deployment. Roles: customer, analyst, admin.
API_KEYS = {
    "cust-key-1024": {"user_id": "CUST-1024", "role": "customer"},
    "cust-key-2048": {"user_id": "CUST-2048", "role": "customer"},
    "analyst-key-1": {"user_id": "ANALYST-MEERA", "role": "analyst"},
    "analyst-key-2": {"user_id": "ANALYST-RAHUL", "role": "analyst"},
    "admin-key": {"user_id": "ADMIN", "role": "admin"},
}

# Policy retrieval: abstain when the best lexical score is below this.
POLICY_SCORE_THRESHOLD = float(os.getenv("FINTRUST_POLICY_THRESHOLD", "0.05"))
POLICY_TOP_K = int(os.getenv("FINTRUST_POLICY_TOP_K", "3"))
