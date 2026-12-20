import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from paired_summary import summarize
from replay_audit import prepare
from replay_cost import count_information, measure


def add(archive, name, data):
    entry = tarfile.TarInfo(name)
    entry.size = len(data)
    archive.addfile(entry, io.BytesIO(data))


class ReplayTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def fixture(self, duplicate=False):
        path = self.root / "source.tar"
        with tarfile.open(path, "w") as archive:
            meta = {"monitored": {"8": {"paths": list(range(10))}}}
            add(archive, "own/sites.json", json.dumps(meta).encode())
            for page in range(10):
                for visit in (9, 8, 6, 4, 2, 0):
                    size = 1 if duplicate else 1 + 10 * page + visit
                    data = f"0,s,{size}\n".encode() * 10
                    add(archive, f"own/8/0008-{page:04}-{visit:04}.log", data)
        return path

    def test_reused_digits_and_missing_visits(self):
        out = self.root / "run"
        with redirect_stdout(io.StringIO()):
            prepare(self.fixture(), out)
        audit = json.loads((out / "audit.json").read_text())
        self.assertGreater(audit["discarded"]["incorrect_page_indices"], 0)
        self.assertEqual(audit["replay"]["unique_captures"], 60)
        self.assertEqual(audit["replay"]["reference_split"]["test_rows_in_training_pool"], 0)
        for line in (out / "manifest.tsv").read_text().splitlines():
            target, source, digest = line.split("\t")
            self.assertEqual(target.split("-")[1], source.split("-")[1])
            self.assertEqual(hashlib.sha256((out / "input" / target).read_bytes()).hexdigest(), digest)

    def test_duplicate_contents_fail(self):
        with self.assertRaisesRegex(ValueError, "Duplicate capture"):
            prepare(self.fixture(duplicate=True), self.root / "run")

    def test_padding_limit_and_retention(self):
        folder = self.root / "ripple"
        (folder / "0").mkdir(parents=True)
        reference = {"0/a.log": ((1, 0), 0)}
        path = folder / "0/a.log"
        with self.assertRaisesRegex(ValueError, "Unexpected IDs"):
            measure(folder, reference)
        path.write_bytes(b"0,sn,514\n" + 92 * b"1,sp,514\n")
        result = measure(folder, reference)
        self.assertEqual(result["max_padding_one_side"], 92)
        self.assertEqual(result["normal_count_mismatches"], 0)
        path.write_bytes(93 * b"1,sp,514\n")
        with self.assertRaisesRegex(ValueError, "Exceeded Ripple"):
            measure(folder, reference)

    def test_count_information(self):
        self.assertEqual(count_information([(0, 1), (1, 1)]), 0)
        self.assertEqual(count_information([(0, 1), (1, 2)]), 1)

    def test_asymmetric_endpoint_caps(self):
        folder = self.root / "shoal-asym"
        (folder / "0").mkdir(parents=True)
        reference = {"0/a.log": ((0, 1), 0)}
        path = folder / "0/a.log"
        at_limit = b"0,rn,514\n" + 128 * b"1,sp,514\n" + 960 * b"2,rp,514\n"
        path.write_bytes(at_limit)
        self.assertEqual(measure(folder, reference)["max_padding_total"], 1088)
        for direction in ("sp", "rp"):
            path.write_bytes(at_limit + f"3,{direction},514\n".encode())
            with self.assertRaisesRegex(ValueError, "Exceeded Shoal-asym"):
                measure(folder, reference)

    def test_site_pairing_and_condition_check(self):
        for name in ("noop", "front-ft1", "ripple"):
            scores = {str(i): (i % 2 + int(name != "ripple")) / 2 for i in range(99)}
            data = {
                "train": 4158, "test": 1782, "classes": 99, "data": f"seed-0/{name}",
                "per_class": scores, "acc": round(sum(scores.values()) / 99, 4),
            }
            path = self.root / f"{name}.json"
            path.write_text(json.dumps(data))
        diff = summarize(self.root)["paired_differences_pp"]["ripple minus front-ft1"]
        self.assertEqual(diff["site_bootstrap_95"], [-50, -50])
        data["data"] = "seed-1/ripple"
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "Wrong condition"):
            summarize(self.root)

    def test_pair_against_drift_b_without_historical_controls(self):
        for name, score in (("drift-b", 0.5), ("drift-b-light", 0.25)):
            data = {
                "train": 4158, "test": 1782, "classes": 99, "data": f"seed-0/{name}",
                "per_class": {str(i): score for i in range(99)}, "acc": score,
            }
            (self.root / f"{name}.json").write_text(json.dumps(data))
        summary = summarize(self.root, ["drift-b-light"], reference="drift-b")
        diff = summary["paired_differences_pp"]["drift-b-light minus drift-b"]
        self.assertEqual(diff["site_bootstrap_95"], [-25, -25])
        with self.assertRaisesRegex(ValueError, "Wrong condition"):
            summarize(self.root, ["drift-b-light"], reference="drift-b", simulator_seed=2)

    def test_replications_keep_sites_paired_across_seeds(self):
        folders = [self.root / str(i) for i in range(2)]
        for seed, folder in enumerate(folders):
            folder.mkdir()
            for name in ("drift-b", "drift-b-light"):
                rates = {
                    str(i): 0.5 if name == "drift-b" else float((i + seed) % 2)
                    for i in range(99)
                }
                data = {
                    "train": 4158, "test": 1782, "classes": 99, "data": f"seed-{seed}/{name}",
                    "per_class": rates, "acc": round(sum(rates.values()) / 99, 4),
                }
                (folder / f"{name}.json").write_text(json.dumps(data))
        summary = summarize(folders[0], ["drift-b-light"], "drift-b", replicates=folders[1:])
        diff = summary["paired_differences_pp"]["drift-b-light minus drift-b"]
        self.assertEqual(diff["site_bootstrap_95"], [0, 0])
        self.assertEqual(summary["accuracy"]["drift-b-light"], 0.5)
        self.assertEqual(set(summary["accuracy_by_simulator_seed"]), {"0", "1"})


if __name__ == "__main__":
    unittest.main()
