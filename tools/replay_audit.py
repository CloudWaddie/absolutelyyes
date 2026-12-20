"""Reconstruct the discarded sample and prepare distinct inputs for Maybenot."""

import argparse
import hashlib
import json
import tarfile
from collections import Counter, defaultdict
from pathlib import Path


def read_archive(path):
    groups = defaultdict(list)
    background = 0
    seen = set()
    with tarfile.open(path) as archive:
        metadata = json.load(archive.extractfile("own/sites.json"))["monitored"]
        for member in archive:
            if not member.isfile() or not member.name.endswith(".log"):
                continue
            root, folder, name = Path(member.name).parts
            if root != "own" or not member.size:
                raise ValueError(member.name)
            if folder.startswith("u"):
                background += 1
                continue
            site, page, visit = map(int, Path(name).stem.split("-"))
            if str(site) != folder or name != f"{site:04}-{page:04}-{visit:04}.log":
                raise ValueError(member.name)
            if not 0 <= page < 10 or len(set(metadata[folder]["paths"])) != 10:
                raise ValueError(f"Check path metadata: {folder}")
            data = archive.extractfile(member).read()
            digest = hashlib.sha256(data).hexdigest()
            if digest in seen:
                raise ValueError(f"Duplicate capture: {member.name}")
            seen.add(digest)
            last = -1
            lines = data.splitlines()
            if len(lines) < 8:
                raise ValueError(member.name)
            for row in lines:
                time, direction, size = row.split(b",")
                if direction not in (b"s", b"r") or not 0 < int(size) <= 65535 or int(time) < max(0, last):
                    raise ValueError(member.name)
                last = int(time)
            groups[site, page].append((name, digest, data))
    for values in groups.values():
        values.sort()
        if len({name for name, _, _ in values}) != len(values):
            raise ValueError("Duplicate input name")
    return groups, background


def split_audit(rows, held_out):
    train = {digest for page, _, digest in rows if page not in held_out}
    test = [digest for page, _, digest in rows if page in held_out]
    return {
        "test_page_indices": sorted(held_out),
        "test_rows": len(test),
        "test_rows_in_training_pool": sum(d in train for d in test),
        "unique_overlapping_captures": len(set(test) & train),
        "test_rows_sourced_outside_test_pages": sum(
            page in held_out and source not in held_out for page, source, _ in rows
        ),
    }


def summarize(rows):
    return {
        "rows": len(rows),
        "unique_captures": len({digest for _, _, digest in rows}),
        "incorrect_page_indices": sum(page != source for page, source, _ in rows),
        "project_split": split_audit(rows, {2, 4, 8}),
        "reference_split": split_audit(rows, {8, 9}),
    }


def prepare(archive, out):
    groups, background = read_archive(archive)
    sites = sorted({site for site, _ in groups})
    counts = Counter(len(groups[s, p]) for s in sites for p in range(10))
    eligible = [s for s in sites if all(len(groups[s, p]) >= 6 for p in range(10))]
    old, new, manifest = [], [], []
    out.mkdir(parents=True, exist_ok=False)
    for index, site in enumerate(eligible):
        folder = out / "input" / str(index)
        folder.mkdir(parents=True)
        pool = [item for p in range(10) for item in groups[site, p]]
        for page in range(10):
            matches = [item for item in pool if f"{page:04}" in item[0]]
            for name, digest, _ in matches[:6]:
                old.append((page, int(name.split("-")[1]), digest))
            for visit, (name, digest, data) in enumerate(groups[site, page][:6]):
                target = folder / f"{index:04}-{page:04}-{visit:04}.log"
                target.write_bytes(data)
                manifest.append(f"{index}/{target.name}\t{name}\t{digest}\n")
                new.append((page, int(name.split("-")[1]), digest))
    audit = {
        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "monitored": sum(len(values) for values in groups.values()),
        "background_excluded": background,
        "sites": len(sites),
        "visits_per_page_histogram": dict(sorted(counts.items())),
        "eligible_sites": len(eligible),
        "discarded": summarize(old),
        "replay": summarize(new),
        "manifest_sha256": hashlib.sha256("".join(manifest).encode()).hexdigest(),
    }
    (out / "manifest.tsv").write_text("".join(manifest))
    (out / "audit.json").write_text(json.dumps(audit, indent=2) + "\n")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    prepare(args.archive, args.out)
