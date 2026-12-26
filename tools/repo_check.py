"""Inspect staged or committed Git objects, without importing app code."""

import argparse
import hashlib
import io
import re
import subprocess
import sys
import zlib
from pathlib import Path

FIXTURES = {
    "demo.bam": "626c13172a8b7bf6f8ec5a96e3b0204775b978b6421ecde186304c72653d687d",
    "demo.bam.bai": "78c06086bdb1b59b5365f83bf3bec0a74d4a4fdbfafdd76266f642c92148e10e",
    "exons.bed": "363d642f5dc49c3abdab2112b05dd46f64821ce9b0cbf6a6828a8e0610725636",
    "reference.fa": "5285badbc793546b5f7465a795cc82156bda898a7e5129ba88cc553e5ab9d23c",
    "reference.fa.fai": "3bd22395016d507902280363689609e43cc092cf78c28cdaeea62e66dd168d73",
    "untagged.bam": "797eb3fa359a2b007ea122fa393188d48ed49c714293874372ebbe82a2c31ba6",
    "untagged.bam.bai": "3ef48b8ebb066f97ad5246c2cb4abf720c09263d10791eaf0138ed1edaa14c95",
    "variants.vcf": "ac54c01fc9af4edcb55be49830d89420e838f020ea690c18363b58a04361cd34",
}
# Public HG002 derivatives are separate from synthetic fixtures. No raw inputs.
HG002 = {
    "validation/hg002/expanded/targets.tsv": "c4bbbe9b4f9fad319fc47b580a0d5e76142b547df726ef5398a9a9a883c356f9",
    "validation/hg002/expanded/results.tsv": "f59883cfeaea6cabad6b924e349bab848df66c57ab8f23efe5c55f43d9812dd2",
    "validation/hg002/panels.tsv": "ca6371f8815d2cb700bc63f02e061e33e1bb2e6b66f22e2884fd97b8c97c4a6b",
    "validation/hg002/results.tsv": "dababef226274fd813897726746fba894085d719b93e29ae27b497bd416a8ee3",
    "validation/hg002/sources.sha256": "d91a65583be84ee2fed556b368d0f6dc57c9816f35709adf1f4dd756eb919595",
    "validation/hg002/standard.json": "f87ae599cbc3c97403a216b60bfbca8c797122930bef878f932dabd56083c56e",
    "validation/hg002/full.json": "b86792287326e837d6ba58c49e85181e3dbb27f66561edde7e198825f206c49f",
    "validation/hg002/standard.pdf": "20081f90c4309b28fab36ca854af20d2b38a974fa676681aa108a9ac493b744c",
    "validation/hg002/full.pdf": "9e9e2f47618c49417cef5d9fa2c82447de2c2784955f499d619ad8064c977a49",
    "validation/hg002/standard.svg": "22ed5a7f2edb22c7a6837d56093c53f7b7844aedb93cb9c18f604d428b6d1165",
    "validation/hg002/full.svg": "c66f50eed4605e7e046e8fe743f24e62da7f6fd899f4addf4db3ddf38fe1d8a8",
}
# Only the reviewed public figures, aggregate tables and input fingerprints.
ATLAS = {
    "validation/atlas/encode.pdf": "4a2e95f79564ce7f614601531234b2f53614ae41fbb530f10185e1a7d8bb9507",
    "validation/atlas/giab.pdf": "9900253f24a78f12807b498aa4a47e43e9d1f4dff1838ebf3cb2765c42c3dfd3",
    "validation/atlas/overview.pdf": "c530cc1e5e6d0fbca7108257ca16cc0587e8b436cdb3ffeecb9a169cd17dc50a",
    "validation/atlas/overview.png": "a557517331e4899b46e70eb7ca7dc06ba8bdd7515844ea239315269852395037",
    "validation/atlas/records.sha256": "cf6f788fbaba825ca5d079b443aa8807679a806bcf4259f23319a85382c96541",
    "validation/atlas/results.tsv": "9bf46855973657b7648dfc6bcbdfff48cb33f74d6cc5804889399b0c6beeb201",
    "validation/atlas/sources.sha256": "137851c4ed6e0fcb018ba594333a1a56cf8996b853e9a58c447d6043479664d7",
    "validation/atlas/split.pdf": "1458baf585fa3c9069bf20dba16d662c9ee35ad820f7fd81eb13dcb6bb7c713c",
    "validation/atlas/split.png": "c0c940a355a00f71d16feae221ab2b5e719a6f3ab00a381fcb209697b0656133",
    "validation/atlas/SvimAsm00161479.pdf": "16775a68b01b0597daabaf0f717a83d69b7e8f80b4e55d4243ab15e74d0c9899",
    "validation/atlas/SvimAsm00161636.pdf": "51e8fff83c11ea5ef860f2de613523b74a0941d2eae49aaa5f45b023e19b79ef",
    "validation/atlas/SvimAsm00161750.pdf": "265441990684b0db0fc28bcf305f34b8c76e148759455e87714a12eb49943d8f",
    "validation/atlas/SvimAsm00162212.pdf": "73162538a2ef4461cf91818013513ee12b9c739d13b1ec46a1b9a428b2efc7ba",
    "validation/atlas/SvimAsm00163411.pdf": "dffcac4ad933e0b2710db733acab5bba43bb5edbc3f82964bd781e1c924149cf",
    "validation/atlas/SvimAsm00164060.pdf": "e5403f80415a38eaf9a35c9a428c591ea6981c0011647aefa753c024122f78c0",
    "validation/atlas/SvimAsm00164424.pdf": "4a559f8a1686ab216a386833a244f9bb37853dbc6a181d9b02d9b244ae7f16b3",
    "validation/atlas/SvimAsm00165005.pdf": "6b7c1b6c667f16cb7efd751330ef07c3717e1f15483828d2947171c0361b5a52",
    "validation/atlas/targets.tsv": "f7848a134e944b116c5faddf4318afc022d07cab0c6fd4802f902cf5a70f0e93",
}
ATLAS_FILES = ATLAS.keys() | {
    "validation/atlas/README.md",
    "validation/atlas/acquire.py",
    "validation/atlas/replay.py",
}
FONTS = {
    "studio/fonts/BarlowSemiCondensed-SemiBold.ttf": "bd299f4bc5b44d30be8d42e9bad3a5df7d66af1cd55d0ed72a8b8916360a1424",
    "studio/fonts/IBMPlexMono-Regular.ttf": "6a3412f058c7d8dfd9170c41e85ade48e5156ecb89356110ca57a0a27734af46",
    "studio/fonts/IBMPlexSans-Regular.ttf": "b47ebd72b5ce53b60f909033ff84d6fc12358cc147e2981f8c321ad3f36246b6",
    "studio/fonts/OFL-Barlow.txt": "10b0e6bb43166a50fbe7cde2895bd7f703738a5da843acb5c97c95dc9ea26817",
    "studio/fonts/OFL-Plex.txt": "d741e57d5f865e294df801f96b7b5161a88b211df65887e4358d271c9fc5fb4f",
}
ALLOWED = re.compile(
    r"(?:\.gitignore|\.editorconfig|\.gitattributes|\.githooks/[\w-]+|"
    r"[\w.-]+\.(?:md|py|cmd|ps1|sh|lock|toml)|Guide\.txt|studio/guide\.fr\.txt|"
    r"LICENSE|CITATION\.cff|\.zenodo\.json|"
    r"\.github/(?:workflows/ci\.yml|dependabot\.yml|pull_request_template\.md|"
    r"ISSUE_TEMPLATE/(?:bug|request)\.md)|"
    r"(?:tools|tests|studio|readplate)/[\w/.-]+\.(?:py|sh|ps1)|"
    r"ReadPlate Studio\.cmd|studio/(?:brand\.svg|plates\.js|web\.(?:js|css|html))|"
    r"tests/web_(?:flow|plot|bam|cram|analysis|offline|private|stress)\.cjs|"
    r"web/(?:index\.html|app\.css|bundle\.cjs|(?:app|worker|plot|analysis|bam|cram)\.js)|"
    r"validation/hg002/(?:(?:expanded/)?README\.md|replay\.sh)|"
    r"studio/fonts/README\.md|"
    r"docs/badges/(?:version|cli|hg002)\.svg|"
    r"docs/(?:demo\.html|[\w-]+\.md)|examples/(?:batch|panels)\.tsv|examples/plate\.json|"
    r"examples/(?:del4|del64|clips|unphased|whatshap)/(?:figure\.(?:png|svg|pdf)|"
    r"report\.json|settings\.json|methods\.txt|depth\.tsv|mismatches\.tsv|sampling\.tsv))"
)


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args])


