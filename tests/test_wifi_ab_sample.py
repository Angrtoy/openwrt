import importlib.util
import json
from pathlib import Path
import unittest


MODULE = Path(__file__).resolve().parents[1] / "scripts/wifi_ab_sample.py"
SPEC = importlib.util.spec_from_file_location("wifi_ab_sample", MODULE)
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


def fixture(mode, wan, active, busy, peer_age, packets, power="16"):
    iface = "air6-mld" if mode == "mlo" else "air6-5g"
    mlo = "MLD with links:\nchannel 6 (2437 MHz), width: 20 MHz, center1: 2437 MHz\ntxpower 17 dBm\n"
    return f"""[wan]
true
{wan}
[lan]
1
3
[ap:{iface}]
{mlo if mode == "mlo" else ""}channel 149 (5745 MHz), width: 80 MHz, center1: 5775 MHz
txpower {power}.00 dBm
[survey:{iface}]
Survey data from {iface}
frequency: 5745 MHz [in use]
channel active time: {active} ms
channel busy time: {busy} ms
[stations:{iface}]
Station 02:00:00:00:00:01 (on {iface})
rx packets: {packets}
tx packets: {packets * 3}
tx retries: 0
tx failed: 0
connected time: {peer_age} seconds
"""


def with_stations(body):
    text = fixture("mlo", 100, 10000, 500, 100, 10)
    return text.partition("[stations:air6-mld]\n")[0] + "[stations:air6-mld]\n" + body


def station(body):
    return "Station 02:00:00:00:00:01 (on air6-mld)\n" + body


