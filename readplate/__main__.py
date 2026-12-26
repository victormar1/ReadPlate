"""ReadPlate command line and desktop worker protocol."""

import argparse
import datetime
import json
import re
import sys
from dataclasses import asdict, fields
from difflib import get_close_matches

from . import __version__
from .examples import DEMOS, ROOT, demo_job
from .settings import Settings


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        hint = self._hint(message)
        if "--json" in sys.argv or "--brief" in sys.argv:
            raise ValueError(f"Invalid arguments. {hint}See --help for supported options.")
        super().error(f"{message}. {hint}" if "Did you mean" in hint else message)

    def _hint(self, message):
        """Name known options only. The rejected value can be private."""
        name = re.match(r"argument (--[\w-]+)", message)
        if name:
            action = self._option_string_actions[name[1]]
            if other := re.search(r"not allowed with argument (--[\w-]+)", message):
                return f"{name[1]} cannot be combined with {other[1]}. "
            if "expected" in message:
                return f"{name[1]} needs a value. "
            if action.choices:
                return f"{name[1]} accepts {' or '.join(action.choices)}. "
            kind = {int: "expects an integer", float: "expects a number"}.get(action.type)
            return f"{name[1]} {kind or 'takes no value'}. "
        for token in sys.argv[1:]:
            if token.startswith("--") and token.partition("=")[0] not in self._option_string_actions:
                close = get_close_matches(token.partition("=")[0], self._option_string_actions, 1)
                return "Unknown option. " + (f"Did you mean {close[0]}? " if close else "")
        return "A value was given without an option. Quote values that contain spaces. "


