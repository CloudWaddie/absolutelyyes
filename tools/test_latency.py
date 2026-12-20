import unittest

import numpy as np

from replay_latency import compare, finish_ms, native_delay, paired_delays, parse


class LatencyTest(unittest.TestCase):
    def test_serialization_and_idle_reset(self):
        arrival = np.array([0, 100_000, 700_000, 4_000_000])
        np.testing.assert_allclose(finish_ms(arrival, 1.0), [1, 2, 3, 5])

    def test_direction_and_trailing_padding(self):
        ref = parse(b"0,sn,514\n500000,rn,514\n")
        trace = parse(b"0,sn,514\n0,rp,514\n500000,rn,514\n800000,sp,514\n")
        np.testing.assert_allclose(compare(ref, trace, [(2, 1), (2, 0.2)]), [0.5, 0])

    def test_timestamp_change_fails_even_with_matching_counts(self):
        with self.assertRaisesRegex(ValueError, "timestamps"):
            compare(parse(b"0,sn,514\n"), parse(b"1,sn,514\n"), [(1, 1)])

    def test_native_delay_ignores_padding_and_early_packets(self):
        baseline = parse(b"1000000,sn,514\n2000000,rn,514\n")
        candidate = parse(b"0,sn,514\n1500000,sp,514\n3500000,rn,514\n")
        self.assertEqual(native_delay(baseline, candidate), 1.5)
        with self.assertRaisesRegex(ValueError, "counts"):
            native_delay(baseline, parse(b"1000000,sn,514\n"))

    def test_padding_after_the_end_only(self):
        ref = parse(b"0,sn,514\n")
        trace = parse(b"0,sn,514\n1000000,sp,514\n")
        np.testing.assert_allclose(compare(ref, trace, [(1, 1)]), [0])

    def test_pairing_distinguishes_recoveries_from_new_delays(self):
        values = {"base": [10, 0, 2, 0], "new": [0, 1, 5, 0]}
        result = paired_delays(values, [0, 0, 8, 0], "base")
        self.assertEqual(result["noop_positive_vs_high"], 1)
        self.assertEqual(result["new"], {
            "positive_on_otherwise_unaffected": 1,
            "positive_on_already_delayed": 1,
            "avoided_vs_control": 1,
            "introduced_vs_control": 1,
        })

    def test_fifo_matches_direct_recurrence(self):
        rng = np.random.default_rng(1)
        t = rng.integers(0, 2_000_000, 1000).cumsum()
        for service in (0.08224, 0.2272, 1.136):
            expected = []
            end = 0
            for arrival in t:
                end = max(end, arrival / 1e6) + service
                expected.append(end)
            np.testing.assert_allclose(finish_ms(t, service), expected)


if __name__ == "__main__":
    unittest.main()
