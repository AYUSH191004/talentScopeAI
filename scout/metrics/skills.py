"""Merge spelling variants and count each skill once per posting."""
import re
from collections import defaultdict

from ..schemas import PostingExtraction

# canonical name -> variants (compared after lower-casing and removing spaces, dots, dashes)
ALIASES = {
    "PostgreSQL": ["postgres", "postgre", "postgresql"],
    "JavaScript": ["javascript", "js", "ecmascript"],
    "TypeScript": ["typescript", "ts"],
    "Node.js": ["nodejs", "node"],
    "React": ["react", "reactjs"],
    "Kubernetes": ["kubernetes", "k8s"],
    "AWS": ["aws", "amazonwebservices"],
    "Google Cloud": ["gcp", "googlecloud", "googlecloudplatform"],
    "Azure": ["azure", "microsoftazure"],
    "Excel": ["excel", "msexcel", "microsoftexcel", "advancedexcel"],
    "Power BI": ["powerbi", "microsoftpowerbi"],
    "SQL": ["sql"],
    "Python": ["python", "python3"],
    "Machine Learning": ["machinelearning", "ml"],
    "CI/CD": ["ci/cd", "cicd"],
    "Go": ["go", "golang"],
    "C#": ["c#", "csharp"],
    "C++": ["c++", "c/c++", "cpp"],
    "Tableau": ["tableau"],
}


def _key(name: str) -> str:
    return re.sub(r"[\s.\-_]", "", name.lower())


_LOOKUP = {_key(variant): canonical for canonical, variants in ALIASES.items() for variant in variants}


def canonical(name: str) -> str:
    cleaned = " ".join(name.split())
    return _LOOKUP.get(_key(cleaned), cleaned)


def mentioned(skill: str, text: str) -> bool:
    """True if the skill, or a known spelling of it, really appears in the advert."""
    name = canonical(skill)
    for variant in {skill, name, *ALIASES.get(name, [])}:
        parts = [re.escape(part) for part in re.split(r"[\s.\-_]+", variant) if part]
        if parts and re.search(
                r"(?<![A-Za-z0-9])" + r"[\s.\-_]*".join(parts) + r"(?![A-Za-z0-9+#])",
                text, re.IGNORECASE):
            return True
    return False


def count_skills(extractions: list[PostingExtraction]) -> list[tuple[str, list[str]]]:
    """Return (skill, posting ids) sorted by how many postings ask for it."""
    seen: dict[str, set[str]] = defaultdict(set)
    spellings: dict[str, str] = {}
    for extraction in extractions:
        for raw in extraction.skills:
            name = canonical(raw)
            if not name:
                continue
            key = _key(name)
            spellings.setdefault(key, name)  # unknown skills merge case-insensitively
            seen[key].add(extraction.posting_id)
    ranked = [(spellings[key], sorted(ids)) for key, ids in seen.items()]
    return sorted(ranked, key=lambda item: (-len(item[1]), item[0].lower()))
