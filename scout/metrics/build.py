"""Assemble facts, confidence tags and the hiring outlook from analysed postings."""
from collections import Counter
from datetime import datetime, timezone

from ..config import MIN_SKILL_POSTINGS
from ..schemas import Confidence, Fact, Metrics, Posting, PostingExtraction
from .salary import RateProvider, band, salary_points, trim_outliers
from .skills import count_skills

LEVELS: list[Confidence] = ["Low", "Medium", "High"]

# Outlook signal thresholds (provisional heuristics, see docs/DESIGN.md D13)
HIGH_VOLUME = 500
STALE_DAYS, STALE_SHARE = 30, 0.35
MANY_EMPLOYERS = 50
BORDERLINE = 0.1  # within 10% of a threshold


def sample_confidence(n: int, cap: Confidence = "High", downgrade: bool = False) -> Confidence:
    level = 2 if n >= 100 else 1 if n >= 30 else 0
    level = min(level, LEVELS.index(cap))
    return LEVELS[max(level - int(downgrade), 0)]


def pay_confidence(n: int, disclosure: float, spread: float, downgrade: bool = False) -> Confidence:
    if n >= 50 and disclosure >= 0.3 and spread <= 0.5:
        level = 2
    else:
        level = 1 if n >= 15 else 0
    return LEVELS[max(level - int(downgrade), 0)]


def age_days(created: str, now: datetime) -> int | None:
    try:
        posted = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:
        return None
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    return max((now - posted).days, 0)


def build_metrics(
    postings: list[Posting],
    extractions: list[PostingExtraction],
    api_total: int,
    local_currency: str,
    wanted_currency: str | None,
    widened: bool,
    rate_provider: RateProvider,
    now: datetime | None = None,
) -> tuple[Metrics, list[str]]:
    """Return metrics plus the assumptions made while computing them."""
    now = now or datetime.now(timezone.utc)
    assumptions: list[str] = []
    analysed_ids = {e.posting_id for e in extractions}
    sample = len(postings)
    metrics = Metrics(analysed=sample, currency=local_currency)
    if not sample:
        metrics.salary_note = "No relevant postings were found."
        metrics.outlook = "Hard to fill"
        metrics.outlook_reason = "No matching adverts were found, so demand and pay cannot be measured."
        return metrics, assumptions

    all_ids = [p.id for p in postings]
    conf = sample_confidence(sample, downgrade=widened)
    facts = metrics.facts

    facts.append(Fact(
        id="demand.volume",
        statement=(f"{sample} relevant postings were analysed. The search for the requested title "
                   f"matched {api_total} adverts before relevance screening."),
        values={"relevant": sample, "matched": api_total}, n=sample, posting_ids=all_ids,
        confidence=conf,
    ))

    ages = {p.id: age_days(p.created, now) for p in postings}
    dated = {i: a for i, a in ages.items() if a is not None}
    stale_share = 0.0
    if dated:
        recent = [i for i, a in dated.items() if a <= 14]
        stale = [i for i, a in dated.items() if a > STALE_DAYS]
        stale_share = len(stale) / len(dated)
        recent_pct, stale_pct = round(100 * len(recent) / len(dated)), round(100 * stale_share)
        facts.append(Fact(
            id="demand.recency",
            statement=(f"{recent_pct}% of postings are 14 days old or newer and "
                       f"{stale_pct}% are older than {STALE_DAYS} days."),
            values={"recent_pct": recent_pct, "stale_pct": stale_pct, "recent_days": 14,
                    "stale_days": STALE_DAYS},
            n=len(dated), posting_ids=sorted(dated),
            confidence=sample_confidence(len(dated), downgrade=widened),
        ))

    employers = Counter(p.company for p in postings if p.company != "Unknown")
    if employers:
        top = employers.most_common(5)
        names = {name for name, _ in top}
        facts.append(Fact(
            id="demand.employers",
            statement=(f"{len(employers)} employers are hiring; the most active are "
                       + ", ".join(f"{name} ({count})" for name, count in top) + "."),
            values={"distinct_employers": len(employers), **{name: count for name, count in top}},
            n=sum(count for _, count in top),
            posting_ids=[p.id for p in postings if p.company in names],
            confidence=conf,
        ))

    _add_pay(metrics, postings, extractions, local_currency, wanted_currency, widened,
             rate_provider, assumptions)

    analysed = len(analysed_ids)
    if analysed:
        # Capped at Medium: adverts are truncated, so shares are undercounts.
        skill_conf = sample_confidence(analysed, cap="Medium", downgrade=widened)
        common = [(s, ids) for s, ids in count_skills(extractions)
                  if len(ids) >= MIN_SKILL_POSTINGS]
        assumptions.append(
            f"Skills asked for in fewer than {MIN_SKILL_POSTINGS} postings are left out.")
        for skill, ids in common[:10]:
            share = round(100 * len(ids) / analysed)
            metrics.top_skills.append(skill)
            facts.append(Fact(
                id=f"skill.{skill.lower().replace(' ', '_')}",
                statement=f"{skill} is mentioned in {len(ids)} of {analysed} postings ({share}%).",
                values={"postings": len(ids), "share_pct": share, "analysed": analysed},
                n=len(ids), posting_ids=ids,
                confidence=skill_conf if len(ids) >= 5 else "Low",
            ))

    _set_outlook(metrics, api_total, stale_share, len(employers), widened)
    return metrics, assumptions


