"""Load requirement standards, the Summit catalog, and settings from config/*.json."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Optional

from .paths import resource_path

CONFIG_DIR = resource_path("config")


def _load(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as fh:
        return json.load(fh)


@dataclass
class Bucket:
    id: str
    label: str
    credits_required: float
    subject_codes: list[str] = field(default_factory=list)
    flexible: bool = False
    rules: dict = field(default_factory=dict)
    hint: str = ""                       # short note shown in the analysis (e.g. CADR exclusions)
    parent_id: Optional[str] = None      # set for sub-buckets
    sub_bucket_ids: list[str] = field(default_factory=list)


@dataclass
class Standard:
    id: str
    label: str
    total_credits_required: Optional[float]
    admission_gpa_min: Optional[float]
    buckets: dict[str, Bucket]           # leaf buckets only (sub-buckets replace parents)
    display_order: list[str]             # leaf bucket ids, in display order
    parents: dict[str, Bucket]           # parent buckets that have sub-buckets
    non_credit_requirements: list[dict]
    waivers: list[dict]

    @property
    def flexible_bucket_id(self) -> Optional[str]:
        for bid, b in self.buckets.items():
            if b.flexible:
                return bid
        return None

    def bucket_for_subject_code(self, code2: Optional[str]) -> Optional[str]:
        if not code2:
            return None
        for bid, b in self.buckets.items():
            if code2 in b.subject_codes:
                return bid
        # check parents (e.g. social_studies parent owns code 04; map to a sensible leaf)
        for pid, b in self.parents.items():
            if code2 in b.subject_codes:
                return pid
        return None


def load_standard(name: str) -> Standard:
    raw = _load(name)
    meta = raw["_meta"]
    leaves: dict[str, Bucket] = {}
    order: list[str] = []
    parents: dict[str, Bucket] = {}

    for b in raw["buckets"]:
        if "sub_buckets" in b:
            parent = Bucket(
                id=b["id"], label=b["label"], credits_required=float(b["credits_required"]),
                subject_codes=b.get("subject_codes", []), rules=b.get("rules", {}),
                sub_bucket_ids=[s["id"] for s in b["sub_buckets"]],
            )
            parents[parent.id] = parent
            for s in b["sub_buckets"]:
                leaves[s["id"]] = Bucket(
                    id=s["id"], label=s["label"], credits_required=float(s["credits_required"]),
                    subject_codes=b.get("subject_codes", []), parent_id=b["id"],
                )
                order.append(s["id"])
        else:
            leaves[b["id"]] = Bucket(
                id=b["id"], label=b["label"], credits_required=float(b["credits_required"]),
                subject_codes=b.get("subject_codes", []), flexible=b.get("flexible", False),
                rules=b.get("rules", {}), hint=b.get("hint", ""),
            )
            order.append(b["id"])

    return Standard(
        id=meta["standard_id"], label=meta["label"],
        total_credits_required=raw.get("total_credits_required"),
        admission_gpa_min=raw.get("admission_gpa_min"),
        buckets=leaves, display_order=order, parents=parents,
        non_credit_requirements=raw.get("non_credit_requirements", []),
        waivers=raw.get("waivers", []),
    )


@dataclass
class Catalog:
    by_title: dict[str, dict]
    state_code_subject_map: dict[str, str]

    def match(self, title: str) -> Optional[dict]:
        return self.by_title.get(title.strip().lower())


def load_catalog() -> Catalog:
    raw = _load("summit_catalog.json")
    by_title = {c["full_title"].strip().lower(): c for c in raw["courses"]}
    return Catalog(by_title=by_title, state_code_subject_map=raw["state_code_subject_map"])


def load_settings() -> dict:
    return _load("settings.json")
