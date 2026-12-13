"""Settings from the environment, plus the fixed limits of the agent."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

MAX_CLARIFY_ROUNDS = 2
MAX_RETRIES = 2  # broaden-and-refetch attempts
MIN_RELEVANT = 30  # fewer relevant postings than this triggers broadening
TARGET_POSTINGS = 250
BATCH_SIZE = 50
MIN_SKILL_POSTINGS = 3  # rarer skills are noise, not a finding
INITIAL_DAYS = 60
BROADENED_DAYS = 90
BROADENED_RADIUS_KM = 100
MAX_SEARCH_CALLS = 4  # tool calls honoured per round
MAX_SEARCH_ROUNDS = 2  # the model sees round 1 results before deciding on more
MIN_DAYS = 7  # narrowest date window the model may ask for

# Country code -> currency, for the markets Adzuna covers.
COUNTRIES = {
    "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL", "ca": "CAD", "ch": "CHF",
    "de": "EUR", "es": "EUR", "fr": "EUR", "gb": "GBP", "in": "INR", "it": "EUR",
    "mx": "MXN", "nl": "EUR", "nz": "NZD", "pl": "PLN", "sg": "SGD", "us": "USD",
    "za": "ZAR",
}

COUNTRY_NAMES = {
    "at": "Austria", "au": "Australia", "be": "Belgium", "br": "Brazil", "ca": "Canada",
    "ch": "Switzerland", "de": "Germany", "es": "Spain", "fr": "France",
    "gb": "United Kingdom", "in": "India", "it": "Italy", "mx": "Mexico",
    "nl": "Netherlands", "nz": "New Zealand", "pl": "Poland", "sg": "Singapore",
    "us": "United States", "za": "South Africa",
}
# Words people type in the location box that mean "no particular place".
ANYWHERE = {"remote", "anywhere", "wfh", "work from home"}


def default_country() -> str:
    """Market searched for a remote role when no country or place is given."""
    code = (os.getenv("SCOUT_DEFAULT_COUNTRY") or "in").strip().lower()
    return code if code in COUNTRIES else "in"


@dataclass
class Settings:
    google_api_key: str
    adzuna_app_id: str
    adzuna_app_key: str
    model: str
    fallback_model: str
    llm_rpm: float
    adzuna_interval: float

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            google_api_key=os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY", ""),
            adzuna_app_id=os.getenv("ADZUNA_APP_ID", ""),
            adzuna_app_key=os.getenv("ADZUNA_APP_KEY", ""),
            model=os.getenv("SCOUT_MODEL") or "gemini-3.5-flash-lite",
            fallback_model=os.getenv("SCOUT_FALLBACK_MODEL") or "gemini-3.1-flash-lite",
            llm_rpm=float(os.getenv("SCOUT_LLM_RPM") or 10),
            adzuna_interval=float(os.getenv("SCOUT_ADZUNA_INTERVAL") or 2.5),
        )

    def missing_keys(self) -> list[str]:
        wanted = {
            "GOOGLE_API_KEY": self.google_api_key,
            "ADZUNA_APP_ID": self.adzuna_app_id,
            "ADZUNA_APP_KEY": self.adzuna_app_key,
        }
        return [name for name, value in wanted.items() if not value]