def _add_pay(metrics, postings, extractions, local_currency, wanted_currency, widened,
             rate_provider, assumptions) -> None:
    hints = {e.posting_id: e.pay_period for e in extractions}
    points, skipped = salary_points(postings, hints, local_currency)
    points = trim_outliers(points)
    disclosure = len(points) / len(postings)
    pct = round(100 * disclosure)
    left_out = (f"{skipped['predicted']} estimated and {skipped['ambiguous']} unclear "
                "salaries were excluded")
    metrics.facts.append(Fact(
        id="pay.disclosure",
        statement=f"{len(points)} of {len(postings)} postings ({pct}%) state usable pay; {left_out}.",
        values={"disclosed": len(points), "postings": len(postings), "share_pct": pct,
                "predicted_excluded": skipped["predicted"],
                "unclear_excluded": skipped["ambiguous"]},
        n=len(points), posting_ids=[i for i, _ in points],
        confidence=sample_confidence(len(postings), downgrade=widened),
    ))
    if len(points) < 5:
        metrics.salary_note = (f"Only {len(points)} postings state usable pay, "
                               "too few to publish a salary band.")
        return

    currency, values = local_currency, [v for _, v in points]
    if wanted_currency and wanted_currency.upper() != local_currency:
        rate = rate_provider(local_currency, wanted_currency.upper())
        if rate:
            currency, values = wanted_currency.upper(), [v * rate[0] for v in values]
            assumptions.append(f"Pay converted from {local_currency} at {rate[0]} ({rate[1]}).")
        else:
            assumptions.append(f"Exchange rate unavailable; pay is shown in {local_currency}.")

    result = band(values)
    spread = (result["p75"] - result["p25"]) / result["median"]
    metrics.currency, metrics.salary_band = currency, result
    metrics.salary_note = (f"Annual {currency}, midpoint of each advertised range, "
                           f"from {len(points)} postings.")
    assumptions.append("Hourly pay is annualised at 2,080 hours, daily at 260 days, monthly x12.")
    metrics.facts.append(Fact(
        id="pay.range",
        statement=(f"Median advertised pay is {currency} {result['median']:,} a year, with the "
                   f"middle 50% between {result['p25']:,} and {result['p75']:,}."),
        values={**result, "salaries": len(points)}, n=len(points),
        posting_ids=[i for i, _ in points],
        confidence=pay_confidence(len(points), disclosure, spread, widened),
    ))


def _set_outlook(metrics: Metrics, api_total: int, stale_share: float,
                 employers: int, widened: bool) -> None:
    signals = []
    if api_total >= HIGH_VOLUME:
        signals.append(f"high advert volume ({api_total} matches)")
    if stale_share >= STALE_SHARE:
        signals.append(f"{round(100 * stale_share)}% of adverts open over {STALE_DAYS} days")
    if employers >= MANY_EMPLOYERS:
        signals.append(f"{employers} employers competing")
    metrics.outlook = ["Favourable", "Competitive", "Hard to fill"][min(len(signals), 2)]
    reason = "; ".join(signals) if signals else (
        f"below all three demand thresholds ({api_total} matches, "
        f"{round(100 * stale_share)}% open over {STALE_DAYS} days, {employers} employers)")
    metrics.outlook_reason = f"Demand-side estimate only: {reason}."
    metrics.outlook_confidence = sample_confidence(metrics.analysed, cap="Medium", downgrade=widened)

    # A signal close to its cut-off could easily flip on the next search: say so.
    near = [name for name, value, limit in (
        ("advert volume", api_total, HIGH_VOLUME),
        ("share of old adverts", stale_share, STALE_SHARE),
        ("employer count", employers, MANY_EMPLOYERS),
    ) if abs(value - limit) <= BORDERLINE * limit]
    if near:
        metrics.outlook_confidence = "Low"
        metrics.outlook_reason += f" Borderline on {', '.join(near)}, so the rating could change."
