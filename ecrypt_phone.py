import json
import boto3, base64
import re
kms = boto3.client("kms")

KEY_ID = "alias/phone-encryption"

def encrypt_phone(phone: str, user_id: str) -> str:
    resp = kms.encrypt(
        KeyId=KEY_ID,
        Plaintext=phone.encode("utf-8"),
        EncryptionContext={"user_id": user_id},
    )
    return base64.b64encode(resp["CiphertextBlob"]).decode("utf-8")

def lambda_handler(event, context):

    phone = event.get("phone")
    user_id = event.get("user_id")

    if not isinstance(phone, str) or not re.fullmatch(
        r"\+[1-9][0-9]{1,14}", phone
    ):
        raise ValueError("Invalid phone number format")

    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("Invalid user ID")

    encrypted_phone = encrypt_phone(phone, user_id)

    return {
        "phoneEncrypted": encrypted_phone
    }
