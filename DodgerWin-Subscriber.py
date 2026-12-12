import json
import os
import boto3
from botocore.exceptions import ClientError
from datetime import datetime, timezone

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(os.environ["SUBSCRIBERS_TABLE"])

lambda_client = boto3.client("lambda")


def encrypt_phone(phone, subscriber_id):

    result = lambda_client.invoke(
        FunctionName=os.environ["PHONE_ENCRYPTION_FUNCTION"],
        InvocationType="RequestResponse",
        Payload=json.dumps({
            "phone": phone,
            "user_id": subscriber_id
        }).encode("utf-8")
    )

    if result.get("FunctionError") or result.get("StatusCode") != 200:
        raise RuntimeError("Phone encryption failed")

    payload = json.loads(result["Payload"].read())
    ciphertext = payload.get("phoneEncrypted")

    if not isinstance(ciphertext, str) or not ciphertext:
        raise RuntimeError("Invalid phone encryption response")

    return ciphertext


def lambda_handler(event, context):

    # Only process account confirmation events
    if event.get("triggerSource") != "PostConfirmation_ConfirmSignUp":
        return event

    attributes = event["request"]["userAttributes"]

    subscriber_id = attributes["sub"]
    email = attributes.get("email")
    phone = attributes.get("phone_number")

    # Email is required
    if not email:
        raise ValueError("Email address is required")

    # Obtain verification status from Cognito
    email_verified = (
        str(attributes.get("email_verified", "false")).lower() == "true"
        and bool(email)
    )

    phone_verified = (
        str(attributes.get("phone_number_verified", "false")).lower() == "true"
        and bool(phone)
    )

    timestamp = datetime.now(timezone.utc).isoformat()

    # Create the subscriber record
    item = {
        "subscriberID": subscriber_id,
        "emailVerified": email_verified,
        "phoneVerified": phone_verified,
        "emailSubscribed": False,
        "smsSubscribed": False,
        "subscribed": False,
        "createdAt": timestamp,
        "updatedAt": timestamp
    }

    # Only store verified email addresses
    if email_verified:
        item["email"] = email

    # Phone number is optional
    # Encrypt it before writing it to DynamoDB
    if phone:
        item["phoneEncrypted"] = encrypt_phone(
            phone,
            subscriber_id
        )

    try:
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(subscriberID)"
        )

        print("Subscriber successfully added.")

    except ClientError as error:

        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            print("Subscriber already exists.")
        else:
            raise

    return event