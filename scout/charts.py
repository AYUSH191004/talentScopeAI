"""Altair charts for the web UI. Colours are validated per light and dark theme."""
import altair as alt

PALETTE = {
    "light": {"bar": "#2a62d6", "accent": "#00918a", "ordinal": ["#1f479c", "#4a75d0", "#80a3e6"],
              "surface": "#f6f8fc"},
    "dark": {"bar": "#4f86f0", "accent": "#1f9e9a", "ordinal": ["#9dbcf5", "#4f7fd6", "#2b4f94"],
             "surface": "#0e1626"},
}


def ranked_bars(rows: list[dict], value_title: str, mode: str) -> alt.LayerChart:
    """Horizontal bars, largest first. `rows` have name, value and label.

    Every bar carries its value, so there is no value axis to take up room.
    """
    base = alt.Chart(alt.Data(values=rows)).encode(
        y=alt.Y("name:N", sort=None, title=None, axis=alt.Axis(labelLimit=220)),
        x=alt.X("value:Q", title=None, axis=None,
                scale=alt.Scale(domain=[0, max(r["value"] for r in rows) * 1.25])),
        tooltip=[alt.Tooltip("name:N", title="Name"), alt.Tooltip("label:N", title=value_title)],
    )
    bars = base.mark_bar(color=PALETTE[mode]["bar"], cornerRadiusEnd=4, height=18)
    labels = base.mark_text(align="left", dx=6, color="gray").encode(text="label:N")
    return (bars + labels).properties(height=34 * len(rows) + 16)


def salary_band(band: dict[str, float], currency: str, mode: str) -> alt.LayerChart:
    """Middle 50% of advertised pay as a range bar, with the median marked."""
    pad = (band["p75"] - band["p25"]) * 0.35 or band["median"] * 0.1
    scale = alt.Scale(domain=[max(band["p25"] - pad, 0), band["p75"] + pad], zero=False)
    data = alt.Data(values=[{**band, "row": "Pay"}])
    tooltip = [alt.Tooltip("p25:Q", title=f"25th percentile ({currency})", format=",.0f"),
               alt.Tooltip("median:Q", title=f"Median ({currency})", format=",.0f"),
               alt.Tooltip("p75:Q", title=f"75th percentile ({currency})", format=",.0f")]
    bar = alt.Chart(data).mark_bar(color=PALETTE[mode]["bar"], height=22, cornerRadius=4).encode(
        x=alt.X("p25:Q", scale=scale, title=f"Annual pay, {currency}",
                axis=alt.Axis(format="~s", tickCount=5)),
        x2="p75:Q", y=alt.Y("row:N", title=None, axis=None), tooltip=tooltip)
    median = alt.Chart(data).mark_tick(
        color=PALETTE[mode]["accent"], thickness=5, size=40).encode(
        x=alt.X("median:Q", scale=scale), y=alt.Y("row:N", axis=None), tooltip=tooltip)
    return (bar + median).properties(height=120)


def freshness(recent_pct: float, stale_pct: float, recent_days: int, stale_days: int,
              mode: str) -> alt.Chart:
    """One stacked bar: how old the adverts are. The legend carries the shares."""
    shares = [recent_pct, max(100 - recent_pct - stale_pct, 0), stale_pct]
    ages = [f"0-{recent_days} days", f"{recent_days + 1}-{stale_days} days",
            f"Over {stale_days} days"]
    names = [f"{age}: {share:.0f}%" for age, share in zip(ages, shares)]
    rows = [{"age": n, "share": s, "order": i} for i, (n, s) in enumerate(zip(names, shares))]
    return alt.Chart(alt.Data(values=rows)).mark_bar(
        height=28, stroke=PALETTE[mode]["surface"], strokeWidth=2).encode(
        x=alt.X("share:Q", title=None, axis=None, scale=alt.Scale(domain=[0, 100])),
        color=alt.Color("age:N", sort=names, title=None,
                        scale=alt.Scale(domain=names, range=PALETTE[mode]["ordinal"]),
                        legend=alt.Legend(orient="bottom", direction="vertical",
                                          symbolStrokeWidth=0)),
        order="order:O",
        tooltip=[alt.Tooltip("age:N", title="Adverts posted")],
    ).properties(height=150)
