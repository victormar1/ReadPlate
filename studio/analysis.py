"""Format only aggregates. Source metadata and read names are never shown."""

from html import escape

from studio.language import ui, warning


def table(head, rows):
    def cells(data, kind="td"):
        return "".join(f'<{kind} align="left">{escape(str(v))}</{kind}>' for v in data)

    return (
        '<table width="98%" cellspacing="0" cellpadding="6"><tr bgcolor="#303638">'
        + cells(head, "th")
        + "</tr>"
        + "".join(
            '<tr bgcolor="' + ("#202427" if n % 2 else "#1a1d20") + '">' + cells(values) + "</tr>"
            for n, values in enumerate(rows)
        )
        + "</table>"
    )


EVENTS = {
    "deletion": ui("Deletion"),
    "inversion": ui("Inversion"),
    "duplication": ui("Tandem duplication"),
    "insertion": ui("Insertion"),
    "translocation": ui("Translocation"),
}
JUNCTIONS = {"J": ui("Split read"), "INV": EVENTS["inversion"], "DUP": EVENTS["duplication"]}
JUNCTIONS |= {"BND": EVENTS["translocation"], "target": ui("Target")}


def target_place(target):
    """Coordinates of the marked event, without its contig unless there are two."""
    kind = target.get("kind", "deletion")
    if kind == "insertion":
        return ui("after {} · {} bp", target["start"], target["length"])
    if kind == "translocation":
        partner = target["partner"]
        return ui("after {} and {}", target["start"], f"{partner['contig']}:{partner['start']}")
    return ui("{}–{} · {} bp", target["start"], target["end"], target["end"] - target["start"] + 1)


def target_edges(target):
    """Boundaries in the main window, as numbers of reference bases on the left."""
    if target.get("kind") in ("insertion", "translocation"):
        return (target["start"],)
    return target["start"] - 1, target["end"]


def event_row(f):
    kind = f["kind"]
    if "start" in f:
        loc = f"{f['start']}–{f['end']}"
    else:
        loc = ui("after {} · {} bp", f["after"], f["length"])
        if kind == "S":
            loc += ui(" left") if f["side"] == "left" else ui(" right")
    if f.get("window"):
        loc += ui(" · linked window")
    hp = f"HP{f['hp']}" if f["hp"] else ui("Unphased")
    if "ps" in f:
        hp = f"{f['ps']} · {hp}"
    change = ui("Absent") if f["reason"] == "omitted" else f"{f['delta_pp']:+g} pts"
    return [
        hp,
        JUNCTIONS.get(kind, kind),
        loc,
        f"{f['full']}/{f['eligible']}",
        f"{f['selected']}/{f['shown']}",
        change,
    ]


def flag_label(a):
    n = a["flag_count"]
    return ui("{} alert{}", n, "s" if n != 1 else "")


def screen_text(a):
    if not a["subsampled"]:
        return ui("Every eligible alignment appears in this panel.")
    result = ui("Sampling · {}. ", flag_label(a))
    if a.get("omitted_count"):
        result += ui(
            "Omissions · {} total, {} supported by one row. ", a["omitted_count"], a["singleton_count"]
        )
    if a["incomplete"]:
        result += ui("Partial audit, limited to the first 4,096 signatures. ")
    if a["truncated"]:
        result += ui("Only the first 25 alerts are shown in detail. ")
    return result + (
        ui(
            "An alert means a screened pattern lost all supporting rows or its share changed by at least 10 percentage points. Checks use each group in the parent window, or overlapping rows for the target. A pattern can affect several groups."
        )
    )


def fidelity_text(reports):
    lines = []
    for i, rep in enumerate(reports):
        f = rep.get("preflight", {}).get("fidelity", {})
        a = rep.get("analysis", {}).get("sampling")
        lines.append(f"{chr(65 + i)}    {rep.get('zoom') or rep['region']}")
        if f.get("status") == "verified":
            lines.extend(
                [
                    ui(
                        "SVG verified at render time    ·    {} / {} alignments",
                        f["rows"],
                        sum(rep["available"].values()),
                    ),
                    ui(
                        "{} aligned blocks    ·    {} reference skips (N)    ·    {} split links    ·    {} projected clips",
                        f["blocks"],
                        f["skips"],
                        f.get("split_links", 0),
                        f["soft_clips"],
                    ),
                    ui(
                        "Depth before sampling at {} positions, including uncovered bases.",
                        f["depth_positions"],
                    ),
                    "SHA-256    " + f["svg_sha256"],
                ]
            )
        else:
            lines.append(ui("No geometry check is available for this SVG."))
        if a:
            lines.extend(["", screen_text(a)])
            if a["flags"]:
                lines.append(
                    ui(
                        "Group    ·    Operation    ·    Position    ·    Before    ·    Figure    ·    Difference"
                    )
                )
                lines.extend("    ·    ".join(event_row(flag)) for flag in a["flags"])
        if rep.get("multiple_ps"):
            lines.append(ui("Multiple phase sets. HP labels are local to each set."))
        lines.append("")
    lines.append(
        ui(
            "This check compares SVG paths with the selected alignments and depth before sampling. It excludes variant symbols, the PDF and the PNG. The result cannot validate phase or genotype."
        )
    )
    return "\n".join(lines)


