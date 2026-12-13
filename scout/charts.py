"""Small HTML charts for the web UI.

Plain HTML rather than a chart library: Streamlit downloads its chart code only when
the first chart appears, and that late download can fail (for example while the app is
redeploying) and leave an error where the chart should be. Colours are validated for
contrast and colour-blind separation in both themes.
"""
from html import escape

PALETTE = {
    "light": {"bar": "#2a62d6", "accent": "#00918a", "track": "#e2e9f6",
              "ordinal": ["#1f479c", "#4a75d0", "#80a3e6"]},
    "dark": {"bar": "#4f86f0", "accent": "#1f9e9a", "track": "#1d2a45",
             "ordinal": ["#9dbcf5", "#4f7fd6", "#2b4f94"]},
}


def _text(value: str) -> str:
    """Names come from job adverts, so they are shown as text, never as markup."""
    return escape(str(value)).replace("$", "&#36;")


def ranked_bars(rows: list[dict], mode: str) -> str:
    """Horizontal bars, largest first. `rows` have name, value and label."""
    top = max(row["value"] for row in rows) or 1
    colour = PALETTE[mode]["bar"]
    out = []
    for row in rows:
        name, label = _text(row["name"]), _text(row["label"])
        out.append(
            f'<div title="{name}: {label}" style="margin-bottom:0.6rem">'
            f'<div style="display:flex;justify-content:space-between;gap:0.75rem;font-size:0.9rem">'
            f'<span style="overflow-wrap:anywhere">{name}</span>'
            f'<span style="white-space:nowrap;opacity:0.75">{label}</span></div>'
            f'<div style="height:8px;width:{100 * row["value"] / top:.1f}%;min-width:3px;'
            f'border-radius:4px;background:{colour}"></div></div>')
    return f'<div>{"".join(out)}</div>'


def salary_band(band: dict[str, float], currency: str, mode: str) -> str:
    """Middle 50% of advertised pay as a range bar, with the median marked."""
    pad = (band["p75"] - band["p25"]) * 0.3 or band["median"] * 0.1
    low = max(band["p25"] - pad, 0)
    span = (band["p75"] + pad) - low or 1

    def at(value: float) -> float:
        return 100 * (value - low) / span

    c = PALETTE[mode]
    title = _text(f"{currency} {band['p25']:,.0f} to {band['p75']:,.0f}, "
                  f"median {band['median']:,.0f}")
    ends = "".join(f"<span>{label}<br><b>{band[key]:,.0f}</b></span>" for label, key in
                   (("25th percentile", "p25"), ("Median", "median"), ("75th percentile", "p75")))
    return (
        f'<div title="{title}" style="margin:0.5rem 0 1rem">'
        f'<div style="position:relative;height:28px;border-radius:6px;background:{c["track"]}">'
        f'<div style="position:absolute;top:4px;bottom:4px;left:{at(band["p25"]):.1f}%;'
        f'width:{at(band["p75"]) - at(band["p25"]):.1f}%;min-width:4px;border-radius:4px;'
        f'background:{c["bar"]}"></div>'
        f'<div style="position:absolute;top:-4px;bottom:-4px;width:5px;margin-left:-2px;'
        f'border-radius:3px;left:{at(band["median"]):.1f}%;background:{c["accent"]}"></div></div>'
        f'<div style="display:flex;justify-content:space-between;text-align:center;'
        f'margin-top:0.5rem;font-size:0.85rem">{ends}</div></div>')


def freshness(recent_pct: float, stale_pct: float, recent_days: int, stale_days: int,
              mode: str) -> str:
    """One stacked bar: how old the adverts are. The key below carries the shares."""
    shares = [recent_pct, max(100 - recent_pct - stale_pct, 0), stale_pct]
    ages = [f"0-{recent_days} days", f"{recent_days + 1}-{stale_days} days",
            f"Over {stale_days} days"]
    parts, key = [], []
    for age, share, colour in zip(ages, shares, PALETTE[mode]["ordinal"]):
        if share > 0:
            parts.append(f'<div title="{age}: {share:.0f}%" style="flex:{share} 1 0;'
                         f'background:{colour}"></div>')
        key.append(f'<div style="font-size:0.9rem"><span style="display:inline-block;width:10px;'
                   f'height:10px;margin-right:0.5rem;background:{colour}"></span>'
                   f'{age}: {share:.0f}%</div>')
    return (f'<div style="margin-bottom:1rem"><div style="display:flex;gap:2px;height:24px;'
            f'margin-bottom:0.75rem">{"".join(parts)}</div>{"".join(key)}</div>')