def locked_examples(raw, *, legacy=False):
    examples = {}
    for line in raw.decode("ascii").splitlines():
        digest, sep, name = line.partition("  ")
        if not (
            sep
            and re.fullmatch("[a-f0-9]{64}", digest)
            and name.startswith("examples/")
            and name not in examples
        ):
            raise ValueError("invalid examples.lock")
        examples[name] = digest
    expected = {"examples/data/" + name for name in FIXTURES}
    expected.update(("examples/plate.json", "examples/batch.tsv"))
    expected.update(
        f"examples/{panel}/{file}"
        for panel in ("del64", "del4", "unphased", "clips", "whatshap")
        for file in (
            "figure.pdf",
            "figure.svg",
            "figure.png",
            "methods.txt",
            "depth.tsv",
            "mismatches.tsv",
            "sampling.tsv",
            "settings.json",
            "report.json",
        )
    )
    if legacy:
        expected = {name for name in expected if not name.endswith("/sampling.tsv")}
    if set(examples) != expected:
        raise ValueError("unapproved set of synthetic examples")
    return examples


def verify_example(name, data, hashes):
    if name.startswith("examples/") and hashes.get(name) != hashlib.sha256(data).hexdigest():
        raise ValueError("synthetic file changed, verify provenance before updating examples.lock")


