"""Design tokens, and the little CSS the theme file cannot express."""
import streamlit as st

TEXT = "#202B36"
SECONDARY = "#5B6B80"  # text-safe shade of #64748B
MUTED = "#94A3B8"  # decoration only: too light for text
TEAL = "#176B66"
BLUE = "#356B91"
BORDER = "#E2E8F0"
SURFACE = "#FFFFFF"
TRACK = "#EDF1F5"

# Cards and panels are containers whose key starts with "card" or "panel"; Streamlit
# publishes that key as a CSS class, which is a supported hook. The data-testid rules
# fail harmlessly if Streamlit ever renames those parts.
CSS = f"""<style>
[class*="st-key-card"], [class*="st-key-panel"] details {{ background: {SURFACE}; }}
[data-testid="stMetricLabel"] p {{ white-space: normal !important; }}
[data-testid="stCaptionContainer"] {{ color: {SECONDARY}; opacity: 1; }}
[data-testid="stMainBlockContainer"] {{ max-width: 1120px; padding-top: 3.5rem; }}
</style>"""


def apply() -> None:
    st.html(CSS)


def card(key: str, **kwargs):
    """A white, bordered surface."""
    return st.container(border=True, key=f"card-{key}", **kwargs)


def panel(key: str):
    """A white surface for an expander, which already draws its own border."""
    return st.container(key=f"panel-{key}")


def plain(text: str) -> str:
    """Show text literally: advert and model text must not turn into markup."""
    for char in "\\`*_[]<>$|#~":
        text = text.replace(char, "\\" + char)
    return text