def analysis_html(report):
    a = report.get("analysis", {})
    if not a:
        return ui("Render the panel again to see observations before sampling.")
    title = "<style>h3{color:#c2fb50}h2{font-size:19px}p,td,th{font-size:13px}</style>"
    parts = [title, "<h2>" + escape(report["region"]) + ui(" · Before sampling</h2>")]
    for msg in report.get("warnings", []):
        parts.append('<p style="color:#ffb267">' + escape(warning(msg)) + "</p>")
    proof = report.get("preflight", {}).get("fidelity", {})
    if proof.get("status") == "verified":
        parts.append(
            ui(
                "<p><b>SVG verified</b> · {} rows · {} blocks · {} depth positions</p>",
                proof["rows"],
                proof["blocks"],
                proof["depth_positions"],
            )
        )
    t = a.get("target")
    groups = [("1", "HP1"), ("2", "HP2"), ("0", ui("Unphased"))]
    if report.get("multiple_ps"):
        parts.append(
            ui(
                "<p><b>Multiple phase sets.</b> HP1 and HP2 are local labels within each set. Counts grouped by color cannot establish two continuous haplotypes.</p>"
            )
        )
    if t:
        kind = t.get("kind", "deletion")
        interval = kind == "deletion" and "partner" not in t
        parts.append(f"<h3>{EVENTS[kind]} · {escape(target_place(t))}</h3>")
        parts.append(
            ui(
                "<p>Minimum flank {} bp · Tolerance ±{} bp per boundary · {} outside target</p>",
                t["anchor"],
                t["tolerance"],
                t["outside"],
            )
        )
        categories = [
            ("eligible", ui("Overlap target") if interval else ui("Reach a boundary")),
            ("exact", ui("Exact match")),
            ("near", ui("Near match")),
            ("other", ui("Other boundaries")),
            ("continuous", ui("Continuous span")),
            ("skip", ui("Reference skip (N)")),
            ("split", ui("Split read")),
            ("partial", ui("Partial")),
            ("complex", ui("Complex")),
            ("unanchored", ui("Insufficient flank")),
        ]
        if not interval:  # These classes describe an interval, not a boundary.
            categories = [item for item in categories if item[0] not in ("skip", "split")]
        parts.append(
            table(
                [ui("Alignments"), "HP1", "HP2", ui("Unphased"), "Total"],
                [
                    [name, *[t["by_hp"][k][key] for k, _ in groups], t["total"][key]]
                    for key, name in categories
                ],
            )
        )
        parts.append(
            ui(
                "<p>Each alignment has one classification. An exact match describes alignment boundaries. No genotype is inferred.</p>"
            )
        )
        if interval and report.get("supplementary", {}).get("included"):
            parts.append(ui("<h3>Split reads matching the target</h3>"))
            parts.append(
                table(
                    [ui("Group"), ui("Matching junctions")],
                    [
                        (label, f"{t['split_matches'][h]} / {t['by_hp'][h]['eligible']}")
                        for h, label in groups
                        if t["by_hp"][h]["eligible"]
                    ],
                )
            )
        parts.append(ui("<h3>Effect of sampling</h3>"))

        def fraction(c):
            return f"{c['exact']} / {c['eligible']}" if c["eligible"] else "—"

        parts.append(
            table(
                [ui("Group"), ui("Exact match · all"), ui("Exact match · shown")],
                [(label, fraction(t["by_hp"][h]), fraction(t["shown_by_hp"][h])) for h, label in groups],
            )
        )
        if len(t.get("by_ps", {})) > 1:
            parts.append(
                ui("<h3>Exact boundaries by phase set</h3>")
                + table(
                    [ui("Set"), "HP1", "HP2", ui("Unphased")],
                    [[ps, *[fraction(counts[k]) for k, _ in groups]] for ps, counts in t["by_ps"].items()],
                )
            )
        if "shown_by_ps" in t:
            parts.append(
                ui("<h3>Selection by phase set</h3>")
                + table(
                    [ui("Phase set and group"), ui("Exact match · all"), ui("Exact match · shown")],
                    [
                        (f"{ps} · {label}", fraction(counts[h]), fraction(t["shown_by_ps"][ps][h]))
                        for ps, counts in t["by_ps"].items()
                        for h, label in groups
                        if counts[h]["eligible"]
                    ],
                )
            )
    else:
        parts.append(ui("<p>Mark an event or enter positions on the left to inspect a target.</p>"))
    for probe in a.get("probes", []):
        keys = ["A", "C", "G", "T", "D", "N", "uncallable", "outside"]
        parts.append(
            ui(
                "<h3>Position {} · reference {}</h3>",
                probe["pos"],
                escape(str(probe["ref"] or ui("unknown"))),
            )
        )
        parts.append(
            table(
                ["Bases", "A", "C", "G", "T", "D", "N", ui("Uncallable"), ui("Outside")],
                [
                    [name, *[counts[k] for k in keys]]
                    for name, counts in [(name, probe["by_hp"][k]) for k, name in groups]
                    + [("Total", probe["total"])]
                ],
            )
        )
    if a.get("pairs"):
        parts.append(
            ui(
                "<h3>Positions called on the same read</h3><p>Only callable A/C/G/T bases count here. Absence of linkage cannot establish a relationship in trans.</p>"
            )
        )
        parts.append(
            table(
                ["Sites", ui("Both"), ui("Left"), ui("Right"), ui("Neither"), ui("Pairs")],
                [
                    [
                        f"{p['left']} – {p['right']}",
                        p["both"],
                        p["left_only"],
                        p["right_only"],
                        p["neither"],
                        " · ".join(f"{k} {v}" for k, v in p["bases"].items()),
                    ]
                    for p in a["pairs"]
                ],
            )
        )
    method = report["phase"]["method"]
    if method == "BAM HP tags only":
        method = ui("BAM HP tags only")
    elif method == "CRAM HP tags only":
        method = ui("CRAM HP tags only")
    parts.append("<h3>Phase · " + escape(method) + "</h3>")
    parts.append(
        table(
            [ui("Set"), "HP1", "HP2", ui("Unphased")],
            [[p["ps"], *[p["available"][h] for h, _ in groups]] for p in a["phase_sets"]],
        )
    )
    parts.append(
        ui(
            "<p>P1, P2… identify local phase sets. A question mark indicates HP without PS. Colors cannot determine parental origin.</p>"
        )
    )
    phase = report["phase"]
    if phase.get("excluded_target"):
        first, last = phase["excluded_target"]
        parts.append(
            ui(
                "<h3>Target exclusion · {}–{}</h3><p>{} markers removed, {} retained. The figure uses assignments after exclusion.</p>",
                first,
                last,
                phase["excluded_markers"],
                phase["markers"],
            )
        )
        comparison = phase.get("comparison") or {}
        if comparison.get("status") == "compared":
            parts.append(
                table(
                    [
                        ui("Same HP"),
                        ui("Switched HP"),
                        ui("Lost HP"),
                        ui("Gained HP"),
                        ui("Unphased in both"),
                    ],
                    [[comparison[k] for k in ("same", "switched", "lost", "gained", "unassigned")]],
                )
            )
            parts.append(
                ui(
                    "<p>Both runs use the same alignments. This comparison shows how target markers affect haplotype assignment.</p>"
                )
            )
    specs = [
        ("breakpoints", ui("Overlapping D boundaries"), ["start", "end"], [ui("Start"), ui("End")]),
        (
            "clips",
            "Soft clips",
            ["after", "length", "side", "strand"],
            [ui("After"), ui("Length"), ui("Side"), ui("Strand")],
        ),
        ("insertions", "Insertions", ["after", "length"], [ui("After"), ui("Length")]),
        ("junctions", ui("N junctions"), ["start", "end"], [ui("Start"), ui("End")]),
        (
            "split_junctions",
            ui("Split read junctions"),
            ["start", "end", "unaligned"],
            [ui("Start"), ui("End"), ui("Bases between segments")],
        ),
    ]
    for key, name, keys, head in specs:
        events = (t or {}).get(key) if key == "breakpoints" else a.get(key)
        if events:
            note = (
                ui("recorded patterns")
                if a.get("omitted_events", {}).get(key)
                else ui("most frequent patterns")
            )
            parts.append(f"<h3>{name} · {min(len(events), 15)} {note}</h3>")
            parts.append(
                table(
                    head + ["HP1", "HP2", ui("Unphased"), "Total"],
                    [
                        [*[e[k] for k in keys], *[e["by_hp"][h] for h, _ in groups], e["count"]]
                        for e in events[:15]
                    ],
                )
            )
    q = a.get("qc", {})
    parts.append(ui("<h3>Alignment checks</h3>"))
    parts.append(
        table(
            [ui("Eligible"), ui("Strand +"), ui("Strand −"), ui("Duplicates"), "QC-fail", "MAPQ 255"],
            [[q.get(k, 0) for k in ("eligible", "forward", "reverse", "duplicates", "qcfail", "mapq255")]],
        )
    )
    parts.append(
        ui("<p>Excluded · ")
        + " · ".join(f"{escape(k)} {v}" for k, v in report["excluded"].items())
        + "</p>"
    )
    if audit := a.get("sampling"):
        parts.extend([ui("<h3>Sampling alerts</h3>"), "<p>" + escape(screen_text(audit)) + "</p>"])
        if audit["flags"]:
            parts.append(
                table(
                    [ui("Group"), ui("Operation"), "Position", ui("Before"), "Figure", ui("Difference")],
                    [event_row(v) for v in audit["flags"]],
                )
            )
    return "".join(parts)