PRIVATE_TEXT = re.compile(
    r"(?i:(?:[a-z]:/users/|/mnt/[a-z]/users/|/home/|/users/)[\w.@-]+"
    # Any folder on a Windows drive, seen from Windows or from WSL.
    r"|(?<![a-z0-9])[a-z]:/[^/\n\"'<>|:*?]{1,64}/|/mnt/[a-z]/[\w.@-]+/"
    r"|-----BEGIN [\w ]*PRIVATE KEY-----"
    r"|\bgh[pousr]_[a-z0-9]{32,}|\bgithub_pat_[a-z0-9_]{40,}|\bglpat-[\w-]{20,}"
    r"|\bxox[abeoprs]-[\w-]{10,}|\bsk-[\w-]{32,}|\bhf_[a-z0-9]{30,}|\bAccountKey=[\w+/=]{40,})"
    r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bAIza[\w-]{35}"
)
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}")
PUBLIC_EMAIL = re.compile(
    r"noreply@github\.com|git@github\.com|.+@users\.noreply\.github\.com"
    r"|.+@(?:[\w-]+\.)*(?:example(?:\.(?:com|net|org))?|invalid|test)",
    re.I,
)


def check_text(text, *, emails=True):
    """Catch likely local paths, addresses and credentials without printing the match."""
    if PRIVATE_TEXT.search(re.sub(r"\\+", "/", text)):
        raise ValueError("potential private path or credential")
    if emails and any(not PUBLIC_EMAIL.fullmatch(found[0]) for found in EMAIL.finditer(text)):
        raise ValueError("potential private email address")


def inflate(data):
    try:
        return zlib.decompressobj().decompress(data, MAX_BLOB)
    except zlib.error:
        raise ValueError("unreadable compressed metadata") from None


