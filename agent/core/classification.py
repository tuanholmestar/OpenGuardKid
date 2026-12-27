"""Website classification dataset loader for the Agent DNS proxy (F2).

Loads ``agent/data/classification_domains.json`` (>=200 items, 6 groups) and
provides domain -> group lookup used by ``DNSPolicyFilter`` for category-based
blocking. All entries are bare second-level domains (NT2-compliant: no URL
schemes, paths, query strings, or adult content).
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Tuple

_AGENT_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _AGENT_DIR.parent
DEFAULT_CLASSIFICATION_REL_PATH = "agent/data/classification_domains.json"


def resolve_bundled_data_path(relative_path: str) -> Path:
    """Resolve a bundled data file path for both PyInstaller frozen and repo runs.

    When ``getattr(sys, "frozen", False)`` is True, checks
    ``Path(sys._MEIPASS) / "agent" / "data" / ...`` first (matching
    ``agent/openguard_kids.spec``), falling back to the normal repository path.
    """
    rel = Path(relative_path)
    if rel.parts and rel.parts[0] == "agent":
        bundle_rel = rel
        repo_candidate = _REPO_ROOT / rel
    elif rel.parts and rel.parts[0] == "data":
        bundle_rel = Path("agent") / rel
        repo_candidate = _AGENT_DIR / rel
    else:
        bundle_rel = Path("agent") / "data" / rel
        repo_candidate = _AGENT_DIR / "data" / rel

    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            meipass_root = Path(meipass)
            primary = meipass_root / bundle_rel
            if primary.exists():
                return primary
            alt = meipass_root / rel
            if alt.exists():
                return alt
        exe_path = getattr(sys, "executable", None)
        if exe_path:
            exe_candidate = Path(exe_path).resolve().parent / bundle_rel
            if exe_candidate.exists():
                return exe_candidate

    return repo_candidate


DATA_PATH = resolve_bundled_data_path(DEFAULT_CLASSIFICATION_REL_PATH)

DEFAULT_GROUPS = (
    "cat-edu",
    "cat-ent",
    "cat-social",
    "cat-games",
    "cat-inappropriate",
    "cat-uncategorized",
)


@dataclass(frozen=True)
class ClassifiedDomain:
    domain: str
    group: str
    source: str


@dataclass
class ClassificationDataset:
    """In-memory classification index: domain -> group."""

    groups: Dict[str, dict] = field(default_factory=dict)
    index: Dict[str, ClassifiedDomain] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Optional[str | Path] = None) -> "ClassificationDataset":
        resolved_path = (
            resolve_bundled_data_path(DEFAULT_CLASSIFICATION_REL_PATH)
            if path is None
            else Path(path)
        )
        with open(resolved_path, encoding="utf-8") as f:
            data = json.load(f)

        groups = {}
        for g in data.get("groups", []):
            gid = g["id"]
            groups[gid] = {
                "id": gid,
                "name": g.get("name", gid),
                "description": g.get("description", ""),
                "blocked_by_default": bool(g.get("blocked_by_default", False)),
                "age_default": g.get("age_default", ""),
            }

        index: Dict[str, ClassifiedDomain] = {}
        for item in data.get("items", []):
            domain = str(item["domain"]).strip().lower()
            group = str(item["group"]).strip()
            source = str(item.get("source", ""))
            if not domain or not group:
                continue
            index[domain] = ClassifiedDomain(domain=domain, group=group, source=source)

        return cls(groups=groups, index=index)

    def group_for(self, domain: str) -> Optional[str]:
        """Return the group id for a bare domain, or None if unclassified."""
        entry = self.index.get(domain)
        return entry.group if entry else None

    def is_group_blocked_by_default(self, group: str) -> bool:
        return bool(self.groups.get(group, {}).get("blocked_by_default", False))

    def default_blocked_groups(self) -> Tuple[str, ...]:
        return tuple(gid for gid, g in self.groups.items() if g["blocked_by_default"])

    def group_names(self) -> Dict[str, str]:
        return {gid: g["name"] for gid, g in self.groups.items()}

    def __len__(self) -> int:
        return len(self.index)

    def count_by_group(self) -> Dict[str, int]:
        counts: Dict[str, int] = {gid: 0 for gid in self.groups}
        for entry in self.index.values():
            counts[entry.group] = counts.get(entry.group, 0) + 1
        return counts


_dataset: Optional[ClassificationDataset] = None


def load_classification_dataset(path: Optional[str | Path] = None) -> ClassificationDataset:
    global _dataset
    if path is not None:
        return ClassificationDataset.load(path)
    if _dataset is None:
        _dataset = ClassificationDataset.load()
    return _dataset


def classify_domain(domain: str) -> Optional[str]:
    """Return the group id for a domain, or None."""
    return load_classification_dataset().group_for(domain)


def is_domain_blocked_by_default(domain: str) -> bool:
    group = classify_domain(domain)
    if group is None:
        return False
    return load_classification_dataset().is_group_blocked_by_default(group)
