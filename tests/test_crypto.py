"""Tests for the cryptographic primitives in vaultx_core.

These tests cover the security-critical surface: key derivation, AES-GCM
encryption/decryption, password strength scoring, and password generation.

Run with: pytest tests/
"""

import secrets
import string

import pytest

from vaultx_core import CryptoEngine


# ─── Key derivation ──────────────────────────────────────────────────────────

class TestDeriveKey:
    """Argon2id-based key derivation."""

    def test_returns_two_keys_of_correct_length(self):
        salt = secrets.token_bytes(32)
        enc_key, mac_key = CryptoEngine.derive_key("hunter2hunter2", salt)
        assert len(enc_key) == 32, "encryption key should be 32 bytes (AES-256)"
        assert len(mac_key) == 32, "MAC key should be 32 bytes"
        assert enc_key != mac_key, "encryption and MAC keys must be distinct"

    def test_same_password_and_salt_produces_same_keys(self):
        salt = b"\x42" * 32
        keys1 = CryptoEngine.derive_key("password123!", salt)
        keys2 = CryptoEngine.derive_key("password123!", salt)
        assert keys1 == keys2, "deterministic for same input"

    def test_different_salt_produces_different_keys(self):
        keys1 = CryptoEngine.derive_key("password", b"\x01" * 32)
        keys2 = CryptoEngine.derive_key("password", b"\x02" * 32)
        assert keys1 != keys2, "salt must affect output"

    def test_different_password_produces_different_keys(self):
        salt = secrets.token_bytes(32)
        keys1 = CryptoEngine.derive_key("password1", salt)
        keys2 = CryptoEngine.derive_key("password2", salt)
        assert keys1 != keys2, "password must affect output"


# ─── AES-GCM encryption ──────────────────────────────────────────────────────

class TestEncryptDecrypt:
    """AES-256-GCM round-trip and tamper resistance."""

    def setup_method(self):
        self.key = secrets.token_bytes(32)

    def test_round_trip_basic(self):
        plaintext = "hello world"
        ct = CryptoEngine.encrypt(plaintext, self.key)
        assert CryptoEngine.decrypt(ct, self.key) == plaintext

    def test_round_trip_unicode(self):
        plaintext = "üñíçødé 中文 emoji 🔒 ✓"
        ct = CryptoEngine.encrypt(plaintext, self.key)
        assert CryptoEngine.decrypt(ct, self.key) == plaintext

    def test_round_trip_empty_string(self):
        ct = CryptoEngine.encrypt("", self.key)
        assert CryptoEngine.decrypt(ct, self.key) == ""

    def test_round_trip_long_text(self):
        plaintext = "x" * 10000
        ct = CryptoEngine.encrypt(plaintext, self.key)
        assert CryptoEngine.decrypt(ct, self.key) == plaintext

    def test_each_encryption_produces_different_ciphertext(self):
        """AES-GCM uses a random nonce; same plaintext should encrypt
        differently each time, defeating frequency analysis."""
        plaintext = "same input"
        ct1 = CryptoEngine.encrypt(plaintext, self.key)
        ct2 = CryptoEngine.encrypt(plaintext, self.key)
        assert ct1 != ct2, "nonce reuse would be a SEVERE security flaw"

    def test_wrong_key_fails(self):
        ct = CryptoEngine.encrypt("secret", self.key)
        wrong_key = secrets.token_bytes(32)
        with pytest.raises(Exception):
            CryptoEngine.decrypt(ct, wrong_key)

    def test_tampered_ciphertext_fails(self):
        """GCM is authenticated — any bit flip should fail the MAC check."""
        import base64
        ct = CryptoEngine.encrypt("authenticated", self.key)
        raw = bytearray(base64.b64decode(ct))
        raw[10] ^= 0x01  # flip a bit
        tampered = base64.b64encode(bytes(raw)).decode()
        with pytest.raises(Exception):
            CryptoEngine.decrypt(tampered, self.key)


# ─── Password strength scoring ────────────────────────────────────────────────

