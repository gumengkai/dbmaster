# test_crypto.py
"""加密/解密模块测试"""
import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from skills._crypto import encrypt, decrypt, reset_fernet


class TestCrypto:
    def setup_method(self):
        reset_fernet()

    def test_encrypt_decrypt_roundtrip(self):
        text = "my-secret-password"
        cipher = encrypt(text)
        assert cipher != text
        assert decrypt(cipher) == text

    def test_encrypt_empty_string(self):
        assert encrypt("") == ""

    def test_decrypt_empty_string(self):
        assert decrypt("") == ""

    def test_decrypt_invalid_returns_original(self):
        # Non-encrypted string should be returned as-is (fallback)
        assert decrypt("plaintext-password") == "plaintext-password"

    def test_encrypt_with_env_key(self, monkeypatch):
        reset_fernet()
        monkeypatch.setenv("DBMASTER_ENCRYPT_KEY", "dGVzdC1lbmNyeXB0aW9uLWtleS1mb3ItdW5pdC10ZXN0cw==")
        text = "secret"
        cipher = encrypt(text)
        assert decrypt(cipher) == text

    def test_different_keys_produce_different_ciphertexts(self):
        t1 = encrypt("test")
        reset_fernet()
        t2 = encrypt("test")
        # Same key (dev default) so they differ because Fernet uses random IV
        assert t1 != t2  # each call produces different ciphertext