class WifiAbSampleTests(unittest.TestCase):
    def test_same_5ghz_settings_are_checked_after_sampling(self):
        first = PROBE.parse_sample(fixture("mlo", 100, 10000, 500, 100, 10))
        second = PROBE.parse_sample(fixture("mlo", 110, 20000, 1000, 110, 11))
        result = PROBE.summarize([first, second])
        self.assertEqual(result["mode"], "mlo")
        self.assertEqual(result["airtime_busy_percent"], {"5745": 5.0})
        self.assertEqual(result["peer_counter_deltas"]["rx packets"], 1)
        self.assertTrue(result["lan_carrier_unchanged"])
        self.assertNotIn("02:00", str(result))
        single = PROBE.summarize([PROBE.parse_sample(fixture("5g", 110, 20000, 1500, 110, 11))])
        self.assertTrue(PROBE.compare(result, single)["power_match_observed"])
        with self.assertRaisesRegex(ValueError, "different driver-reported"):
            PROBE.compare(result, {**single, "five_txpower_dbm": 20})
        with self.assertRaisesRegex(ValueError, "different 5 GHz"):
            PROBE.compare(result, {**single, "five": (36, 5180, 80, 5210)})

    def test_counter_reset_and_wan_reconnect_are_not_speed_samples(self):
        first = PROBE.parse_sample(fixture("mlo", 100, 10000, 500, 100, 100))
        second = PROBE.parse_sample(fixture("mlo", 8, 200, 10, 8, 25))
        result = PROBE.summarize([first, second])
        self.assertFalse(result["wan_uptime_nondecreasing"])
        self.assertEqual(result["observed_peer_transitions"], 1)
        self.assertIsNone(result["peer_counter_deltas"])
        self.assertEqual(result["airtime_busy_percent"], {})

    def test_top_level_and_links_use_independent_counters(self):
        samples = []
        for n in (0, 1):
            body = station(f"""\trx packets: {100 + n * 10}
\ttx packets: {200 + n * 20}
\tLink 0:
\t\taddress: 02:00:00:00:00:02
\t\trx packets: {90 + n * 2}
\t\ttx retries: {2 + n * 2}
\tLink 1:
\t\taddress: 02:00:00:00:00:03
\t\trx packets: {10 + n * 8}
\t\ttx packets: {60 + n * 14}
\tconnected time: {100 + n * 10} seconds
""")
            samples.append(PROBE.parse_sample(with_stations(body)))
        result = PROBE.summarize(samples)
        self.assertEqual(result["peer_counter_deltas"], {
            "rx packets": 10, "tx packets": 20, "tx retries": None, "tx failed": None,
        })
        self.assertEqual(result["peer_link_counter_deltas"], {
            "0": {"rx packets": 2, "tx packets": None, "tx retries": 2, "tx failed": None},
            "1": {"rx packets": 8, "tx packets": 14, "tx retries": None, "tx failed": None},
        })
        self.assertEqual(result["peer_link_counter_observations"]["0"]["tx packets"], 0)
        self.assertNotRegex(json.dumps(result), PROBE.MAC.pattern)

    def test_link_only_data_never_invents_station_or_link_tx_counters(self):
        before, after = [PROBE.parse_sample(with_stations(station(f"""\tconnected time: {time} seconds
\tLink 1:
\t\trx packets: {packets}
"""))) for time, packets in ((30, 15), (40, 15))]
        result = PROBE.summarize([before, after])
        self.assertEqual(result["intervals_with_peer_counters"], 0)
        self.assertIsNone(result["peer_counter_deltas"])
        self.assertEqual(result["peer_link_counter_deltas"]["1"]["rx packets"], 0)
        self.assertIsNone(result["peer_link_counter_deltas"]["1"]["tx packets"])

    def test_station_and_link_generations_and_resets_are_kept_separate(self):
        baseline = station("\tconnected time: 20 seconds\n\tassociated at [boottime]: 1.250s\n"
                           "\trx packets: 10\n\tLink 1:\n\t\taddress: 02:00:00:00:00:03\n\t\trx packets: 8\n")
        new_data = baseline.replace("20 seconds", "30 seconds").replace("rx packets: 10", "rx packets: 11")
        before = PROBE.parse_sample(with_stations(baseline))
        reassoc = PROBE.parse_sample(with_stations(new_data.replace("1.250s", "30.250s")))
        result = PROBE.summarize([before, reassoc])
        self.assertEqual(result["observed_peer_transitions"], 1)
        self.assertIsNone(result["peer_counter_deltas"])
        self.assertEqual(result["peer_link_counter_deltas"], {})

        for changed in (new_data.replace("rx packets: 8", "rx packets: 7"),
                        new_data.replace("02:00:00:00:00:03", "02:00:00:00:00:04"),
                        new_data.partition("\tLink 1:")[0]):
            result = PROBE.summarize([before, PROBE.parse_sample(with_stations(changed))])
            self.assertEqual(result["peer_counter_deltas"]["rx packets"], 1)
            self.assertEqual(result["peer_link_counter_deltas"], {})

        reset = PROBE.parse_sample(with_stations(new_data.replace("rx packets: 11", "rx packets: 9")))
        result = PROBE.summarize([before, reset])
        self.assertEqual(result["observed_peer_counter_resets"], 1)
        self.assertIsNone(result["peer_counter_deltas"])

    def test_missing_station_dump_and_generation_are_not_an_empty_station_list(self):
        known = PROBE.parse_sample(fixture("mlo", 100, 10000, 500, 100, 10))
        missing = PROBE.parse_sample(with_stations("[stations-unavailable:air6-mld]\n"))
        result = PROBE.summarize([known, missing])
        self.assertEqual(result["associated_min_max"], [1, 1])
        self.assertEqual(result["station_samples_available"], 1)
        self.assertIsNone(result["observed_peer_transitions"])
        self.assertIsNone(result["peer_counter_deltas"])
        empty = PROBE.parse_sample(with_stations(""))
        self.assertEqual(PROBE.summarize([known, empty])["observed_peer_transitions"], 1)

        unknown_age = PROBE.parse_sample(with_stations(station("\trx packets: 99\n")))
        self.assertIsNone(PROBE.summarize([known, unknown_age])["peer_counter_deltas"])

    def test_only_current_ap_frequencies_contribute_survey_results(self):
        for mode, iface in (("5g", "air6-5g"), ("mlo", "air6-mld")):
            samples = []
            for n in (1, 2):
                surveyed = f"""Survey data from {iface}
frequency: 2437 MHz [in use]
channel active time: {1000 * n} ms
channel busy time: {500 * n} ms
"""
                text = fixture(mode, 100 + n, 10000 * n, 500 * n, 20 + n, n)
                text = text.replace(f"[stations:{iface}]", surveyed + f"[stations:{iface}]")
                samples.append(PROBE.parse_sample(text))
            result = PROBE.summarize(samples)
            expected = {"5745": 5.0}
            if mode == "mlo":
                expected["2437"] = 50.0
            self.assertEqual(result["airtime_busy_percent"], expected)
