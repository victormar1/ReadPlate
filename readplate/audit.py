"""Check saved export fingerprints and panel counts without a BAM."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from .events import KINDS
from .inspection import LINKED_FIELDS, MAX_FLAGS, SAMPLING_FIELDS, sampling_row
from .observations import CATEGORIES, HPS, mixed_phase_sets
from .settings import all_rows_fit, region_parts

_FORMATS = {"pdf", "svg", "png"}
_GROUPS = set(HPS)
_PANEL_SUPPORT = {"settings.json", "methods.txt", "depth.tsv", "mismatches.tsv"}
_PLATE_SUPPORT = {"panels.json", "methods.txt"}


def file_digest(path):
    """Hash a local export with bounded memory on Windows and Linux."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Missing, linked or empty {path.name}. Use the original local bundle.")
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            sha.update(chunk)
    return sha.hexdigest()


def _unique(items):
    data = dict(items)
    if len(data) != len(items):
        raise ValueError("Duplicate JSON field in the saved report.")
    return data


def _invalid_constant(_):
    raise ValueError("Invalid numeric value in the saved report.")


def _load(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 * 1024**2:
        raise ValueError(f"Missing, linked or oversized {path.name}. Use the original local bundle.")
    return json.loads(
        path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique, parse_constant=_invalid_constant
    )


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid count in the saved report.")
    return value


def _sum_groups(counts):
    if not isinstance(counts, dict) or counts.keys() != _GROUPS:
        raise ValueError("Invalid HP groups in the saved report.")
    return sum(_count(value) for value in counts.values())


def _check_evidence(report):
    """Reconcile independent subtotals before anyone reuses the reported evidence."""
    data = report["analysis"]
    qc = data["qc"]
    if _count(qc["forward"]) + _count(qc["reverse"]) != qc["eligible"]:
        raise ValueError("Inconsistent strand counts.")
    for probe in data["probes"]:
        if any(
            sum(_count(n) for n in probe["by_hp"][h].values()) != report["available"][h] for h in _GROUPS
        ):
            raise ValueError("Inconsistent probe depth.")
        if any(
            _count(n) != sum(_count(probe["by_hp"][h][key]) for h in _GROUPS)
            for key, n in probe["total"].items()
        ):
            raise ValueError("Inconsistent probe calls.")
    target = data["target"]
    if target is None:
        return
    _check_position(target, report)
    full, shown = target["by_hp"], target["shown_by_hp"]
    categories = {
        "exact",
        "near",
        "other",
        "continuous",
        "skip",
        "split",
        "partial",
        "complex",
        "unanchored",
    }
    for h in _GROUPS:
        for groups, limit in ((full, report["available"]), (shown, report["shown"])):
            counts = groups[h]
            if not (
                counts.keys() == categories | {"eligible"}
                and sum(_count(counts[k]) for k in categories) == _count(counts["eligible"]) <= limit[h]
            ):
                raise ValueError("Inconsistent target counts.")
        for key in categories | {"eligible"}:
            if not (
                shown[h][key] <= full[h][key] == sum(_count(ps[h][key]) for ps in target["by_ps"].values())
            ):
                raise ValueError("Inconsistent phase or sampled target counts.")
    if (
        any(
            _count(target["total"][key]) != sum(full[h][key] for h in _GROUPS)
            for key in categories | {"eligible"}
        )
        or _count(target["outside"]) + target["total"]["eligible"] != qc["eligible"]
    ):
        raise ValueError("Inconsistent target totals.")


def _check_position(target, report):
    """Both boundaries of the event lie in the window, or one in each linked window."""
    contig, left, right = region_parts(report["region"])
    start, end = _count(target["start"]), _count(target["end"])
    if target.get("kind", "deletion") not in KINDS:
        raise ValueError("Unknown target in the saved report.")
    if "partner" not in target:
        if not left <= start <= end <= right:
            raise ValueError("Target outside the parent interval.")
        return
    other, low, high = region_parts(report["partner"]["region"])
    last = _count(target["partner"]["start"])
    held = [left <= start <= right, low <= last <= high]
    if other == contig:
        held = [sum(a <= n <= b for a, b in ((left, right), (low, high))) == 1 for n in (start, last)]
    if target["partner"]["contig"] != other or not all(held):
        raise ValueError("Target outside the linked windows.")


def _check_target(target, available, shown):
    """Reconcile the exact and alternative classes with their overlap denominators."""
    full, sample = target["by_hp"], target["shown_by_hp"]
    totals = target["total"]
    if full.keys() != _GROUPS or sample.keys() != _GROUPS:
        raise ValueError("Invalid deletion target groups in the saved report.")
    for hp in HPS:
        for groups, limit in ((full, available), (sample, shown)):
            row = groups[hp]
            count = sum(_count(row[k]) for k in CATEGORIES)
            if count != _count(row["eligible"]) or count > limit[hp]:
                raise ValueError("Inconsistent deletion target denominator in the saved report.")
        if any(sample[hp][k] > full[hp][k] for k in CATEGORIES):
            raise ValueError("Inconsistent sampled deletion counts in the saved report.")
    if _count(target["outside"]) + _count(totals["eligible"]) != sum(available.values()) or any(
        _count(totals[k]) != sum(full[h][k] for h in HPS) for k in ("eligible", *CATEGORIES)
    ):
        raise ValueError("Inconsistent deletion target totals in the saved report.")


def _check_blocks(report, info):
    """Check PS-local denominators as well as HP totals, including lost blocks."""
    analysis = report["analysis"]
    phase_sets = analysis["phase_sets"]
    blocks = {row["ps"]: row for row in phase_sets}
    if len(blocks) != len(phase_sets) or any(
        row["shown"][h] > row["available"][h] for row in phase_sets for h in HPS
    ):
        raise ValueError("Inconsistent phase-set selection.")
    for flag in analysis["sampling"]["flags"]:
        if "ps" in flag:
            ps = flag["ps"]
            h = str(flag["hp"])
            if (
                ps not in blocks
                or h not in ("1", "2")
                or not (
                    0 < _count(flag["full"]) <= _count(flag["eligible"]) <= blocks[ps]["available"][h]
                    and _count(flag["selected"]) <= _count(flag["shown"]) <= blocks[ps]["shown"][h]
                )
            ):
                raise ValueError("Invalid phase-set sampling flag.")
    target = analysis["target"]
    multiple = mixed_phase_sets(phase_sets)
    if multiple and info["depth_by_hp"]:
        raise ValueError("Ambiguous depth across independent phase sets.")
    if not target:
        return
    observed = target["by_ps"]
    selected = target.get("shown_by_ps")
    if not observed.keys() <= blocks.keys() or (multiple and selected is None):
        raise ValueError("Missing or unknown phase-set target counts.")
    if selected is None:
        return
    if selected.keys() != observed.keys():
        raise ValueError("Invalid phase-set target selection.")
    fields = {"eligible", *CATEGORIES}
    for ps in observed:
        for h in HPS:
            for counts, limit in ((observed[ps][h], "available"), (selected[ps][h], "shown")):
                if (
                    counts.keys() != fields
                    or not sum(_count(counts[k]) for k in CATEGORIES)
                    == _count(counts["eligible"])
                    <= blocks[ps][limit][h]
                ):
                    raise ValueError("Inconsistent phase-set target denominator.")
            if any(selected[ps][h][k] > observed[ps][h][k] for k in fields):
                raise ValueError("Invalid phase-set target selection.")
    if any(
        sum(block[h][k] for block in selected.values()) != target["shown_by_hp"][h][k]
        for h in HPS
        for k in fields
    ):
        raise ValueError("Inconsistent phase-set target totals.")


def _check_counts(info, report):
    """Reconcile the group totals, including rows with no blocks in a linked detail."""
    available, shown = report["available"], report["shown"]
    total, selected = _sum_groups(available), _sum_groups(shown)
    analysis = report["analysis"]
    audit = analysis["sampling"]
    if not (
        0 < selected == _count(info["nrows"]) <= total == _count(analysis["qc"]["eligible"])
        and _count(info["rows_with_bases"]) <= selected
        and all(shown[h] <= available[h] for h in _GROUPS)
        and audit["subsampled"] is (shown != available)
        and _count(audit["flag_count"]) == _sum_groups(audit["flag_count_by_hp"])
        and audit["sensitive"] is (audit["flag_count"] > 0)
        and type(audit["incomplete"]) is bool
        and isinstance(audit["flags"], list)
        and len(audit["flags"]) == min(MAX_FLAGS, audit["flag_count"])
        and audit["truncated"] is (len(audit["flags"]) < audit["flag_count"])
    ):
        raise ValueError("Inconsistent row or sampling counts in the saved report.")
    # Earlier bundles did not store omission totals. Check the complete group
    # of fields whenever any of them is present, even for a truncated list.
    if {"omitted_count", "singleton_count", "omitted_by_kind", "can_show_all"} & audit.keys():
        kinds = audit["omitted_by_kind"]
        missing = [f for f in audit["flags"] if f["reason"] == "omitted"]
        singles = sum(f["full"] == 1 for f in missing)
        omitted = _count(audit["omitted_count"])
        singletons = _count(audit["singleton_count"])
        extra = audit["flag_count"] - len(audit["flags"])
        if not (
            audit["can_show_all"] is all_rows_fit(available)
            and isinstance(kinds, dict)
            and kinds.keys() <= {"D", "I", "J", "N", "S", "INV", "DUP", "BND", "target"}
            and sum(_count(v) for v in kinds.values()) == omitted
            and len(missing) <= omitted <= len(missing) + extra
            and singles <= singletons <= singles + omitted - len(missing)
            and all(f["selected"] == 0 and _count(f["full"]) > 0 and f["kind"] in kinds for f in missing)
            and all(sum(f["kind"] == k for f in missing) <= n for k, n in kinds.items())
            and (audit["subsampled"] or omitted == 0)
        ):
            raise ValueError("Inconsistent sampling omissions in the saved report.")
    phase_sets = analysis["phase_sets"]
    if analysis["target"] is not None:
        _check_target(analysis["target"], available, shown)
    for key in ("available", "shown"):
        counts = {h: 0 for h in _GROUPS}
        for phase in phase_sets:
            _sum_groups(phase[key])
            for h in _GROUPS:
                counts[h] += phase[key][h]
        if counts != report[key]:
            raise ValueError("Inconsistent phase-set counts in the saved report.")
    _check_evidence(report)
    _check_blocks(report, info)
    return total, selected


def _check_proof(info, region, digest, report, shown):
    """The recorded evidence must describe this SVG and the rows of this window."""
    proof = info["fidelity"]
    _, start, end = region_parts(region)
    if digest is None:
        if proof != {"status": "not_checked", "reason": "svg_not_requested"}:
            raise ValueError("Unexpected SVG fidelity claim without an SVG.")
        return proof
    if proof["status"] != "verified" or proof["scope"] != "selected_rows_and_pre_sampling_depth":
        raise ValueError("The original export has no verified SVG. Render it again with SVG enabled.")
    if proof["svg_sha256"] != digest:
        raise ValueError("The SVG differs from the verified export.")
    if not (
        _count(proof["depth_positions"]) == end - start + 1
        and _count(proof["rows"]) == shown
        and _count(proof["rows_with_blocks"]) == _count(info["rows_with_bases"])
        and type(info["depth_by_hp"]) is bool
        and proof["stacked_depth"] is info["depth_by_hp"]
        and _count(proof["blocks"]) == _sum_groups(proof["blocks_by_hp"]) >= proof["rows_with_blocks"]
        and all(report["shown"][h] or not proof["blocks_by_hp"][h] for h in _GROUPS)
    ):
        raise ValueError("Inconsistent row counts or depth in the saved fidelity report.")
    return proof


def _check_partner(info, report, digest, shown, most):
    """The second window shows the same rows on the same depth scale."""
    second, linked = info.get("partner"), report.get("partner")
    if second is None and linked is None:
        return
    region = linked["region"]
    if not (
        region_parts(second["region"]) == region_parts(second["parent"]) == region_parts(region)
        and second["linked_window"] is True
        and _count(second["nrows"]) == shown
        and _count(linked["min_depth"]) <= _count(linked["max_depth"]) <= most
        and _count(second["max_depth"]) == linked["max_depth"] <= _count(second["depth_limit"])
        and second["depth_limit"] == info["depth_limit"]
        and second["depth_by_hp"] is info["depth_by_hp"]
    ):
        raise ValueError("Inconsistent linked window in the saved report.")
    _check_proof(second, region, digest, report, shown)


def _check(info, report, digest):
    eligible, shown = _check_counts(info, report)
    region = report.get("zoom") or report["region"]
    chrom, start, end = region_parts(region)
    parent, first, last = region_parts(report["region"])
    # Two segments of one read can cover the same base.
    split = report.get("supplementary") or {}
    most = eligible + (_count(split["eligible"]) if split.get("included") else 0)
    if not (
        chrom == parent
        and first <= start <= end <= last
        and region_parts(info["region"]) == (chrom, start, end)
        and region_parts(info["parent"]) == (parent, first, last)
        and info["linked_zoom"] is bool(report.get("zoom"))
        and _count(info["max_depth"]) <= _count(report["max_depth"]) <= most
        and info["max_depth"] <= _count(info["depth_limit"])
        and _count(report["min_depth"]) <= info["max_depth"]
        and (info["linked_zoom"] or info["max_depth"] == report["max_depth"])
    ):
        raise ValueError("Inconsistent region or depth in the saved report.")
    proof = _check_proof(info, region, digest, report, shown)
    _check_partner(info, report, digest, shown, most)
    audit = report["analysis"]["sampling"]
    return dict(
        region=region,
        eligible=eligible,
        shown=shown,
        blocks=proof.get("blocks"),
        depth_positions=proof.get("depth_positions"),
        sampling_flags=audit["flag_count"],
        sampling_omissions=audit.get("omitted_count"),
        sampling_singletons=audit.get("singleton_count"),
        sampling_incomplete=audit["incomplete"],
    )


def _match(path, expected, label):
    if not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError(f"Missing or invalid SHA-256 for {label}.")
    if file_digest(path) != expected:
        raise ValueError(f"The {label} differs from the verified export.")
    return expected


def _check_files(folder, plate, document):
    exports = document["exports"]
    formats = document["formats"] if plate else list(_FORMATS)
    if not (
        isinstance(exports, dict)
        and isinstance(formats, list)
        and 1 <= len(formats) == len(exports)
        and set(formats) == exports.keys() <= _FORMATS
        and all(isinstance(item, dict) for item in exports.values())
    ):
        raise ValueError("Invalid or incomplete export format list.")
    stem = "plate" if plate else "figure"
    digests = {
        fmt: _match(folder / f"{stem}.{fmt}", info["sha256"], fmt.upper()) for fmt, info in exports.items()
    }
    caption = _match(folder / "legend.txt", document["legend_sha256"], "legend") if plate else None
    return digests, caption


def _check_sampling_table(path, audit):
    """Reconcile the short JSON list and totals against all saved comparisons."""
    groups = dict.fromkeys(HPS, 0)
    kinds = Counter()
    singletons = 0
    with path.open(encoding="utf-8") as stream:
        names = stream.readline().rstrip("\n").split("\t")
        if names not in (SAMPLING_FIELDS, LINKED_FIELDS):
            raise ValueError("Invalid sampling table header.")
        highlights = Counter(sampling_row(flag, names) for flag in audit["flags"])
        for line in stream:
            record = line.rstrip("\n")
            row = dict(zip(names, record.split("\t"), strict=True))
            if highlights[record]:
                highlights[record] -= 1
            groups[row["hp"]] += 1
            if row["reason"] == "omitted":
                kinds[row["kind"]] += 1
                singletons += row["full"] == "1"
            elif row["reason"] != "shift":
                raise ValueError("Invalid sampling alert reason.")
    if (
        any(highlights.values())
        or groups != audit["flag_count_by_hp"]
        or dict(kinds) != audit["omitted_by_kind"]
        or singletons != audit["singleton_count"]
    ):
        raise ValueError("Inconsistent sampling table and report.")


def _check_support(folder, plate, document, reports):
    hashes = document.get("support_sha256")
    expected = _PLATE_SUPPORT if plate else _PANEL_SUPPORT
    if not plate and (
        "omitted_count" in reports[0]["analysis"]["sampling"] or (folder / "sampling.tsv").exists()
    ):
        expected = expected | {"sampling.tsv"}
    if not isinstance(hashes, dict) or hashes.keys() != expected:
        raise ValueError("Missing or invalid support file list in the saved report.")
    checked = {name: _match(folder / name, hashes[name], name) for name in sorted(expected)}
    if "sampling.tsv" in expected:
        _check_sampling_table(folder / "sampling.tsv", reports[0]["analysis"]["sampling"])
    return checked


def verify_bundle(folder, *, plate=None):
    """Check integrity relative to a trusted local record, without asserting authenticity."""
    folder = Path(folder)
    if plate is None:
        plate = (folder / "plate.json").is_file()
        if plate and (folder / "report.json").is_file():
            raise ValueError("Ambiguous directory. Select one panel or plate bundle.")
    try:
        if plate:
            reports = _load(folder / "panels.json")
            document = _load(folder / "plate.json")
            infos = document["panels"]
        else:
            reports = [_load(folder / "report.json")]
            infos = [reports[0]["preflight"]]
            document = infos[0]
        if not (
            isinstance(reports, list) and isinstance(infos, list) and 1 <= len(reports) == len(infos) <= 26
        ):
            raise ValueError("Invalid panel count.")
        digests, caption = _check_files(folder, plate, document)
        checked = []
        for i, (info, report) in enumerate(zip(infos, reports, strict=True)):
            if not isinstance(report["readplate"], str) or not report["readplate"]:
                raise ValueError("Missing or invalid ReadPlate version.")
            if info != report["preflight"]:
                raise ValueError("Plate and panel reports disagree.")
            if plate and info["letter"] != chr(65 + i):
                raise ValueError("The plate panel order is inconsistent.")
            checked.append(_check(info, report, digests.get("svg")))
        support = _check_support(folder, plate, document, reports)
    except (AttributeError, TypeError, KeyError, IndexError, RecursionError) as exc:
        raise ValueError(
            "Missing or invalid ReadPlate fidelity record. Re-render the original panel."
        ) from exc
    unverified = sorted(document["exports"].keys() - digests.keys())
    if plate and not caption:
        unverified.append("legend")
    return dict(
        status="matched",
        digests=digests,
        unverified_formats=unverified,
        svg_sha256=digests.get("svg"),
        legend_sha256=caption,
        support_sha256=support,
        panels=checked,
        scope="saved_export_digests_and_report_counts",
    )
