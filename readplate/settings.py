"""Shared configuration for the desktop and command line. No file paths in presets."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .events import KINDS, NEED_SEGMENTS, marked_event
from .messages import tr


def region_parts(value):
    # Accept clearly grouped coordinates copied from a paper, never silently
    # strip punctuation from malformed coordinates such as "1,23".
    number = r"(?:[0-9]{1,3}(?:[,\u00a0\u202f ][0-9]{3})+|[0-9]+)"
    match = (
        re.fullmatch(rf"([^\s:]+):\s*({number})\s*[-–]\s*({number})", value.strip())
        if isinstance(value, str)
        else None
    )
    if not match:
        raise ValueError(tr("Expected contig:start-end, for example syn1:1001-1360."))
    chrom, first, last = match.groups()
    start, end = (int(re.sub(r"[,\s]", "", n)) for n in (first, last))
    if start < 1 or end < start:
        raise ValueError(tr("Coordinates start at 1. The inclusive end must be at or after the start."))
    if end - start + 1 > 100_000:
        raise ValueError(tr("Window too wide. Select at most 100,000 bp per panel."))
    return chrom, start, end


def partner_window(value, region):
    """The second window of a panel, or None. It must not overlap the first one."""
    if not isinstance(value, str):
        raise ValueError(tr("Invalid type for {}.", "partner"))
    if not value.strip():
        return None
    window, (chrom, start, end) = region_parts(value), region
    if window[0] == chrom and window[1] <= end and window[2] >= start:
        raise ValueError(tr("The linked window overlaps the region. Choose two separate windows."))
    return window


def analysis_positions(marks, probes, region, partner=None):
    """Validate the displayed locus and retain the user's first probe for exclusion."""
    _, start, end = region
    event = marked_event(marks, region, partner)
    positions = ()
    if not isinstance(probes, str):
        raise ValueError(tr("Invalid type for {}.", "probes"))
    if probes:
        if not re.fullmatch(r"\s*[0-9]+(?:\s*,\s*[0-9]+){0,15}\s*", probes):
            raise ValueError(tr("Choose at most 16 comma-separated integer positions."))
        positions = tuple(map(int, probes.split(",")))
        if len(set(positions)) != len(positions) or not all(start <= p <= end for p in positions):
            raise ValueError(tr("Query positions must be distinct and inside the window."))
    return event, positions


MAX_HP_ROWS = 500
MAX_UNASSIGNED_ROWS = 1000
# Studio can change these fields on an export copy without changing the analysis.
EXPORT_STYLE = frozenset(
    "title width_mm height_mm dpi font_pt row_fill hp1 hp2 grey grayscale labels depth_by_hp".split()
)


def all_rows_fit(counts):
    return max(counts["1"], counts["2"]) <= MAX_HP_ROWS and counts["0"] <= MAX_UNASSIGNED_ROWS