def png_metadata(data):
    """Yield the text stored beside the pixels, and anything after the image."""
    at, kind = 8, b""
    while kind != b"IEND":
        end = at + 12 + int.from_bytes(data[at : at + 4], "big")
        kind, body = data[at + 4 : at + 8], data[at + 8 : end - 4]
        if data[:8] != b"\x89PNG\r\n\x1a\n" or len(kind) != 4 or end > len(data):
            raise ValueError("invalid PNG")
        at = end
        if kind in (b"tEXt", b"zTXt", b"iTXt", b"eXIf"):
            yield body
        if kind == b"zTXt":
            yield inflate(body.partition(b"\0")[2][1:])
        elif kind == b"iTXt" and body.partition(b"\0")[2][:1] == b"\1":
            yield inflate(body.split(b"\0", 1)[1][2:].split(b"\0", 2)[-1])
    yield data[at:]


def pdf_metadata(data):
    """Yield everything outside page streams, plus XMP packets and object streams."""
    at = 0
    for stream in re.finditer(rb"\bstream\r?\n(.*?)endstream", data, re.S):
        outside = data[at : stream.start()]
        at = stream.end()
        yield outside
        header = outside.rpartition(b"obj")[2]
        if re.search(rb"/Type\s*/(?:Metadata|ObjStm)\b", header):
            yield inflate(stream[1]) if b"/FlateDecode" in header else stream[1]
    yield data[at:]


def check_metadata(name, data):
    for part in png_metadata(data) if name.endswith(".png") else pdf_metadata(data):
        # PDF also stores strings in hexadecimal. Either format can use UTF-16.
        strings = [bytes.fromhex(h.decode()) for h in re.findall(rb"<((?:[0-9A-Fa-f]{2})+)>", part)]
        for text in (part, *strings):
            check_text(text.replace(b"\0", b" ").decode("latin-1"))
            check_text(text.replace(b"\0", b"").decode("latin-1"))


def check(name, data, *, legacy=False):
    if any(part.lower() in PRIVATE_DIRS for part in name.split("/")[:-1]):
        raise ValueError("private or generated directory")
    if name.startswith("studio/fonts/") and name != "studio/fonts/README.md":
        if FONTS.get(name) != hashlib.sha256(data).hexdigest():
            raise ValueError("unapproved font or license")
        return
    if name.startswith("examples/data/"):
        if FIXTURES.get(name[14:]) != hashlib.sha256(data).hexdigest():
            raise ValueError("unapproved synthetic fixture")
        return
    if name in HG002:
        if hashlib.sha256(data).hexdigest() != HG002[name]:
            raise ValueError("unapproved HG002 derivative")
    elif name in ATLAS:
        expected = ATLAS[name]
        if legacy and name == "validation/atlas/results.tsv":
            expected = "72dffa8dae486e8819e8e85c8e2ce5712c72dd98225b0a8792a3340e7b7ca73d"
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("unapproved atlas derivative")
    elif len(data) > MAX_BLOB or (name not in ATLAS_FILES and not ALLOWED.fullmatch(name)):
        raise ValueError("not a source or approved example")
    check_text(name)
    if name.endswith((".png", ".pdf")):
        check_metadata(name, data)
        return
    source = data.decode("utf-8-sig")
    check_text(source)
    if name.endswith(".py"):
        compile(source, name, "exec")


MAX_BLOB = 2_000_000
PRIVATE_DIRS = {
    ".private",
    ".runtime",
    ".desktop",
    ".venv",
    "results",
    "dist",
    "build",
    "wheels",
    "__pycache__",
}
STUDY = HG002.keys() | {
    "validation/hg002/README.md",
    "validation/hg002/replay.sh",
    "validation/hg002/expanded/README.md",
}
HOOKS = {".githooks/" + name for name in ("commit-msg", "pre-commit", "pre-push")}


