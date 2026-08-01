"""
Cloud Config Reviewer - Lambda handler
---------------------------------------
Flow:
  1. Receives an IAM policy JSON from the frontend (via API Gateway).
  2. Runs deterministic static analysis (no AI) to find real IAM risks:
     wildcard actions, wildcard resources, missing conditions on
     high-risk actions, wildcard principals, NotAction/NotResource use.
  3. Sends the FINDINGS (not the raw policy) to Amazon Bedrock, which
     turns them into plain-English explanations + fixes.
  4. Logs a summary of the check to DynamoDB (optional history feature).

This split matters for the article: the analysis is deterministic and
repeatable (same input -> same flags every time). Bedrock only explains
WHY it matters and HOW to fix it - it never decides what's wrong.
"""

import json
import os
import boto3
from datetime import datetime, timezone

REGION = os.environ.get("BEDROCK_REGION", "us-east-1")
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0")
TABLE_NAME = os.environ.get("TABLE_NAME", "CloudConfigReviewerHistory")

bedrock = boto3.client("bedrock-runtime", region_name=REGION)
dynamodb = boto3.resource("dynamodb")

# Actions that are dangerous even without a wildcard, because they can be
# used for privilege escalation or full account takeover.
HIGH_RISK_ACTIONS = {
    "iam:*",
    "iam:CreateUser",
    "iam:CreateAccessKey",
    "iam:AttachUserPolicy",
    "iam:AttachRolePolicy",
    "iam:PutUserPolicy",
    "iam:PutRolePolicy",
    "iam:PassRole",
    "iam:CreatePolicyVersion",
    "sts:AssumeRole",
    "*:*",
    "*",
}


def analyze_policy(policy: dict) -> list:
    """Deterministic rule-based checks. Returns a list of issue dicts."""
    issues = []
    statements = policy.get("Statement", [])
    if isinstance(statements, dict):
        statements = [statements]

    for idx, stmt in enumerate(statements):
        effect = stmt.get("Effect", "")
        if effect != "Allow":
            continue  # We only flag risky ALLOWs, not explicit denies

        actions = stmt.get("Action", [])
        if isinstance(actions, str):
            actions = [actions]

        resources = stmt.get("Resource", [])
        if isinstance(resources, str):
            resources = [resources]

        condition = stmt.get("Condition")
        principal = stmt.get("Principal")
        not_action = stmt.get("NotAction")
        not_resource = stmt.get("NotResource")

        # 1. Wildcard / high-risk actions
        for action in actions:
            if action == "*":
                issues.append({
                    "statement": idx,
                    "severity": "HIGH",
                    "issue": "Action is wildcard '*'",
                    "detail": "Grants every permission across every AWS service.",
                })
            elif action.endswith(":*"):
                service = action.split(":")[0]
                issues.append({
                    "statement": idx,
                    "severity": "MEDIUM",
                    "issue": f"Service-level wildcard action '{action}'",
                    "detail": f"Grants all actions within the {service} service, not just the ones needed.",
                })
            elif action in HIGH_RISK_ACTIONS:
                issues.append({
                    "statement": idx,
                    "severity": "HIGH",
                    "issue": f"High-risk action '{action}' allowed",
                    "detail": "This action can be used for privilege escalation (e.g. creating new admin credentials).",
                })

        # 2. Wildcard resource
        if "*" in resources:
            issues.append({
                "statement": idx,
                "severity": "HIGH",
                "issue": "Resource is wildcard '*'",
                "detail": "Applies to every resource in the account instead of a specific ARN.",
            })

        # 3. Missing Condition on a risky permission
        risky_present = any(
            a in HIGH_RISK_ACTIONS or a.endswith(":*") or a == "*" for a in actions
        )
        if risky_present and not condition:
            issues.append({
                "statement": idx,
                "severity": "MEDIUM",
                "issue": "No Condition block on a risky permission",
                "detail": "A Condition (e.g. require MFA, restrict source IP, restrict by org ID) would reduce the blast radius.",
            })

        # 4. Wildcard principal (relevant for resource-based policies, e.g. S3 bucket policies)
        if principal == "*" or principal == {"AWS": "*"}:
            issues.append({
                "statement": idx,
                "severity": "HIGH",
                "issue": "Principal is wildcard '*'",
                "detail": "Allows access from any AWS account, or even anonymous/public access.",
            })

        # 5. NotAction / NotResource - commonly misunderstood, easy to over-grant
        if not_action:
            issues.append({
                "statement": idx,
                "severity": "MEDIUM",
                "issue": "Uses NotAction",
                "detail": "NotAction grants every action EXCEPT the ones listed - it's easy to accidentally over-grant.",
            })
        if not_resource:
            issues.append({
                "statement": idx,
                "severity": "MEDIUM",
                "issue": "Uses NotResource",
                "detail": "NotResource applies to every resource EXCEPT the ones listed - same over-grant risk as NotAction.",
            })

    return issues


def explain_with_bedrock(issues: list) -> str:
    """Send only the structured findings to Bedrock for a plain-English explanation."""
    if not issues:
        findings_text = "No issues were found by the static analyzer."
    else:
        findings_text = json.dumps(issues, indent=2)

    prompt = f"""You are an AWS IAM security reviewer helping a student learning for the
AWS Solutions Architect Associate exam. A static analyzer already found these
issues in an IAM policy:

{findings_text}

For each issue:
1. Explain the real-world risk in one or two plain-English sentences.
2. Give a concrete fix. Show a corrected JSON snippet where useful.

If there are no issues, congratulate the user briefly and give one extra
least-privilege tip they might not know. Keep the whole response concise
and beginner-friendly - use short headers per issue, not long paragraphs."""

    response = bedrock.invoke_model(
        modelId=BEDROCK_MODEL_ID,
        body=json.dumps({
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"maxTokens": 900, "temperature": 0.3},
        }),
    )
    result = json.loads(response["body"].read())
    return result["output"]["message"]["content"][0]["text"]


def log_to_dynamodb(issues: list):
    """Best-effort logging. Never fails the request if this errors out."""
    try:
        table = dynamodb.Table(TABLE_NAME)
        now = datetime.now(timezone.utc)
        table.put_item(Item={
            "id": str(now.timestamp()),
            "timestamp": now.isoformat(),
            "issue_count": len(issues),
            "severities": [i["severity"] for i in issues],
        })
    except Exception as e:  # noqa: BLE001
        print(f"DynamoDB logging skipped: {e}")


def _response(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "OPTIONS,POST",
        },
        "body": json.dumps(body),
    }


def lambda_handler(event, context):
    # Handle CORS preflight
    if event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return _response(200, {})

    try:
        body = json.loads(event.get("body", "{}"))
        policy_text = body.get("policy", "")
        policy = json.loads(policy_text)
    except Exception as e:  # noqa: BLE001
        return _response(400, {"error": f"Invalid JSON policy: {str(e)}"})

    issues = analyze_policy(policy)
    explanation = explain_with_bedrock(issues)
    log_to_dynamodb(issues)

    return _response(200, {
        "issue_count": len(issues),
        "issues": issues,
        "explanation": explanation,
    })