@dataclass
class Settings:
    region: str = ""
    phase: str = "hp"
    ignore_rg: bool = False
    mapq: int = 20
    exclude_duplicates: bool = False
    exclude_qcfail: bool = False
    exclude_mapq255: bool = False
    split_reads: bool = False
    exclude_target: bool = False
    per_hp: int = 45
    unphased: int | None = None
    seed: int = 0
    mismatches: bool = True
    min_depth: int = 20
    min_alt: int = 5
    min_fraction: float = 0.1
    min_baseq: int = 0
    clips: bool = True
    min_clip: int = 30
    insertions: bool = True
    min_ins: int = 5
    title: str = ""
    deletion: str = ""
    anchor: int = 0
    tolerance: int = 0
    probes: str = ""
    clip_after: int | None = None
    tick_step: int | None = None
    width_mm: float = 90
    height_mm: float = 44.5
    row_fill: float = 0.8
    dpi: int = 600
    hp1: str = "#1F77B4"
    hp2: str = "#E86825"
    grey: str = "#888888"
    labels: bool = True
    depth_scale: bool = False
    depth_by_hp: bool = False
    grayscale: bool = False
    depth_max: int | None = None
    font_pt: float | None = None
    annotate_vcf: bool = True
    all_reads: bool = False
    inversion: str = ""
    duplication: str = ""
    insertion: str = ""
    translocation: str = ""
    partner: str = ""
    transcripts: str = ""

    @classmethod
    def load(cls, filename):
        return cls(**json.loads(Path(filename).read_text(encoding="utf-8-sig")))

    def save(self, filename):
        Path(filename).write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def options(self):
        names = (
            "mapq per_hp unphased all_reads seed mismatches min_depth min_alt min_fraction "
            "min_baseq clips min_clip insertions min_ins deletion anchor tolerance probes "
            "exclude_duplicates exclude_qcfail exclude_mapq255 split_reads "
            "inversion duplication insertion translocation partner"
        ).split()
        return {key: getattr(self, key) for key in names}

    def windows(self):
        region = region_parts(self.region)
        return region, partner_window(self.partner, region)

    def target(self):
        """The marked event and the query positions."""
        return analysis_positions(
            {kind: getattr(self, kind) for kind in KINDS}, self.probes, *self.windows()
        )

    def phase_options(self):
        self.validate()
        excluded = None
        if self.exclude_target:
            event, positions = self.target()
            excluded = (event.start, event.end) if event else (positions[0], positions[0])
        return dict(
            mapq=self.mapq,
            ignore_rg=self.ignore_rg,
            exclude_target=excluded,
            exclude_duplicates=self.exclude_duplicates,
            exclude_qcfail=self.exclude_qcfail,
            exclude_mapq255=self.exclude_mapq255,
            split_reads=self.split_reads,
        )

    def validate(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if field.default is None and value is None:
                continue
            types = {"bool": (bool,), "str": (str,), "float": (int, float)}.get(
                field.type.split(" | ")[0], (int,)
            )
            if type(value) not in types:
                raise ValueError(tr("Invalid type for {}.", field.name))
        chrom, start, end = region_parts(self.region)
        self.region = f"{chrom}:{start}-{end}"
        if self.phase not in ("hp", "whatshap"):
            raise ValueError(tr("Unknown phasing mode."))
        if self.ignore_rg and self.phase != "whatshap":
            raise ValueError(tr("The ignore_rg option requires WhatsHap."))
        if not 0 <= self.mapq <= 255:
            raise ValueError(tr("MAPQ must be between 0 and 255."))
        if not 0 <= self.min_baseq <= 254 or min(self.min_depth, self.min_alt) < 0:
            raise ValueError(tr("Check minimum base quality and depth thresholds."))
        if min(self.min_clip, self.min_ins) < 1 or not 0 <= self.min_fraction <= 1:
            raise ValueError(tr("Check length thresholds and the non-reference fraction (0–1)."))
        if not (0 <= self.anchor <= 100_000 and 0 <= self.tolerance <= 100_000):
            raise ValueError(tr("Anchor and tolerance must be between 0 and 100,000 bp."))
        if self.depth_max is not None and not 1 <= self.depth_max <= 1_000_000_000:
            raise ValueError(tr("Maximum depth must be between 1 and 1,000,000,000."))
        if self.font_pt is not None and not 4 <= self.font_pt <= 12:
            raise ValueError(tr("Text size must be 4–12 pt."))
        if not 1 <= self.per_hp <= MAX_HP_ROWS or (
            self.unphased is not None and not 0 <= self.unphased <= MAX_UNASSIGNED_ROWS
        ):
            raise ValueError(tr("Display limits out of range (1–500 per HP, 0–1,000 unphased)."))
        if not 0.2 <= self.row_fill <= 1:
            raise ValueError(tr("Relative row height must be between 0.2 and 1."))
        if not (55 <= self.width_mm <= 250 and 30 <= self.height_mm <= 160 and 150 <= self.dpi <= 1200):
            raise ValueError(
                tr("Use a width of 55–250 mm, height of 30–160 mm and resolution of 150–1,200 dpi.")
            )
        if self.width_mm * self.height_mm * (self.dpi / 25.4) ** 2 > 45_000_000:
            raise ValueError(tr("PNG too large. Reduce the resolution or dimensions."))
        if self.tick_step is not None and (self.tick_step < 1 or (end - start) / self.tick_step > 100):
            raise ValueError(tr("Tick spacing too small."))
        event, positions = self.target()
        if self.partner:
            self.partner = "{}:{}-{}".format(*self.windows()[1])
            if self.phase == "whatshap":
                raise ValueError(
                    tr("WhatsHap assigns one window at a time. Use existing HP tags for linked windows.")
                )
        if self.partner or (event and event.kind in NEED_SEGMENTS):
            self.split_reads = True  # These events only exist between two records of a read.
        if self.exclude_target and (self.phase != "whatshap" or not (event or positions)):
            raise ValueError(tr("Target exclusion requires WhatsHap and an event or a query position."))
        if self.clip_after is not None and not start - 1 <= self.clip_after <= end:
            raise ValueError(tr("Soft clip marker outside the window. Correct or clear it."))
        if len(self.transcripts) > 200 or not all(c.isprintable() for c in self.transcripts):
            raise ValueError(tr("List at most 200 characters of gene or transcript names."))
        if len(self.title) > 100 or not all(c.isprintable() for c in self.title):
            raise ValueError(tr("Use a single-line title of at most 100 characters."))
        for color in (self.hp1, self.hp2, self.grey):
            if not re.fullmatch(r"#[a-fA-F0-9]{6}", color):
                raise ValueError(tr("Specify colours as #RRGGBB."))
        return chrom, start, end
