""" Settings: the only module that reads the environment. A variable already set wins over .env.

Setting                       Values; default                   What it does
ANTHROPIC_API_KEY              a key; none                       required for Claude API
MODEL                          a model name; claude-haiku-5-5     the Claude model asked
DATA_DIR                       a path; data                      the JSON data file
MONGODB_URI                    a connection string; none         set: the data lives in MongoDB
WEB_SEARCH                     true, false; false                enables Claude's web search tool
LANGFUSE_PUBLIC_KEY             a key; none                       with the secret key: tracing on
LANGFUSE_SECRET_KEY             a key; none                       with the public key: tracing on
LANGFUSE_TRACING_ENABLED        true, false; true                 false: no tracing, even with keys
LANGFUSE_BASE_URL               a URL; https://cloud.langfuse.com the Langfuse region or server
LANGFUSE_TRACING_ENVIRONMENT    a name; default                   a tag on every trace, to filter
TRACE_CONTENT                   true, false; false                true: traces hold what the user,
                                                                  the model and the tools wrote

Set in code, below: EFFORT, MAX_ROUNDS, EMBED_MODEL, the limits. """


"""Settings: the only module that reads the environment.
A variable already set wins over .env.
"""

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

API_KEY = os.getenv("ANTHROPIC_API_KEY")
MODEL = os.getenv("MODEL", "claude-haiku-5-5")

EMBED_MODEL = "gemini-embedding-2" ### ?????
EMBED_DIMENSIONS = 768

EFFORT: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
MAX_ROUNDS = 10  # tool rounds for one message

DATA_DIR = ROOT / os.getenv("DATA_DIR", "data")
MONGODB_URI = os.getenv("MONGODB_URI", "")

WEB_SEARCH = os.getenv("WEB_SEARCH", "false").lower() == "true"
DEFAULT_CURRENCY = "EUR"

# Code-side limits (verify.py): what a plan may hold.
MAX_ITEM_COST = 5000.0
MAX_UPLOAD_BYTES = 5_000_000

LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")
LANGFUSE_BASE_URL = os.getenv(
    "LANGFUSE_BASE_URL", "https://cloud.langfuse.com"
)
LANGFUSE_ENVIRONMENT = os.getenv(
    "LANGFUSE_TRACING_ENVIRONMENT", "default"
)

TRACING = bool(LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY) and (
    os.getenv("LANGFUSE_TRACING_ENABLED", "true").lower() != "false"
)

TRACE_CONTENT = os.getenv("TRACE_CONTENT", "false").lower() == "true"
