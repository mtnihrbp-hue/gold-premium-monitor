"""The war switch (the owner, 2027-01-02): while it is on, NIGHT's headline sides and the "In short" instructions say "a longer war"
and "a ceasefire or deal" where they said "a strike" and "a deal". config/config.json, "lens", "war"; absent or false means the
words of before, byte for byte. One definition, read once, from the file beside the source tree (the working directory does not
matter); a file that cannot be read means off."""
import json
import os

CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "config.json")
_state = {}


def on():
    """Whether the wartime words are in force."""
    if "on" not in _state:
        try:
            with open(CONFIG, encoding="utf-8") as f:
                _state["on"] = bool(((json.load(f) or {}).get("lens") or {}).get("war", False))
        except (OSError, ValueError):
            _state["on"] = False
    return _state["on"]
