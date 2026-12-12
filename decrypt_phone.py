import boto3
import base64

kms = boto3.client("kms")

KEY_ID = "arn:aws:kms:us-east-1:189750306283:key/0ebf2d6a-a7fb-4b66-aa52-7c4afb163607"


def decrypt_phone(ciphertext_b64: str, user_id: str) -> str:

    resp = kms.decrypt(
        KeyId=KEY_ID,
        CiphertextBlob=base64.b64decode(
            ciphertext_b64, validate=True
        ),
        EncryptionContext={"user_id": user_id}
    )

    return resp["Plaintext"].decode("utf-8")


def lambda_handler(event, context):

    ciphertext = event.get("phoneEncrypted")
    user_id = event.get("user_id")

    # Validate the encrypted phone number and user ID
    if not isinstance(ciphertext, str) or not ciphertext:
        raise ValueError("Missing encrypted phone number")

    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("Invalid user ID")

    # Decrypt the phone number
    phone = decrypt_phone(ciphertext, user_id)

    return {
        "phone": phone
    }