"""Construct the reader-facing archive from the private extraction ledger."""
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

RAW = Path(__file__).parent / "data" / "raw_cache"
# These live destinations describe different named products.
PRODUCT_MISMATCH = {
    ("cursor", "grok.com"): "該次抓取轉往 Grok 定價頁。Cursor 的價格無法從這份快照確認。",
    ("windsurf", "devin.ai"): "該次抓取轉往 Devin 定價頁。Windsurf 的價格無法從這份快照確認。",
    ("wandb", "coreweave.com"): "該次抓取轉往 CoreWeave Forge 定價頁。W&B 的價格無法從這份快照確認。",
}
EMAIL_LIKE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)


def locate_quote(quote, text):
    normalized = " ".join((quote or "").split())
    if not normalized or EMAIL_LIKE.search(normalized) or normalized not in text:
        return ""
    return normalized if len(normalized) <= 180 else normalized[:180].rstrip()


def capture_host(slug, snapshot):
    # This capture kept the requested Cursor URL despite serving Grok pricing.
    if (slug, snapshot["id"]) == ("cursor", "2026-11-28-live-ff301dfd"):
        return "grok.com"
    url = re.sub(r"^https?://web\.archive\.org/web/[^/]+/", "", snapshot["source_url"])
    parsed = urlsplit(url)
    return (parsed.hostname or "").removeprefix("www.") if parsed.scheme in ("http", "https") else ""


def reader_archive(db):
    vendors, changes = [], []
    index = {}
    rejected = Counter()
    for v in db["vendors"]:
        slug = v["slug"]
        ordered = sorted(v["snapshots"], key=lambda s: s["captured_at"])
        if ordered:
            original = (urlsplit(v["pricing_url"]).hostname or "").removeprefix("www.")
            final = capture_host(slug, ordered[-1])
            # Hide the whole entry when its latest capture redirects outside the pricing domain.
            if original and final and original != final and not (
                final.endswith("." + original) or original.endswith("." + final)
            ):
                continue
        cache = RAW / (slug + ".json")
        captures = {}
        if any("source_witnesses" not in s for s in v["snapshots"]) and cache.parent == RAW and cache.is_file():
            captures = {c["content_hash"]: c["clean_text"] for c in json.loads(cache.read_text())["captures"]}
        snapshots = []
        for i, original in enumerate(ordered):
            s = dict(original)
            excerpt = s.pop("raw_excerpt", "")
            witnesses = s.pop("source_witnesses", [])
            if witnesses or "source_witnesses" in original:
                text = "\0".join(witnesses)
            else:
                text = " ".join(captures.get(s["content_hash"], excerpt).split())
            host = capture_host(slug, s)
            usable = (slug, host) not in PRODUCT_MISMATCH and s.get("extraction_confidence") != "low"
            s["usable"] = usable
            if usable:
                s["plans"] = [
                    {**p, "evidence_quote": locate_quote(p.get("evidence_quote"), text)}
                    for p in s["plans"]
                ]
            else:
                s.update(plans=[], billing_model=None, has_free_tier=None, annual_discount_note="")
            if (slug, host) in PRODUCT_MISMATCH:
                s.update(page_summary=PRODUCT_MISMATCH[slug, host], currency=None)
            snapshots.append(s)
            index[slug, s["id"]] = i, text, usable
        vendors.append({**v, "snapshots": snapshots})

    for c in db["changes"]:
        slug = c["vendor_slug"]
        old = index.get((slug, c["from_snapshot_id"]))
        new = index.get((slug, c["to_snapshot_id"]))
        if not old or not new or new[0] != old[0] + 1:
            rejected["non_adjacent"] += 1
            continue
        if c["from_date"] == c["to_date"]:
            rejected["same_day"] += 1
            continue
        if not old[2] or not new[2]:
            rejected["source_unsuitable"] += 1
            continue
        tiers = [
            {**d, "evidence_old": locate_quote(d.get("evidence_old"), old[1]),
             "evidence_new": locate_quote(d.get("evidence_new"), new[1])}
            for d in c["tier_diffs"]
        ]
        if c["has_material_change"] and not any(
            d["action"] != "unchanged" and d["evidence_old"] and d["evidence_new"] for d in tiers
        ):
            rejected["no_changed_tier_with_both_quotes"] += 1
            continue
        changes.append({**c, "tier_diffs": tiers})
    return {**db, "vendors": vendors, "changes": changes, "excluded_intervals": dict(rejected)}
