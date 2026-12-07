import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "custom_files/usr/lib/air6-nr/start.sh").read_text()
SIM = "8900000000000000001"


def shell_function(name):
    return re.search(rf"(?m)^{re.escape(name)}\(\) \{{\n[\s\S]*?^\}}", SOURCE)[0]


class SimPinBootTest(unittest.TestCase):
    def run_pin(self, record, iccid, cpin="SIM PIN"):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "pin"
            verified = Path(tmp) / "verify-attempted"
            cache.write_text(record + "\n")
            script = r'''
at() {
    case "$1" in
        'AT+CPIN?')
            if [ -e "$ATTEMPT" ]; then printf '+CPIN: READY\nOK\n'; else printf '+CPIN: %s\nOK\n' "$CPIN"; fi ;;
        'AT+ICCID') printf '%s\n' "$ICCID_REPLY" ;;
        *) exit 89 ;;
    esac
}
timeout() { printf verified >"$ATTEMPT"; }
sleep() { :; }
log() { :; }
'''
            unlock = shell_function("try_auto_pin_unlock").replace("/var/run/.air6_sim_pin", '"$PIN_CACHE"')
            result = subprocess.run(
                ["sh", "-c", script + shell_function("rf_at_ok") + "\n" + unlock + "\ntry_auto_pin_unlock"],
                env=dict(os.environ, PIN_CACHE=str(cache), ATTEMPT=str(verified), CPIN=cpin, ICCID_REPLY=iccid),
                capture_output=True,
            )
            return result.returncode, verified.exists(), cache.exists()

    def test_matching_sim_pin(self):
        self.assertEqual(self.run_pin(f"{SIM}|1234", f"+ICCID: {SIM}\nOK"), (0, True, True))

    def test_missing_iccid_never_attempts_pin(self):
        self.assertEqual(self.run_pin(f"{SIM}|1234", "ERROR"), (1, False, True))

    def test_different_iccid_discards_pin(self):
        self.assertEqual(self.run_pin(f"{SIM}|1234", "+ICCID: 8900000000000000002\nOK"), (1, False, False))

    def test_legacy_unbound_pin_is_discarded(self):
        self.assertEqual(self.run_pin("1234", f"+ICCID: {SIM}\nOK"), (1, False, False))

    def test_pin2_is_a_different_state(self):
        self.assertEqual(self.run_pin(f"{SIM}|1234", f"+ICCID: {SIM}\nOK", "SIM PIN2"), (1, False, True))


if __name__ == "__main__":
    unittest.main()