class _Guide(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        sys.stdout.write((ROOT / "AGENTS.md").read_text(encoding="utf-8"))
        parser.exit()


def _panel_options(parser, inputs):
    phase = parser.add_argument_group("Haplotypes and alignment filters")
    sampling = parser.add_argument_group(
        "Display sampling", "Coverage and event counts use all eligible alignments before sampling."
    )
    bases = parser.add_argument_group("Base calls and alignment marks")
    targets = parser.add_argument_group(
        "Targets and probes", "Mark one event per panel. Events between two segments include --split-reads."
    )
    layout = parser.add_argument_group("Figure layout")
    descriptions = {
        "region": (inputs, "Window as CONTIG:START-END, up to 100,000 bp"),
        "phase": (phase, "Use existing HP tags or run WhatsHap with a phased VCF and FASTA"),
        "ignore_rg": (phase, "Ignore read groups for WhatsHap only if sample identity is certain"),
        "mapq": (phase, "Minimum mapping quality of each alignment"),
        "exclude_duplicates": (phase, "Drop alignments flagged as duplicates"),
        "exclude_qcfail": (phase, "Drop alignments flagged as failing quality control"),
        "exclude_mapq255": (phase, "Drop alignments with unavailable mapping quality (255)"),
        "split_reads": (phase, "Count supplementary alignments, with one row and one count per read"),
        "exclude_target": (phase, "Omit WhatsHap markers overlapping the marked event or first probe"),
        "per_hp": (sampling, "Maximum rows for each of HP1 and HP2 (1–500)"),
        "all_reads": (sampling, "Show every eligible row or stop if over 500 per HP or 1,000 unassigned"),
        "unphased": (sampling, "Maximum unassigned rows (0–1,000). Set to 0 to hide them"),
        "seed": (sampling, "Integer seed for deterministic row selection"),
        "mismatches": (bases, "Show qualifying differences from the reference FASTA"),
        "min_depth": (bases, "Minimum callable A/C/G/T depth at a mismatch site"),
        "min_alt": (bases, "Minimum combined count of non-reference bases at a site"),
        "min_fraction": (bases, "Minimum non-reference fraction among callable bases (0–1)"),
        "min_baseq": (bases, "Minimum base quality for mismatch and probe calls"),
        "clips": (bases, "Draw soft clips as dotted projections"),
        "min_clip": (bases, "Minimum soft clip length in bases"),
        "insertions": (bases, "Mark insertions on aligned blocks"),
        "min_ins": (bases, "Minimum insertion length in bases"),
        "title": (layout, "Single-line panel title, up to 100 characters"),
        "deletion": (targets, "Mark START-END and count overlapping CIGAR deletions"),
        "inversion": (targets, "Mark START-END and count the reads with an inversion between them"),
        "duplication": (targets, "Mark START-END and count the reads with a tandem duplication"),
        "insertion": (
            targets,
            "Mark POSITION:LENGTH, where POSITION is the last base before the insertion",
        ),
        "translocation": (
            targets,
            "Mark POSITION,POSITION in the region and in --partner, the last base before each breakpoint",
        ),
        "partner": (inputs, "Second window drawn beside the first with the same reads, on any contig"),
        "transcripts": (
            layout,
            "Comma-separated genes or transcripts to draw from --genes. All genes by default",
        ),
        "anchor": (targets, "Require this many contiguous aligned bases on each flank"),
        "tolerance": (targets, "Maximum shift in bp at either boundary for a near match"),
        "probes": (targets, "Count bases and co-observations at up to 16 comma-separated positions"),
        "clip_after": (targets, "Draw a vertical guide after this reference base"),
        "tick_step": (layout, "Distance between genomic ticks in bp"),
        "width_mm": (layout, "Panel width in mm (55–250)"),
        "height_mm": (layout, "Panel height in mm (30–160)"),
        "row_fill": (layout, "Fraction of row height occupied by each read (0.2–1)"),
        "dpi": (layout, "PNG resolution in dots per inch (150–1,200)"),
        "hp1": (layout, "HP1 color as quoted '#RRGGBB'"),
        "hp2": (layout, "HP2 color as quoted '#RRGGBB'"),
        "grey": (layout, "Unassigned read color as quoted '#RRGGBB'"),
        "labels": (layout, "Show group labels where space permits"),
        "depth_scale": (layout, "Label the depth scale"),
        "depth_by_hp": (layout, "Stack coverage by HP group, including unassigned reads"),
        "grayscale": (layout, "Render all tracks in grayscale"),
        "depth_max": (layout, "Set the depth ceiling at or above the observed peak"),
        "font_pt": (layout, "Base font size in points (4–12)"),
        "annotate_vcf": (bases, "Show VCF site markers independently of haplotagging"),
    }
    for f in fields(Settings):
        group, description = descriptions[f.name]
        kw = {}
        if f.type == "bool":
            kw["action"] = argparse.BooleanOptionalAction
        elif f.type.startswith("float"):
            kw["type"] = float
        elif f.type.startswith("int"):
            kw["type"] = int
        if f.name == "phase":
            kw["choices"] = ["hp", "whatshap"]
        default = f.default
        if isinstance(default, bool):
            default = "on" if default else "off"
        elif default is None:
            default = "off" if f.name == "clip_after" else "auto"
        if default != "":
            description += f" [default: {default}]"
        # None distinguishes an omitted flag from an explicit zero or --no-* override.
        group.add_argument("--" + f.name.replace("_", "-"), **kw, default=None, help=description)


def _parser():
    p = _Parser(
        prog="ReadPlate",
        allow_abbrev=False,
        usage=(
            "%(prog)s (--bam BAM | --cram CRAM --fasta FASTA) (--region CONTIG:START-END | --config JSON) [options]\n"
            "       %(prog)s --demo NAME [options]\n"
            "       %(prog)s (--batch TSV | --compose JSON) [options]\n"
            "       %(prog)s --inspect (--bam BAM | --cram CRAM) [--fasta FASTA] [--region CONTIG:START-END] [--json]\n"
            "       %(prog)s --verify DIRECTORY [--json]\n"
            "       %(prog)s --special (--bam BAM | --cram CRAM --fasta FASTA) --region CONTIG:START-END [options]\n"
            "       %(prog)s (--demo-tracks | --diagnose | --agent-guide | --help | --version) [options]"
        ),
        description=(
            "Create local alignment figures in PDF, SVG and PNG. Regions, deletion targets and "
            "probe positions are 1-based and inclusive. Explicit flags override saved panel settings."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Render and verify a synthetic panel from the ReadPlate directory.\n"
            "Use a fresh output directory for each run.\n\n"
            "Windows PowerShell\n"
            "  .\\ReadPlate.cmd --demo del64 --out results/first-figure\n"
            "  .\\ReadPlate.cmd --verify results/first-figure --json\n\n"
            "Linux or WSL\n"
            "  .venv/bin/python -m readplate --demo del64 --out results/first-figure\n"
            "  .venv/bin/python -m readplate --verify results/first-figure --json\n\n"
            "For BAM and CRAM input, saved recipes and batch runs, see docs/cli.md.\n"
            "AI assistants: read the output of --agent-guide before the first command."
        ),
    )
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument(
        "--agent-guide", action=_Guide, nargs=0, help="Print the instructions for AI assistants (AGENTS.md)"
    )
    p.add_argument("--json", action="store_true", help="Write a structured JSON response to stdout")
    p.add_argument(
        "--brief",
        action="store_true",
        help="Render one panel and return compact JSON with counts, omissions and the output folder",
    )
    group = p.add_argument_group("Workflows").add_mutually_exclusive_group()
    group.add_argument("--demo", choices=DEMOS, help="Render a bundled synthetic panel")
    group.add_argument(
        "--inspect",
        action="store_true",
        help="List contigs, haplotype groups and observed structural events without drawing",
    )
    group.add_argument(
        "--verify", metavar="DIRECTORY", help="Check saved exports without the original alignment files"
    )
    group.add_argument(
        "--diagnose", action="store_true", help="Test BAM, CRAM, rendering and WhatsHap on synthetic data"
    )
    group.add_argument(
        "--batch", metavar="TSV", help="Render one panel per row using paths relative to the TSV"
    )
    group.add_argument(
        "--compose", metavar="JSON", help="Build a plate from a recipe or project.json revision"
    )
    group.add_argument(
        "--demo-tracks", action="store_true", help="Try the specialized tracks on synthetic data"
    )
    group.add_argument(
        "--special",
        action="store_true",
        help="Plot reference skips, reciprocal SA links and MM/ML annotations",
    )
    inputs = p.add_argument_group("Inputs and output")
    alignments = inputs.add_mutually_exclusive_group()
    alignments.add_argument("--bam", help="Coordinate-sorted BAM file (also accepts CRAM)")
    alignments.add_argument(
        "--cram",
        dest="bam",
        metavar="CRAM",
        help="Coordinate-sorted CRAM with adjacent CRAI. Supply --fasta for all regional queries",
    )
    inputs.add_argument(
        "--fasta", help="Original local reference for CRAM decoding, base differences and WhatsHap"
    )
    inputs.add_argument("--bed", help="BED3 or BED4 intervals, 0-based with an exclusive end")
    inputs.add_argument("--genes", help="GTF or GFF3 annotation, plain or compressed, for the gene track")
    inputs.add_argument("--vcf", help="Annotate sites. Haplotagging requires --phase whatshap")
    inputs.add_argument("--sample", help="VCF sample name for WhatsHap")
    inputs.add_argument(
        "--style", metavar="JSON", help="Apply a portable print style to a panel or composed plate"
    )
    inputs.add_argument("--config", metavar="JSON", help="Load a saved settings.json file")
    inputs.add_argument("--zoom", help="Crop to a subregion while keeping the parent panel's rows")
    inputs.add_argument("--out", help="New output directory, or the existing batch folder with --resume")
    analysis = p.add_argument_group("Analysis")
    analysis.add_argument(
        "--min-ml", type=int, help="ML threshold for --special and --demo-tracks (0–255) [default: 128]"
    )
    batch = p.add_argument_group("Batch options")
    batch.add_argument("--resume", action="store_true", help="Reuse unchanged panels in an existing batch")
    batch.add_argument(
        "--digest-inputs", action="store_true", help="Compute full SHA-256 hashes of batch inputs"
    )
    batch.add_argument(
        "--validate-only", action="store_true", help="Check the TSV without rendering panels"
    )
    _panel_options(p, inputs)
    return p


def cli():
    args = vars(_parser().parse_args())
    from .sources import local

    if args["brief"] and any(
        args[key] for key in ("inspect", "verify", "batch", "compose", "diagnose", "special", "demo_tracks")
    ):
        raise ValueError("--brief is for a single figure. Use --json for other workflows.")

    if args["verify"] is not None:
        defaults = vars(_parser().parse_args([]))
        if any(value != defaults[key] for key, value in args.items() if key not in ("verify", "json")):
            raise ValueError("--verify accepts only a bundle directory and optional --json.")
        return dict(op="verify", directory=local(args["verify"]))
    if args["inspect"]:
        filters = ("region", "mapq", "exclude_duplicates", "exclude_qcfail", "exclude_mapq255")
        defaults = vars(_parser().parse_args([]))
        given = {key for key, value in args.items() if value != defaults[key]}
        if not args["bam"] or given - {"inspect", "bam", "fasta", "json", *filters}:
            raise ValueError(
                "--inspect accepts only --bam or --cram, --fasta, --region, --mapq, the --exclude-* read filters and --json."
            )
        return dict(
            op="survey",
            bam=args["bam"],
            fasta=args["fasta"],
            settings={key: args[key] for key in filters if args[key] is not None},
        )

    style = {}
    if args["style"] is not None:
        if any(args[k] for k in ("batch", "diagnose", "special", "demo_tracks")):
            raise ValueError("--style requires one panel or a plate.")
        from .publication import load_style

        style = load_style(args["style"])
    inputs = ("bam", "fasta", "vcf", "bed", "genes", "sample")
    extra = {f.name: args[f.name] for f in fields(Settings) if args[f.name] is not None}
    if (args["resume"] or args["validate_only"] or args["digest_inputs"]) and not args["batch"]:
        raise ValueError("--resume, --digest-inputs and --validate-only require --batch.")
    if args["resume"] and not args["out"]:
        raise ValueError("Specify the existing batch folder with --out when using --resume.")
    out = args["out"] or str(ROOT / "results" / datetime.datetime.now().strftime("plate-%Y%m%d-%H%M%S-%f"))
    supplied = any(args[key] for key in (*inputs, "config"))
    if args["demo_tracks"]:
        if supplied or args["zoom"] or set(extra) - {"mapq", "dpi"}:
            raise ValueError(
                "--demo-tracks uses bundled data. Only --mapq, --min-ml, --dpi, --out and --json are allowed."
            )
        return dict(
            op="special",
            demo_tracks=True,
            out=out,
            min_ml=128 if args["min_ml"] is None else args["min_ml"],
            **extra,
        )
    if args["special"]:
        if not args["bam"] or not args["region"]:
            raise ValueError("--special requires --bam or --cram and --region.")
        if set(extra) - {"region", "mapq", "dpi"} or any(
            args[key] is not None for key in ("config", "vcf", "bed", "genes", "sample", "zoom")
        ):
            raise ValueError(
                "--special accepts only --bam or --cram, --fasta, --region, --mapq, --min-ml, --dpi, --out and --json."
            )
        return dict(
            op="special",
            bam=args["bam"],
            fasta=args["fasta"],
            out=out,
            min_ml=128 if args["min_ml"] is None else args["min_ml"],
            **extra,
        )
    if args["min_ml"] is not None:
        raise ValueError("--min-ml requires --special or --demo-tracks.")
    if args["batch"] or args["compose"] or args["diagnose"]:
        if extra or supplied or args["zoom"]:
            raise ValueError(
                "This workflow does not accept panel options. For batches and plates, use the manifest."
            )
        if args["diagnose"]:
            return dict(op="diagnose")
        if args["batch"]:
            return dict(
                op="batch",
                manifest=args["batch"],
                out=out,
                resume=args["resume"],
                validate_only=args["validate_only"],
                digest_inputs=args["digest_inputs"],
            )
        from .batch import load_plan
        from .publication import style_plan

        plan = load_plan(args["compose"])
        style_plan(plan, style)
        return dict(op="compose", out=out, **plan)
    if args["demo"] and supplied:
        raise ValueError("Run --demo without extra input files, --sample or --config.")
    job = demo_job(args["demo"]) if args["demo"] else {k: args[k] for k in inputs}
    if not job["bam"]:
        raise ValueError(
            "Specify --bam or --cram with --region or --config, or choose a panel with --demo."
        )
    config = Settings.load(local(args["config"])) if args["config"] else Settings()
    if "per_hp" in extra or "unphased" in extra:
        if extra.get("all_reads"):
            raise ValueError("Use --all-reads without --per-hp or --unphased.")
        extra["all_reads"] = False
    job.setdefault("settings", asdict(config)).update({**style, **extra})
    job["out"] = out
    if args["zoom"]:
        job["zoom"] = args["zoom"]
    return dict(op="render", job=job, brief=args["brief"])


def _describe_survey(stats):
    names = [contig["name"] for contig in stats["contigs"][:30]]
    more = stats["contig_count"] - len(names)
    print(f"Format    {stats['alignment_format']}")
    print(f"Assembly  {stats['assembly'] or 'not recognized'}")
    print(f"Contigs   {', '.join(names)}" + (f" and {more} more" if more else ""))
    print(
        f"Index     {'found' if stats['has_index'] else 'missing. A temporary index is built at each run'}"
    )
    if "region" not in stats:
        ref = " --fasta FASTA" if stats["alignment_format"] == "CRAM" else ""
        print(f"Add --region CONTIG:START-END{ref} to list haplotype groups and observed events.")
        return

    def groups(counts):
        return "   ".join(f"{name} {count}" for name, count in counts.items())

    print(f"Region    {stats['region']}")
    print(f"Eligible  {groups(stats['eligible'])}")
    for item in stats["deletions"]:
        kind = "split reads" if item["split_alignments"] else "within one alignment"
        print(f"Deletion  {item['start']}-{item['end']} · {item['length_bp']:,} bp · {kind}")
        exact = item["same_boundaries"]
        print(f"          {item['alignments']} alignments, {exact} with exactly these boundaries")
        print(f"          {groups(item['by_group'])}")
        print(f"          {item['options']}")
    for item in stats["events"]:
        name = item["kind"].capitalize()
        where = item.get("interval") or item.get("position") or " and ".join(item["breakpoints"])
        size = f" · {item['length_bp']:,} bp" if "length_bp" in item else ""
        print(f"{name} {where}{size}")
        exact = item["same_boundaries"]
        print(f"          {item['alignments']} reads, {exact} with exactly these boundaries")
        print(f"          {groups(item['by_group'])}")
        print(f"          {item['options']}")
    if not stats["deletions"]:
        print("No deletion of 20 bp or more seen on two alignments.")
    print("Observed alignments only. This is not a variant call.")


def _describe(request, result):
    from .brief import place

    stats = result["report"]
    op = request["op"]
    if op == "render":
        linked = f" linked to {stats['partner']['region']}" if "partner" in stats else ""
        print(f"ReadPlate  {stats['region']}{linked}  |  {stats['phase']['method']}")
        for k, name in (("1", "HP1"), ("2", "HP2"), ("0", "Unassigned")):
            print(f"{name}   {stats['shown'][k]} / {stats['available'][k]} shown")
        proof = stats["preflight"]["fidelity"]
        print(
            f"SVG verified · {proof['blocks']} aligned blocks · {proof['depth_positions']} depth positions"
        )
        print(f"Sampling flags · {stats['analysis']['sampling']['flag_count']}")
        sampling = result["summary"]["sampling"]
        if sampling["omitted"]:
            print(
                f"Sampling omissions · {sampling['omitted']} total, {sampling['singletons']} supported by one row"
            )
        if sampling["omitted"] or sampling["incomplete"]:
            if sampling["next_step"] == "render_all":
                print(
                    "To see every eligible row, replace row limits with --all-reads and choose a new --out."
                )
            elif sampling["next_step"] == "narrow_window":
                print("Over 20,000 eligible rows. Check sampling.tsv and inspect a smaller parent window.")
            elif sampling["next_step"] == "inspect_rows":
                print(
                    "Too many rows for one full panel. Inspect omitted rows in Studio or narrow the window."
                )
        target = result["summary"]["target"]
        if target:
            print(f"{target['kind'].capitalize()} at {place(target)} · matching / overlapping")
            print(
                "   ".join(
                    f"{name} {count['matching']} / {count['overlapping']}"
                    for name, count in target.items()
                    if isinstance(count, dict)
                )
            )
            for block in target.get("phase_sets", ()):
                contig = f" {block['contig']}" if "contig" in block else ""
                counts = (
                    f"{hp} {block[hp]['matching']} / {block[hp]['overlapping']}" for hp in ("HP1", "HP2")
                )
                print(f"  {block['phase_set']}{contig}   {'   '.join(counts)}")
    elif op == "survey":
        _describe_survey(stats)
    elif op == "verify":
        files = [fmt.upper() for fmt in stats["digests"]]
        if stats["legend_sha256"]:
            files.append("legend.txt")
        files.extend(stats["support_sha256"])
        print("Saved SHA-256 digests match · " + ", ".join(files))
        if stats["unverified_formats"]:
            print("No recorded digest for " + ", ".join(stats["unverified_formats"]))
        if not stats["svg_sha256"]:
            print("SVG was not requested. No SVG geometry evidence.")
        for panel in stats["panels"]:
            depth = f"{panel['depth_positions']} depth positions · " if panel["depth_positions"] else ""
            print(
                f"{panel['region']} · {panel['shown']} / {panel['eligible']} shown · "
                f"{depth}{panel['sampling_flags']} sampling flags"
            )
    elif op == "batch":
        if request.get("validate_only"):
            print(f"Batch validation · {stats['count']} rows · {len(stats['errors'])} errors")
        else:
            print(
                f"Batch · {stats['count']} panels · {stats['rendered']} rendered · {stats['reused']} reused"
            )
        for item in stats["errors"]:
            print(f"Row {item['line']} — {item['error']}")
    elif op == "diagnose":
        for key in ("render", "cram", "whatshap"):
            print(f"{key} — {'OK' if stats[key] else 'failed'}")
    elif op == "special":
        print(f"{stats['region']} · {stats['primary_count']} primary alignments")
    for msg in stats.get("warnings", []):
        print(f"Warning — {msg}")
    target = request.get("out") or request.get("job", {}).get("out")
    if target and not request.get("validate_only") and not stats.get("errors"):
        print(f"Output  {target}")


def main():
    from .worker import error_info, process_request, serve

    if sys.argv[1:] == ["--worker"]:
        return serve()
    legacy = sys.argv[1:] == ["--request"]
    machine = legacy or "--json" in sys.argv or "--brief" in sys.argv
    try:
        if legacy:
            request = dict(op="render", job=json.loads(sys.stdin.buffer.read().decode("utf-8")))
        else:
            request = cli()
        import pysam

        pysam.set_verbosity(0)
        from .engine import Session

        if request["op"] == "verify":
            from .audit import verify_bundle

            result = dict(report=verify_bundle(request["directory"]))
        else:
            with Session() as session:
                result = process_request(session, request)
        result.pop("rows", None)
        report = result["report"]
        out = request.get("out") or request.get("job", {}).get("out")
        if request["op"] == "render":
            from .brief import summary

            settings = Settings(**request["job"]["settings"])
            result = dict(summary=summary(report, settings), **result)
            if request.get("brief"):
                result = dict(summary=result["summary"])
        if out and not request.get("validate_only"):
            result = dict(out=str(out), **result)
        ok = not report.get("errors") and (
            request["op"] != "diagnose" or report["render"] and report["cram"] and report["whatshap"]
        )
        if machine:
            print(json.dumps({"ok": ok} if legacy else dict(ok=ok, **result), allow_nan=False))
        else:
            _describe(request, result)
        return 0 if ok else 1
    except (Exception, KeyboardInterrupt) as exc:
        error = error_info(exc)
        if machine:
            print(json.dumps(dict(ok=False, **error)))
        else:
            print("ReadPlate — " + error["error"], file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
