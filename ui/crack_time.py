"""Password crack-time estimation logic.

Pure logic — no Qt dependencies except for theme color lookups.
"""

import math

from .theme import THEME


class CrackTimeEstimator:
    """Estimates how long a password would take to crack under various attacks.

    Based on entropy calculation + standard guess-rate assumptions used in the
    security industry (NIST SP 800-63B and zxcvbn-style scenarios).
    """

    # Guesses per second under different attack scenarios
    SCENARIOS = [
        ("online_throttled",   "Online · throttled",    100,        "Web login form with rate-limiting (typical)"),
        ("online_unthrottled", "Online · unthrottled",  10_000,     "Poorly secured server, no rate limit"),
        ("offline_slow",       "Offline · slow hash",   10_000,     "Database leak, password hashed with bcrypt/Argon2"),
        ("offline_fast",       "Offline · fast hash",   10_000_000_000, "Database leak, password hashed with MD5/SHA1"),
        ("offline_gpu_farm",   "Offline · GPU farm",    100_000_000_000_000, "Nation-state or crime ring with massive GPU cluster"),
    ]

    # Common passwords list (top patterns) — instant crack regardless of length
    COMMON_PASSWORDS = {
        "password", "123456", "12345678", "qwerty", "abc123", "monkey",
        "letmein", "dragon", "111111", "baseball", "iloveyou", "trustno1",
        "1234567", "sunshine", "master", "123123", "welcome", "shadow",
        "ashley", "football", "jesus", "michael", "ninja", "mustang",
        "password1", "passw0rd", "p@ssword", "admin", "login", "qwerty123",
    }

    @staticmethod
    def calculate_entropy(password: str) -> float:
        """Returns entropy in bits, accounting for actual character classes used."""
        if not password:
            return 0.0
        charset = 0
        if any(c.islower() for c in password): charset += 26
        if any(c.isupper() for c in password): charset += 26
        if any(c.isdigit() for c in password): charset += 10
        if any(not c.isalnum() for c in password): charset += 33  # printable symbols
        if charset == 0:
            return 0.0
        return len(password) * math.log2(charset)

    @classmethod
    def estimate(cls, password: str) -> dict:
        """Returns a dict with entropy, scenario times, and a verdict."""
        if not password:
            return {
                "entropy": 0.0,
                "guesses": 0,
                "scenarios": {key: 0 for key, *_ in cls.SCENARIOS},
                "is_common": False,
                "verdict": "empty",
            }

        # Common-password check trumps everything
        is_common = password.lower() in cls.COMMON_PASSWORDS
        entropy = cls.calculate_entropy(password)
        # Average attacker finds password halfway through — divide by 2
        guesses = (2 ** entropy) / 2 if not is_common else 1

        scenarios = {}
        for key, _, rate, _ in cls.SCENARIOS:
            scenarios[key] = guesses / rate

        # Verdict based on the *offline_fast* time — that's the realistic
        # threat model for a database leak
        offline_fast_seconds = scenarios["offline_fast"]
        if is_common:
            verdict = "instant"
        elif offline_fast_seconds < 1:
            verdict = "instant"
        elif offline_fast_seconds < 60:
            verdict = "seconds"
        elif offline_fast_seconds < 3600:
            verdict = "minutes"
        elif offline_fast_seconds < 86400:
            verdict = "hours"
        elif offline_fast_seconds < 86400 * 30:
            verdict = "days"
        elif offline_fast_seconds < 86400 * 365:
            verdict = "months"
        elif offline_fast_seconds < 86400 * 365 * 100:
            verdict = "years"
        elif offline_fast_seconds < 86400 * 365 * 1_000_000:
            verdict = "centuries"
        else:
            verdict = "eternity"

        return {
            "entropy": entropy,
            "guesses": guesses,
            "scenarios": scenarios,
            "is_common": is_common,
            "verdict": verdict,
        }

    @staticmethod
    def format_duration(seconds: float) -> str:
        """Human-readable duration. Goes from 'instant' to 'heat death of universe'."""
        if seconds < 0.001: return "instant"
        if seconds < 1:     return f"{seconds*1000:.0f} ms"
        if seconds < 60:    return f"{seconds:.1f} sec"
        if seconds < 3600:  return f"{seconds/60:.1f} min"
        if seconds < 86400: return f"{seconds/3600:.1f} hr"

        days = seconds / 86400
        if days < 30:    return f"{days:.1f} days"
        if days < 365:   return f"{days/30:.1f} months"

        years = days / 365
        if years < 1_000:           return f"{years:.0f} years"
        if years < 1_000_000:       return f"{years/1_000:.1f}K years"
        if years < 1_000_000_000:   return f"{years/1_000_000:.1f}M years"
        if years < 1_000_000_000_000: return f"{years/1_000_000_000:.1f}B years"
        return "longer than the age of the universe"

    @staticmethod
    def verdict_color(verdict: str) -> str:
        """Theme color for a given verdict label."""
        return {
            "empty":     THEME['text_mute'],
            "instant":   THEME['danger'],
            "seconds":   THEME['danger'],
            "minutes":   THEME['danger'],
            "hours":     THEME['warn'],
            "days":      THEME['warn'],
            "months":    THEME['warn'],
            "years":     THEME['success'],
            "centuries": THEME['accent'],
            "eternity":  THEME['accent'],
        }.get(verdict, THEME['text'])

    @staticmethod
    def verdict_label(verdict: str) -> str:
        """Human-readable verdict for display."""
        return {
            "empty":     "—",
            "instant":   "INSTANTLY CRACKABLE",
            "seconds":   "VERY WEAK",
            "minutes":   "WEAK",
            "hours":     "MEDIOCRE",
            "days":      "FAIR",
            "months":    "GOOD",
            "years":     "STRONG",
            "centuries": "VERY STRONG",
            "eternity":  "PRACTICALLY UNCRACKABLE",
        }.get(verdict, verdict.upper())

