"""Settings: the only module that reads the environment. A variable already set wins over .env.

Setting                       Values; default                   What it does
PROVIDER                      google, anthropic; anthropic      the LLM API that answers
MODEL                         a model name; MODELS below        the model asked
GOOGLE_API_KEY                a key; none                       needed with google
ANTHROPIC_API_KEY             a key; none                       needed with anthropic
DATA_DIR                      a path; data                      the data folder
MONGODB_URI                   a connection string; none         set: the data lives in MongoDB
WEB_SEARCH                    true, false; true                Claude only: its web search tool
LANGFUSE_PUBLIC_KEY           a key; none                       with the secret key: tracing on
LANGFUSE_SECRET_KEY           a key; none                       with the public key: tracing on
LANGFUSE_TRACING_ENABLED      true, false; true                 false: no tracing, even with keys
LANGFUSE_BASE_URL             a URL; https://cloud.langfuse.com the Langfuse region or server
LANGFUSE_TRACING_ENVIRONMENT  a name; default                   a tag on every trace, to filter
TRACE_CONTENT                 true, false; false                true: traces hold what the user,
                                                                the model and the tools wrote

Set in code, below: EFFORT, MAX_ROUNDS, the limits.
"""

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT / ".env")

PROVIDER = os.getenv("PROVIDER", "anthropic").strip().lower()

if PROVIDER not in ("google", "anthropic"):
    raise ValueError(f"PROVIDER must be google or anthropic, not {PROVIDER!r}. Fix it in .env.")

KEY_NAME = {"google": "GOOGLE_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}[PROVIDER]
API_KEY = os.getenv(KEY_NAME)

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
MODELS = {"google": "gemini-3.5-flash-lite", "anthropic": "claude-haiku-5-5"}
MODEL = os.getenv("MODEL", MODELS[PROVIDER])

EFFORT: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
MAX_ROUNDS = 10  # tool rounds for one message

# Rolling summarisation of the conversation (Claude only: history.py).
SUMMARY_AFTER_TURNS = 10  # summarise when more turns than this are kept
SUMMARY_KEEP_TURNS = 4  # the latest turns, always sent word for word
SUMMARY_AFTER_CHARS = 60_000  # or sooner, when the history is this long (about 15k tokens)
SUMMARY_MIN_TURNS = 3  # the fewest turns worth summarising for length alone
SUMMARY_RESULT_CHARS = 1_500  # how much of one tool result the summariser reads
DATA_DIR = ROOT / os.getenv("DATA_DIR", "data")

MONGODB_URI = os.getenv("MONGODB_URI", "")
WEB_SEARCH = os.getenv("WEB_SEARCH", "true").lower() == "true"
DEFAULT_CURRENCY = "EUR"

# Code-side limits (verify.py): what a plan may hold.
MAX_ITEM_COST = 5000.0
MAX_UPLOAD_BYTES = 5_000_000
MAX_DOC_CHARS = 50_000  # how much of one document read_document returns

LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")
LANGFUSE_BASE_URL = os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com")
LANGFUSE_ENVIRONMENT = os.getenv("LANGFUSE_TRACING_ENVIRONMENT", "default")
TRACING = bool(LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY) and (
    os.getenv("LANGFUSE_TRACING_ENABLED", "true").lower() != "false"
)
TRACE_CONTENT = os.getenv("TRACE_CONTENT", "false").lower() == "true"
TRACE_RETENTION = os.getenv("TRACE_RETENTION", "")
CONTACT = os.getenv("CONTACT_EMAIL") or "the project team"
