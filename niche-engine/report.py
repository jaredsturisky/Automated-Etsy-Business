"""Report layer — clean, scannable Markdown output for human review.

Only candidates that passed the legal gate (``legal_status`` truthy) appear in
the ranked table. Top 20 by score, three columns only: Niche, Product, Angles.
Nothing is auto-published.
"""

from __future__ import annotations

import collections
import datetime as _dt
import logging
import os

logger = logging.getLogger(__name__)

TOP_N = 20
_NICHE_W = 36
_PRODUCT_W = 12
_ANGLES_W = 62


def _fmt_angles(angles) -> str:
    if isinstance(angles, (list, tuple)):
        return ", ".join(f'"{a}"' for a in angles)
    return str(angles or "")


def _md_escape(text) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ").strip()


def _pad(text: str, width: int) -> str:
    """Left-align and pad/truncate to ``width`` characters for table alignment."""
    text = text[:width]
    return text.ljust(width)


def generate_report(candidates: list[dict], output_file: str = "reports/niche_report.md") -> None:
    """Write a ranked, scannable Markdown report of legal-passing candidates."""
    timestamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    passed = [c for c in candidates if c.get("legal_status")]
    passed.sort(key=lambda c: c.get("score", 0) or 0, reverse=True)
    rejected = [c for c in candidates if not c.get("legal_status")]

    # Tally reject reasons for the summary line.
    reason_counts: collections.Counter = collections.Counter()
    for c in rejected:
        raw = str(c.get("reject_reason") or "failed legal gate")
        # Bucket into broad categories for the summary.
        if "celebrity" in raw or "public figure" in raw:
            reason_counts["celebrity references"] += 1
        elif "brand" in raw or "company" in raw:
            reason_counts["brand names"] += 1
        elif "franchise" in raw or "copyrighted" in raw or "movie" in raw:
            reason_counts["copyrighted content"] += 1
        elif "legal_risk" in raw:
            reason_counts["judge-flagged risk"] += 1
        else:
            reason_counts["other"] += 1

    sep = f"|{'-' * (_NICHE_W + 2)}|{'-' * (_PRODUCT_W + 2)}|{'-' * (_ANGLES_W + 2)}|"
    header = (
        f"| {_pad('Niche', _NICHE_W)} | {_pad('Product', _PRODUCT_W)} | {_pad('Design Angles', _ANGLES_W)} |"
    )

    lines: list[str] = []
    lines.append("# Niche Report")
    lines.append(f"**Generated:** {timestamp}")
    lines.append(
        f"**Evaluated:** {len(candidates)} candidates | "
        f"**Passed:** {len(passed)} | "
        f"**Rejected:** {len(rejected)}"
    )
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## Top Niches")
    lines.append("")
    lines.append(header)
    lines.append(sep)

    for c in passed[:TOP_N]:
        niche = _md_escape(c.get("phrase", ""))
        product = _md_escape(c.get("product_fit", ""))
        angles = _md_escape(_fmt_angles(c.get("phrase_angles")))
        lines.append(
            f"| {_pad(niche, _NICHE_W)} | {_pad(product, _PRODUCT_W)} | {_pad(angles, _ANGLES_W)} |"
        )

    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## Rejected (Legal Gate)")

    if rejected:
        reason_str = ", ".join(f"{v} {k}" for k, v in reason_counts.most_common())
        lines.append(f"- {len(rejected)} rejected: {reason_str}")
    else:
        lines.append("- (none)")

    lines.append("")

    os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))

    try:
        print(f"✓ Report written to {output_file}")
    except UnicodeEncodeError:
        print(f"[OK] Report written to {output_file}")
