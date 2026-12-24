"""Transient alignment geometry and a bounded audit of display subsampling.

The inspection response is private to the local worker. Only aggregate flags
from SamplingAudit may enter a saved report. No read names, sequence, quality
strings, raw optional tags or ranking digests cross the worker boundary,
except for a numeric PS in an explicit inspection request.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from heapq import nsmallest
from io import StringIO

from .messages import tr
from .observations import HPS

MAX_ROWS = 20_000
MAX_BYTES = 16 * 1024**2
MAX_SIGNATURES = 4096
MAX_FLAGS = 25
# These fields are numeric, fixed labels or phase-set aliases. Never export raw tags.
SAMPLING_FIELDS = (
    "reason kind hp ps start end after length side full eligible selected shown delta_pp"
).split()
# Positions of a second window belong to another interval, or to another contig.
LINKED_FIELDS = [*SAMPLING_FIELDS, "window"]
# Junctions between two segments of a read, stored with their two boundaries.
JOINED = ("INV", "DUP", "BND")
_ROW_FIELDS = (
    "index hp ps mapq reverse start end cigar target_class blocks dels skips clips "
    "ins splits full_dels full_skips full_splits shown display_index contig layers"
).split()
_LAYER_FIELDS = "blocks dels skips clips ins splits inverted lane lanes joins".split()


def layers(row):
    """What to draw for one row. A rearranged read has one layer per aligned part."""
    return row.get("layers") or [row]


def public_row(row):
    """Allowlist the geometry and metadata used by the local viewer."""
    item = {name: row[name] for name in _ROW_FIELDS if name in row}
    if "layers" in item:
        item["layers"] = [{name: layer[name] for name in _LAYER_FIELDS} for layer in item["layers"]]
    return item


class InspectionRows:
    """An opt-in collection for a single rescan, independent of the display cap."""

    def __init__(self):
        self._entries = []
        self._bytes = 2

    def add(self, row, rank, read):
        item = public_row(row)
        ps = read.get_tag("PS") if read.has_tag("PS") else None
        item["ps_tag"] = ps if type(ps) is int else None
        item["audit_events"] = [
            # Only a second window needs its number.
            [kind, boundary, length, side, *([window] if window > 1 else [])]
            for kind, _, boundary, length, side, window in dict.fromkeys(_signatures(row))
        ]
        # Reserve enough JSON for the final selection flag, index and separator.
        self._bytes += len(json.dumps(item)) + 48
        if len(self._entries) >= MAX_ROWS or self._bytes > MAX_BYTES:
            raise ValueError(
                tr("Inspection exceeds 20,000 alignments or 16 MiB. Select a smaller parent window.")
            )
        self._entries.append((rank, item))

    def finish(self, pile):
        # Reproduce the renderer's stable phase-set, HP and sampling rank order,
        # also for groups with no representatives in the displayed sample.
        phase = {p["ps"]: i for i, p in enumerate(pile["analysis"]["phase_sets"])}
        displayed = {r["index"]: r["display_index"] for r in pile["rows"]}

        def order(entry):
            rank, row = entry
            return phase[row["ps"]], HPS.index(str(row["hp"])), -rank[0], -rank[1]

        self._entries.sort(key=order)
        rows = []
        for _, row in self._entries:
            index = displayed.get(row["index"])
            row.update(shown=index is not None, display_index=index)
            rows.append(row)
        return rows


def _signatures(row):
    """Count alignments bearing a signature, never operations or molecules."""
    hp = row["hp"]
    for window, traced in enumerate((row, row.get("partner")), 1):
        if traced is None:
            return
        for kind, field in (("D", "full_dels"), ("N", "full_skips")):
            for left, right in traced[field]:
                yield kind, hp, left, right - left, None, window
        for left, right, _ in traced["full_splits"]:
            yield "J", hp, left, right - left, None, window
        for after, length in traced.get("_insertions", ()):
            yield "I", hp, after, length, None, window
        for after, length, side in traced.get("_soft", ()):
            yield "S", hp, after, length, side, window
        for kind, left, right, sides in traced.get("_joined", ()):
            yield kind, hp, left, right, sides, window


def sampling_row(flag, names=SAMPLING_FIELDS):
    """Match one report highlight to its aggregate TSV record."""
    return "\t".join(str(flag[k]) if flag.get(k) is not None else "" for k in names)


def _flag(kind, hp, left, length, side, window, full, eligible, selected, shown):
    if not full or eligible == shown:
        return None
    # Use integer cross-products for the inclusive 10 percentage point cutoff.
    diff = selected * eligible - full * shown
    if not selected:
        reason = "omitted"
    elif shown and 10 * abs(diff) >= eligible * shown:
        reason = "shift"
    else:
        return None
    event = dict(
        kind=kind,
        hp=hp,
        length=length,
        full=full,
        eligible=eligible,
        selected=selected,
        shown=shown,
        delta_pp=round(100 * diff / (eligible * shown), 2) if shown else None,
        reason=reason,
    )
    if window > 1:
        event["window"] = window
    if kind in JOINED:
        # Two boundaries rather than a boundary and a length.
        event.update(start=left + (kind != "BND"), end=length, side=side)
        event["length"] = 0 if kind == "BND" else length - left
    elif kind in ("D", "N", "J", "target"):
        event.update(start=left + 1, end=left + length)
    else:
        event["after"] = left
        if side:
            event["side"] = side
    return event


def _scope_events(rows, available, shown, signatures, target, ps=None):
    """Audit one scope using the exact same denominators and thresholds as the HP totals."""
    selected = Counter()
    for row in rows:
        selected.update(e for e in dict.fromkeys(_signatures(row)) if e in signatures)
    target_flags = []
    if target:
        full = target["by_hp"] if ps is None else target["by_ps"].get(ps, {})
        sample = target["shown_by_hp"] if ps is None else target["shown_by_ps"].get(ps, {})
        left = target["start"] - 1
        for h in HPS:
            if h not in full:
                continue
            a, b = full[h], sample[h]
            event = _flag(
                "target",
                int(h),
                left,
                target["end"] - left,
                None,
                1,
                a["exact"],
                a["eligible"],
                b["exact"],
                b["eligible"],
            )
            if event:
                target_flags.append(event)
                yield event
    for key, n in signatures.items():
        h = str(key[1])
        event = _flag(*key, n, available[h], selected[key], shown[h])
        if event:
            # Only suppress a generic D when both numerator and denominator
            # match the explicit target in this very same scope.
            if key[0] in ("D", "DUP"):
                same = {k: v for k, v in event.items() if k != "side"}
                if dict(same, kind="target") in target_flags:
                    continue
            yield event


class SamplingAudit:
    """Compare HP totals and, independently, individual PS × HP groups."""

    def __init__(self):
        self._all = Counter()
        self._overflow = False
        self._by_ps = {}
        self._ps_count = 0
        self._ps_overflow = False

    def observe(self, row):
        # Retain first-seen signatures deterministically. Keep updating those
        # exact counts after overflow and disclose that the audit is incomplete.
        for event in dict.fromkeys(_signatures(row)):
            if event in self._all or len(self._all) < MAX_SIGNATURES:
                self._all[event] += 1
            else:
                self._overflow = True
            # The first block must be counted before we know a second exists.
            # Bound the entire alias × signature inventory, not each block.
            if row["hp"]:
                alias = row["ps"]
                if alias in self._by_ps and event in self._by_ps[alias]:
                    self._by_ps[alias][event] += 1
                elif self._ps_count < MAX_SIGNATURES:
                    self._by_ps.setdefault(alias, Counter())[event] = 1
                    self._ps_count += 1
                else:
                    self._ps_overflow = True

    def _events(self, rows, available, shown, target, phase_sets):
        yield from _scope_events(rows, available, shown, self._all, target)
        if not phase_sets:
            return
        sample = defaultdict(list)
        if target:
            # Mirror the existing overlap classes, including omitted blocks.
            # Target screening remains independent of the signature cap.
            target["shown_by_ps"] = {
                ps: {hp: dict.fromkeys(classes, 0) for hp, classes in groups.items()}
                for ps, groups in target["by_ps"].items()
            }
        for row in rows:
            sample[row["ps"]].append(row)
            if target and row["target_class"] != "outside":
                counts = target["shown_by_ps"][row["ps"]][str(row["hp"])]
                counts["eligible"] += 1
                counts[row["target_class"]] += 1
        for block in phase_sets:
            ps = block["ps"]
            if ps == "—":  # All unphased rows have already been counted in HP0.
                continue
            for flag in _scope_events(
                sample.get(ps, ()), block["available"], block["shown"], self._by_ps.get(ps, {}), target, ps
            ):
                yield dict(flag, ps=ps)

    def finish(self, rows, available, shown, target, *, phase_sets=None, linked=False):
        counts = dict.fromkeys(HPS, 0)
        omissions = Counter()
        singletons = 0
        table = StringIO()
        names = LINKED_FIELDS if linked else SAMPLING_FIELDS
        table.write("\t".join(names) + "\n")

        def events():
            nonlocal singletons
            for flag in self._events(rows, available, shown, target, phase_sets):
                counts[str(flag["hp"])] += 1
                if flag["reason"] == "omitted":
                    omissions[flag["kind"]] += 1
                    singletons += flag["full"] == 1
                table.write(sampling_row(flag, names) + "\n")
                yield flag

        def priority(flag):
            # Keep targets and recurrent losses ahead of the long tail of
            # single-read differences. Never use these scores to select rows.
            omitted = flag["reason"] == "omitted"
            return (
                flag["kind"] != "target",
                omitted and flag["full"] == 1,
                not omitted,
                -flag["full"],
                -flag["length"],
            )

        flags = nsmallest(MAX_FLAGS, events(), key=priority)
        self.table = table.getvalue()
        total = sum(counts.values())
        return dict(
            subsampled=available != shown,
            sensitive=bool(total),
            flags=flags,
            flag_count=total,
            flag_count_by_hp=counts,
            omitted_count=sum(omissions.values()),
            omitted_by_kind=dict(omissions),
            singleton_count=singletons,
            truncated=total > MAX_FLAGS,
            incomplete=self._overflow or (bool(phase_sets) and self._ps_overflow),
        )