def entries(commit=None):
    """Use Git objects throughout, even for partially staged files."""
    raw = git("ls-tree", "-r", "-z", commit) if commit else git("ls-files", "-s", "-z")
    result = {}
    for entry in filter(None, raw.decode("utf-8").split("\0")):
        spec, name = entry.split("\t", 1)
        mode, second, third = spec.split()
        if mode not in ("100644", "100755") or (third != "0" if not commit else second != "blob"):
            raise ValueError("links, submodules or unmerged entries")
        if name in HOOKS and mode != "100755":
            raise ValueError("non-executable repository hook")
        result[name] = third if commit else second
    if not HOOKS <= result.keys() or "examples.lock" not in result:
        raise ValueError("missing repository hooks or example lock")
    if not FONTS.keys() <= result.keys():
        raise ValueError("missing interface font or license")
    # The original release predates the atlas. Keep its exact file policy
    # when checking old Git objects, including the initial push.
    original = result.get("tools/repo_check.py") == "502f9fbeb5a27aede2f90f9d0b308cd680dab863"
    expected = STUDY if original else STUDY | ATLAS_FILES
    if {n for n in result if n.startswith("validation/")} != expected:
        raise ValueError("changed public validation file list")
    return result


def blobs(ids):
    """Check sizes first. Batch reads avoid starting a process for each file."""
    if not ids:
        return
    request = ("\n".join(ids) + "\n").encode("ascii")
    headers = subprocess.check_output(
        ["git", "--no-replace-objects", "cat-file", "--batch-check"], input=request
    ).splitlines()
    for oid, header in zip(ids, headers, strict=True):
        key, kind, size = header.decode("ascii").split()
        if key != oid or kind != "blob" or not 0 <= int(size) <= MAX_BLOB:
            raise ValueError("invalid or oversized Git blob")
    stream = io.BytesIO(
        subprocess.check_output(["git", "--no-replace-objects", "cat-file", "--batch"], input=request)
    )
    for header in headers:
        if stream.readline() != header + b"\n":
            raise ValueError("unexpected Git object")
        data = stream.read(int(header.split()[2]))
        if stream.read(1) != b"\n":
            raise ValueError("incomplete Git object")
        yield data


def check_snapshot(commit=None, seen=None):
    """Check each distinct path, content and expected digest once per run."""
    files = entries(commit)
    # The first two commits have the same pinned eight-file panels. Accept
    # their exact manifest only in history. New index checks require nine files.
    legacy = bool(commit and files["examples.lock"] == "31c0d9d2e3ece716f4e8ffb0ba68f0722e704f81")
    hashes = locked_examples(next(blobs([files["examples.lock"]])), legacy=legacy)
    if {n for n in files if n.startswith("examples/")} != hashes.keys():
        raise ValueError("changed synthetic file list")
    if seen is None:
        seen = set()
    todo = [
        (name, oid, hashes.get(name), legacy)
        for name, oid in files.items()
        if (name, oid, hashes.get(name), legacy) not in seen
    ]
    for start in range(0, len(todo), 32):
        chunk = todo[start : start + 32]
        for item, data in zip(chunk, blobs([oid for _, oid, _, _ in chunk]), strict=True):
            name, oid, _, _ = item
            try:
                check(name, data, legacy=legacy)
                verify_example(name, data, hashes)
            except (ValueError, SyntaxError) as error:
                reason = (
                    "invalid text or Python syntax"
                    if isinstance(error, (UnicodeError, SyntaxError))
                    else str(error)
                )
                raise ValueError(f"blob {oid[:12]} ({reason})") from None
            seen.add(item)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Check all staged files (also the default).")
    parser.add_argument("--message", type=Path, help="Check a pending commit message instead of files.")
    args = parser.parse_args()
    if args.message:
        check_text(args.message.read_text(encoding="utf-8-sig"))
    else:
        check_snapshot()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        reason = str(error) if type(error) is ValueError else "unreadable message or Git objects"
        sys.exit(f"ReadPlate rejected the commit: {reason}")
