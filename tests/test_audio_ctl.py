import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import audio_ctl  # noqa: E402


class TestAudioCtl(unittest.TestCase):
    def test_parse_wpctl_volume(self):
        self.assertEqual(audio_ctl.parse_wpctl_volume("Volume: 0.69"), (0.69, False))
        self.assertEqual(audio_ctl.parse_wpctl_volume("Volume: 0.42 [MUTED]"), (0.42, True))
        self.assertIsNone(audio_ctl.parse_wpctl_volume("No output"))

    def test_format_pw_params_clamps(self):
        gains = [20.0, -20.0, 3.5] + [0.0] * 7
        pod = audio_ctl.format_pw_params(gains)
        self.assertIn('"eq_band_1:Gain" 12.00', pod)
        self.assertIn('"eq_band_2:Gain" -12.00', pod)
        self.assertIn('"eq_band_3:Gain" 3.50', pod)
        self.assertIn('"eq_band_10:Gain" 0.00', pod)

    def test_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "eq.json"
            state = {"enabled": True, "gains": [1.5] * 10, "prev_sink_id": 92}
            audio_ctl.save_eq_state(state, p)
            loaded = audio_ctl.load_eq_state(p)
            self.assertEqual(loaded, state)


if __name__ == "__main__":
    unittest.main()
