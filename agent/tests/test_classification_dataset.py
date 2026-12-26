"""Validation tests for the website classification dataset (F2).

Ensures the dataset shipped to the Agent DNS Proxy:
- has >= 200 items,
- uses exactly 6 groups,
- has no duplicate domains,
- contains only valid bare domains (NT2: no scheme/path/query),
- contains no adult content,
- is actually loadable by the Agent classification module.
"""

import json
import re
from collections import Counter

import pytest

from agent.core.classification import (
    ClassificationDataset,
    classify_domain,
    is_domain_blocked_by_default,
    load_classification_dataset,
)

DATA_PATH = (
    __import__("pathlib").Path(__file__).resolve().parents[1] / "data" / "classification_domains.json"
)

ADULT_KEYWORDS = (
    "porn",
    "xxx",
    "sex",
    "nude",
    "adult",
    "onlyfans",
    "xvideos",
    "pornhub",
    "xnxx",
    "xhamster",
    "redtube",
)

DOMAIN_RE = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")


def _load_raw():
    with open(DATA_PATH, encoding="utf-8") as f:
        return json.load(f)


class TestClassificationDatasetStructure:
    def test_json_loads(self):
        data = _load_raw()
        assert isinstance(data, dict)
        assert "groups" in data and "items" in data

    def test_exactly_six_groups(self):
        data = _load_raw()
        assert len(data["groups"]) == 6
        group_ids = {g["id"] for g in data["groups"]}
        assert group_ids == {
            "cat-edu",
            "cat-ent",
            "cat-social",
            "cat-games",
            "cat-inappropriate",
            "cat-uncategorized",
        }

    def test_at_least_200_items(self):
        data = _load_raw()
        assert len(data["items"]) >= 200

    def test_no_duplicate_domains(self):
        data = _load_raw()
        domains = [it["domain"] for it in data["items"]]
        dups = [d for d, c in Counter(domains).items() if c > 1]
        assert dups == []

    def test_each_item_has_required_fields(self):
        data = _load_raw()
        for it in data["items"]:
            assert set(it.keys()) >= {"domain", "group", "source"}
            assert it["domain"] and it["group"] and it["source"]

    def test_domains_are_bare_nt2_compliant(self):
        data = _load_raw()
        for it in data["items"]:
            d = it["domain"]
            assert d == "localhost" or DOMAIN_RE.fullmatch(d), f"Invalid domain: {d}"
            assert "://" not in d
            assert "/" not in d
            assert "?" not in d
            assert "#" not in d
            assert d == d.lower()

    def test_no_adult_content(self):
        data = _load_raw()
        hits = [d for d in (it["domain"] for it in data["items"]) if any(k in d for k in ADULT_KEYWORDS)]
        assert hits == []


class TestClassificationDatasetLoading:
    def test_load_returns_dataset_with_items(self):
        ds = load_classification_dataset()
        assert isinstance(ds, ClassificationDataset)
        assert len(ds) >= 200

    def test_count_by_group_matches_six_groups(self):
        ds = load_classification_dataset()
        counts = ds.count_by_group()
        assert set(counts.keys()) == {
            "cat-edu",
            "cat-ent",
            "cat-social",
            "cat-games",
            "cat-inappropriate",
            "cat-uncategorized",
        }
        assert sum(counts.values()) >= 200

    def test_group_for_known_domain(self):
        ds = load_classification_dataset()
        assert ds.group_for("facebook.com") == "cat-social"
        assert ds.group_for("roblox.com") == "cat-games"
        assert ds.group_for("khanacademy.org") == "cat-edu"
        assert ds.group_for("bet365.com") == "cat-inappropriate"

    def test_group_for_unknown_domain_is_none(self):
        ds = load_classification_dataset()
        assert ds.group_for("this-domain-does-not-exist.example") is None

    def test_convenience_classify_domain(self):
        assert classify_domain("youtube.com") == "cat-ent"
        assert classify_domain("nonexistent.example") is None

    def test_blocked_by_default_groups(self):
        ds = load_classification_dataset()
        assert ds.is_group_blocked_by_default("cat-social") is True
        assert ds.is_group_blocked_by_default("cat-games") is True
        assert ds.is_group_blocked_by_default("cat-inappropriate") is True
        assert ds.is_group_blocked_by_default("cat-edu") is False
        assert is_domain_blocked_by_default("facebook.com") is True
        assert is_domain_blocked_by_default("khanacademy.org") is False

    def test_dataset_is_singleton(self):
        a = load_classification_dataset()
        b = load_classification_dataset()
        assert a is b


class TestDNSPolicyFilterUsesDataset:
    def test_filter_blocks_dataset_category_domain(self):
        from agent.core.dns_proxy import DNSPolicyFilter

        ds = load_classification_dataset()
        f = DNSPolicyFilter(
            blocked_categories=["cat-social"],
            classification_dataset=ds,
            safe_search_enabled=False,
        )
        dec = f.evaluate("play.facebook.com")
        assert dec.action == "block"
        assert dec.reason == "blocked_category:cat-social"

    def test_filter_nt6_overrides_dataset_block(self):
        from agent.core.dns_proxy import DNSPolicyFilter, NT6_MANDATORY_ALLOWLIST

        ds = load_classification_dataset()
        f = DNSPolicyFilter(
            blocked_categories=["cat-edu"],
            classification_dataset=ds,
            safe_search_enabled=False,
        )
        # vio.edu.vn is in cat-edu dataset but NT6 allowlist wins.
        assert f.evaluate("portal.vio.edu.vn").action == "allow"
        assert f.evaluate("portal.vio.edu.vn").reason == "nt6_allowlist"
