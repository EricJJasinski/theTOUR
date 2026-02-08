"""
Configuration for DataGolf API access and ETL settings.
"""
import os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

# API Configuration
API_KEY = os.getenv("MY_API_KEY")
BASE_URL = "https://feeds.datagolf.com"

# Validate API key is set
if not API_KEY:
    raise ValueError(
        "MY_API_KEY not found in environment. "
        "Create a .env file with MY_API_KEY=your_key"
    )

# Project paths
PROJECT_ROOT = Path(__file__).parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "golf_betting.db"

# ETL Settings
# Include current season and next season so the weekly board can show
# active/upcoming tournaments.
CURRENT_YEAR = datetime.now().year
SEASONS = list(range(2019, CURRENT_YEAR + 2))
TOUR = "pga"
SPORTSBOOK = "draftkings"
MARKETS = ["win", "top_5", "top_10", "top_20", "make_cut"]

# Rate limiting (be nice to the API)
REQUEST_DELAY_SECONDS = 0.5

# Logging
import logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)
