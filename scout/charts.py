"""Small HTML charts for the web UI.

Plain HTML rather than a chart library: Streamlit downloads its chart code only when
the first chart appears, and that late download can fail (for example while the app is
redeploying) and leave an error where the chart should be. Every value is printed as
text, so nothing depends on colour or hover.
"""
from html import escape

from .ui.style import ACCENT, INK, MONO, SECONDARY, TRACK


def _text(value: str) -> str:
    """Names come from job adverts, so they are shown as text, never as markup."""
    return escape(str(value)).replace("$", "&#36;")


def ranked_bars(rows: list[dict]) -> str:
    """Horizontal bars, largest first. `rows` have name, value and label."""
    top = max(row["value"] for row in rows) or 1
    out = []
    for row in rows:
        name, label = _text(row["name"]), _text(row["label"])
        out.append(
            f'<div title="{name}: {label}" style="margin-bottom:12px">'
            f'<div style="display:flex;justify-content:space-between;gap:12px;font-size:14px">'
            f'<span style="overflow-wrap:anywhere">{name}</span>'
            f'<span style="white-space:nowrap;color:{SECONDARY};font-family:{MONO};font-size:13px">{label}</span></div>'
            f'<div style="height:8px;border-radius:2px;background:{TRACK}">'
            f'<div style="height:8px;width:{100 * row["value"] / top:.1f}%;min-width:3px;'
            f'border-radius:2px;background:{ACCENT}"></div></div></div>')
    return f'<div style="margin-bottom:8px">{"".join(out)}</div>'


def columns(rows: list[dict]) -> str:
    """Vertical bars in time order. `rows` have name (axis label) and value (a count)."""
    top = max(row["value"] for row in rows) or 1
    bars = "".join(
        f'<div title="Week of {_text(row["name"])}: {row["value"]}" style="flex:1;min-width:0;'
        f'display:flex;flex-direction:column;justify-content:flex-end;text-align:center">'
        f'<span style="font-size:12px;color:{SECONDARY};font-family:{MONO}">{row["value"]}</span>'
        f'<div style="height:{100 * row["value"] / top:.0f}px;border-radius:2px 4px 0 0;'
        f'background:{ACCENT}"></div></div>' for row in rows)
    return (f'<div style="margin-bottom:8px"><div style="display:flex;gap:4px;height:124px;'
            f'align-items:stretch">{bars}</div>'
            f'<div style="display:flex;justify-content:space-between;border-top:1px solid {TRACK};'
            f'padding-top:4px;font-size:12px;color:{SECONDARY}">'
            f'<span>Week of {_text(rows[0]["name"])}</span>'
            f'<span>Week of {_text(rows[-1]["name"])}</span></div></div>')


def salary_band(band: dict[str, float], currency: str) -> str:
    """Middle 50% of advertised pay as a range bar, with the median marked."""
    pad = (band["p75"] - band["p25"]) * 0.3 or band["median"] * 0.1
    low = max(band["p25"] - pad, 0)
    span = (band["p75"] + pad) - low or 1

    def at(value: float) -> float:
        return 100 * (value - low) / span

    title = _text(f"{currency} {band['p25']:,.0f} to {band['p75']:,.0f}, "
                  f"median {band['median']:,.0f}")
    ends = "".join(f'<span><span style="color:{SECONDARY}">{label}</span><br>'
                   f'<b style="font-family:{MONO}">{band[key]:,.0f}</b></span>' for label, key in
                   (("25th percentile", "p25"), ("Median", "median"), ("75th percentile", "p75")))
    return (
        f'<div title="{title}" style="margin:8px 0 12px">'
        f'<div style="position:relative;height:24px;border-radius:3px;background:{TRACK}">'
        f'<div style="position:absolute;top:4px;bottom:4px;left:{at(band["p25"]):.1f}%;'
        f'width:{at(band["p75"]) - at(band["p25"]):.1f}%;min-width:4px;border-radius:2px;'
        f'background:{ACCENT}"></div>'
        f'<div style="position:absolute;top:-4px;bottom:-4px;width:4px;margin-left:-2px;'
        f'border-radius:2px;left:{at(band["median"]):.1f}%;background:{INK}"></div></div>'
        f'<div style="display:flex;justify-content:space-between;text-align:center;'
        f'margin-top:8px;font-size:13px">{ends}</div></div>')
