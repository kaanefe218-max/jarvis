"""Senaryo ↔ animasyon motoru ortak sözlüğü (senarist yalnız bunları kullanabilir; motor hepsini çizer/çalar)."""

SHOT_TYPES = ("wide", "medium", "close", "extreme_close", "two_shot", "over_shoulder", "insert", "low_angle", "high_angle")
CAMERA_MOVES = ("static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down", "handheld", "dutch", "crash_zoom")
ACTIONS = ("idle", "talk", "walk_in", "walk_out", "turn", "point", "shrug", "cross_arms", "look_around", "step_back", "run",
           "hold_prop", "gasp", "nod", "shake_head")
SFX = ("rain", "thunder", "wind", "footsteps", "door", "heartbeat", "phone_buzz", "glass", "siren", "whoosh", "static", "knock",
       "clock", "crowd", "car", "drip", "radio")
LIGHTING = ("normal", "flicker", "lightning", "police", "candle", "screen_glow", "spotlight", "dim", "sunset")
MUSIC = ("calm", "uneasy", "tense", "chase", "sad", "reveal")
PURPOSES = ("hook", "setup", "plant", "reveal", "twist", "dilemma", "cliffhanger", "emotion", "escalation")
THREAT_WORDS = ("don't", "dont", "dead", "die", "kill", "run", "blood", "behind", "gone", "missing", "never", "lie", "lying", "help",
                "stop", "hide", "watch", "wrong", "trapped", "nobody", "alone", "tonight", "before", "last", "who", "why", "what")
