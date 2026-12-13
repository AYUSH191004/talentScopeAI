"""Design tokens, and the little CSS the theme file cannot express."""
import streamlit as st

INK = "#0C1B2A"  # navy frame and strongest marks
TEXT = "#14222F"
SECONDARY = "#4E6077"
ACCENT = "#1F52C4"  # actions and chart bars
ICE = "#63D8CB"  # highlight on navy only: too light on white
BORDER = "#D3DCE6"
SURFACE = "#FFFFFF"
TRACK = "#E7ECF3"
MONO = "'IBM Plex Mono', ui-monospace, monospace"

# Cards, panels, sections and the masthead are containers with a key; Streamlit publishes
# that key as a CSS class, which is a supported hook. The data-testid rules fail
# harmlessly if Streamlit ever renames those parts.
CSS = f"""<style>
[data-testid="stMainBlockContainer"] {{ max-width: 1120px; padding-top: 3.5rem; }}
[data-testid="stCaptionContainer"] {{ color: {SECONDARY}; opacity: 1; }}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {{ color: #93A7BC; }}
[data-testid="stSidebar"] ol li::marker {{ color: {ICE}; font-family: {MONO}; }}

.st-key-masthead {{ background: {INK}; border-radius: 6px; padding: 22px 28px 14px;
    border-bottom: 3px solid {ICE}; }}
.st-key-masthead h1 {{ color: #FFFFFF; padding: 0; letter-spacing: -0.01em; }}
.st-key-masthead p {{ color: #C9D6E3; }}
.st-key-masthead strong {{ color: {ICE}; font-family: {MONO}; font-weight: 500;
    font-size: 13px; letter-spacing: 0.1em; text-transform: uppercase; }}

[class*="st-key-card"], [class*="st-key-panel"] details {{ background: {SURFACE}; }}
[class*="st-key-card"] {{ box-shadow: 0 1px 2px rgba(12, 27, 42, 0.06); }}
[class*="st-key-card"] h3 {{ padding-top: 0; }}
[class*="st-key-section"] {{ border-top: 2px solid {INK}; margin-top: 10px; }}
[class*="st-key-section"] h3 {{ padding: 10px 0 6px; }}
.st-key-card-summary {{ border-left: 4px solid {ACCENT}; }}
[class*="st-key-card-kpi"] {{ border-top: 3px solid {INK}; }}
[class*="st-key-card-intro"] {{ border-top: 3px solid {ACCENT}; }}
[data-testid="stMetricLabel"] p {{ white-space: normal !important; color: {SECONDARY};
    font-size: 12px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; }}
[data-testid="stMetricValue"] {{ font-family: {MONO}; letter-spacing: -0.02em; }}
[data-testid="stFormSubmitButton"] button {{ padding-left: 28px; padding-right: 28px; }}
</style>"""


def apply() -> None:
    st.html(CSS)


def card(key: str, **kwargs):
    """A white, bordered surface."""
    return st.container(border=True, key=f"card-{key}", **kwargs)


def panel(key: str):
    """A white surface for an expander, which already draws its own border."""
    return st.container(key=f"panel-{key}")


def section(title: str) -> None:
    """A ruled section heading."""
    with st.container(key="section-" + title.lower().replace(" ", "-")):
        st.subheader(title, anchor=False)


def plain(text: str) -> str:
    """Show text literally: advert and model text must not turn into markup."""
    for char in "\\`*_[]<>$|#~":
        text = text.replace(char, "\\" + char)
    return text