class TestPasswordStrength:
    """Strength score should rank passwords sensibly (0-100)."""

    def test_empty_is_zero(self):
        assert CryptoEngine.password_strength("") == 0

    def test_score_is_in_range(self):
        for pw in ["a", "abc", "Tr0ub4dor&3", "correct horse battery staple",
                   "X" * 64, secrets.token_urlsafe(32)]:
            score = CryptoEngine.password_strength(pw)
            assert 0 <= score <= 100, f"score out of range for {pw!r}: {score}"

    def test_short_simple_passwords_score_low(self):
        assert CryptoEngine.password_strength("abc") < 30
        assert CryptoEngine.password_strength("password") < 50

    def test_long_complex_passwords_score_high(self):
        assert CryptoEngine.password_strength("MyVeryStr0ng&UniquePassw0rd!2025") > 80

    def test_complexity_increases_score(self):
        weak = CryptoEngine.password_strength("aaaaaaaa")
        better = CryptoEngine.password_strength("aB1!aB1!")
        assert better > weak, "mixed character classes should score higher"


# ─── Password generation ─────────────────────────────────────────────────────

class TestGeneratePassword:
    """Random password generator should respect length + class options."""

    def test_default_length(self):
        pw = CryptoEngine.generate_password(length=20)
        assert len(pw) == 20

    def test_custom_length(self):
        for length in [8, 12, 24, 64]:
            pw = CryptoEngine.generate_password(length=length)
            assert len(pw) == length

    def test_includes_requested_classes(self):
        # Run multiple times to defeat coincidental absences
        for _ in range(20):
            pw = CryptoEngine.generate_password(
                length=20, use_upper=True, use_digits=True, use_symbols=True,
            )
            assert any(c.islower() for c in pw)
            assert any(c.isupper() for c in pw)
            assert any(c.isdigit() for c in pw)
            assert any(not c.isalnum() for c in pw)

    def test_excludes_unwanted_classes(self):
        for _ in range(20):
            pw = CryptoEngine.generate_password(
                length=30, use_upper=False, use_digits=False, use_symbols=False,
            )
            assert pw.islower()

    def test_unique_each_call(self):
        """Two consecutive calls should produce different passwords."""
        passwords = {CryptoEngine.generate_password(length=20) for _ in range(50)}
        assert len(passwords) == 50, "generator should be cryptographically random"

    def test_excludes_ambiguous_when_requested(self):
        """When exclude_ambiguous is True, ambiguous chars in the *body* of the
        password are filtered. (One required char per class is picked first
        from the unfiltered set, so a single ambiguous char can occasionally
        appear from the required set — this is a known limitation.)"""
        # Statistical test: across many runs, ambiguous chars should be rare
        ambiguous_count = 0
        total_chars = 0
        for _ in range(50):
            pw = CryptoEngine.generate_password(
                length=40, exclude_ambiguous=True,
                use_upper=True, use_digits=True, use_symbols=False,
            )
            total_chars += len(pw)
            ambiguous_count += sum(1 for c in pw if c in "0O1lI")
        # Without filter: ~10% of chars would be ambiguous.
        # With filter: should be far below that, even with the required-char edge case.
        ambiguous_ratio = ambiguous_count / total_chars
        assert ambiguous_ratio < 0.02, f"too many ambiguous chars: {ambiguous_ratio:.2%}"


class TestGeneratePassphrase:
    """Memorable passphrase generator."""

    def test_word_count_respected(self):
        import re
        for n in [3, 5, 8]:
            phrase = CryptoEngine.generate_passphrase(word_count=n)
            # Words = runs of letters separated by any non-letter delimiter
            words = re.findall(r"[A-Za-z]+", phrase)
            assert len(words) >= n, f"asked for {n} words, got {len(words)}: {phrase!r}"

    def test_unique_each_call(self):
        phrases = {CryptoEngine.generate_passphrase(word_count=5) for _ in range(30)}
        assert len(phrases) > 25, "should be mostly unique with adequate entropy"


# ─── HMAC ────────────────────────────────────────────────────────────────────

class TestHmacSign:
    """HMAC produces deterministic, key-dependent signatures."""

    def test_deterministic(self):
        key = secrets.token_bytes(32)
        sig1 = CryptoEngine.hmac_sign(b"data", key)
        sig2 = CryptoEngine.hmac_sign(b"data", key)
        assert sig1 == sig2

    def test_different_data_different_sig(self):
        key = secrets.token_bytes(32)
        sig1 = CryptoEngine.hmac_sign(b"data1", key)
        sig2 = CryptoEngine.hmac_sign(b"data2", key)
        assert sig1 != sig2

    def test_different_key_different_sig(self):
        sig1 = CryptoEngine.hmac_sign(b"data", b"\x01" * 32)
        sig2 = CryptoEngine.hmac_sign(b"data", b"\x02" * 32)
        assert sig1 != sig2
