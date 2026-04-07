"""密码加密/解密（基于 Fernet 对称加密）"""
import os
import base64
from cryptography.fernet import Fernet

_KEY_ENV = "DBMASTER_ENCRYPT_KEY"
_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        raw_key = os.environ.get(_KEY_ENV, "")
        if not raw_key:
            # 生成一个固定 key（仅用于开发/测试）
            raw_key = "ZGJndXJ1LWRldi1lbmNyeXB0aW9uLWtleS1mb3ItZGV2ZWxvcA=="
        # 确保是 32 字节 base64
        key_bytes = base64.urlsafe_b64decode(raw_key.encode().ljust(44, b"=")[:44])[:32]
        fernet_key = base64.urlsafe_b64encode(key_bytes)
        _fernet = Fernet(fernet_key)
    return _fernet


def encrypt(plaintext: str) -> str:
    """加密字符串，返回 base64 token"""
    if not plaintext:
        return plaintext
    return _get_fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    """解密 token，返回明文；若失败则原文返回（兼容未加密的测试数据）"""
    if not ciphertext:
        return ciphertext
    try:
        return _get_fernet().decrypt(ciphertext.encode()).decode()
    except Exception:
        return ciphertext  # 兼容未加密存储（开发/测试）


def reset_fernet() -> None:
    """测试时重置"""
    global _fernet
    _fernet = None
