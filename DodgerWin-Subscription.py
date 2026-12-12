
import json
import os
import boto3
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(os.environ["SUBSCRIBERS_TABLE"])


def response(status, body):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store"
        },
        "body": json.dumps(body)
    }


def lambda_handler(event, context):

    # Obtain identity from the API Gateway JWT authorizer
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )

    subscriber_id = claims.get("sub")

    if not subscriber_id or claims.get("token_use") != "access":
        return response(401, {
            "message": "Unauthorized"
        })

    # Determine the HTTP request method
    http_method = (
        event.get("requestContext", {})
        .get("http", {})
        .get("method")
    )

    # Route the request to the appropriate function
    if http_method == "GET":
        return get_subscription(subscriber_id)

    if http_method == "PATCH":
        return update_subscription(event, subscriber_id)

    return response(405, {
        "message": "Method not allowed"
    })


def get_subscription(subscriber_id):

    try:
        result = table.get_item(
            Key={
                "subscriberID": subscriber_id
            },
            ConsistentRead=True,
            ProjectionExpression=(
                "emailVerified, emailSubscribed, "
                "phoneVerified, smsSubscribed, subscribed"
            )
        )

        subscriber = result.get("Item")

        if subscriber is None:
            return response(404, {
                "message": "Subscriber not found"
            })

        return response(200, {
            "emailVerified": subscriber.get(
                "emailVerified", False
            ),
            "emailSubscribed": subscriber.get(
                "emailSubscribed", False
            ),
            "phoneVerified": subscriber.get(
                "phoneVerified", False
            ),
            "smsSubscribed": subscriber.get(
                "smsSubscribed", False
            ),
            "subscribed": subscriber.get(
                "subscribed", False
            )
        })

    except ClientError:

        print("Database retrieval failed.")

        return response(500, {
            "message": "Unable to retrieve subscription"
        })


def update_subscription(event, subscriber_id):

    # Validate the request body
    try:
        body = json.loads(event.get("body") or "{}")
    except (ValueError, TypeError):
        return response(400, {
            "message": "Invalid JSON"
        })

    if (
        not isinstance(body, dict)
        or set(body) != {"emailSubscribed"}
        or not isinstance(body["emailSubscribed"], bool)
    ):
        return response(400, {
            "message": "emailSubscribed must be a boolean"
        })

    email_subscribed = body["emailSubscribed"]
    updated_at = datetime.now(timezone.utc).isoformat()

    # Preserve existing SMS subscription preferences
    possible_states = [True] if email_subscribed else [False, True]

    for overall_subscribed in possible_states:

        # Prevent creation of nonexistent subscriber records
        condition = Attr("subscriberID").exists()

        if email_subscribed:

            # Require a verified email before subscribing
            condition = (
                condition
                & Attr("emailVerified").eq(True)
                & Attr("email").exists()
            )

        elif overall_subscribed:

            condition = condition & Attr("smsSubscribed").eq(True)

        else:

            condition = condition & (
                Attr("smsSubscribed").eq(False)
                | Attr("smsSubscribed").not_exists()
            )

        try:
            table.update_item(
                Key={
                    "subscriberID": subscriber_id
                },
                UpdateExpression=(
                    "SET emailSubscribed = :email, "
                    "subscribed = :overall, "
                    "updatedAt = :time"
                ),
                ExpressionAttributeValues={
                    ":email": email_subscribed,
                    ":overall": overall_subscribed,
                    ":time": updated_at
                },
                ConditionExpression=condition
            )

            return response(200, {
                "message": "Subscription updated successfully",
                "emailSubscribed": email_subscribed,
                "subscribed": overall_subscribed
            })

        except ClientError as error:

            if (
                error.response["Error"]["Code"]
                == "ConditionalCheckFailedException"
            ):
                continue

            print("Database update failed.")

            return response(500, {
                "message": "Unable to update subscription"
            })

    return response(409, {
        "message": "Subscriber not found or subscription requirements not met"
    })
