# ☁️ Cloud Config Reviewer

An AI-assisted IAM policy auditor built for the AWS Weekend Annoying Task Challenge.

**Live demo:** http://cloud-config-reviewer-manoj.s3-website.ap-south-1.amazonaws.com/

## The annoying task it solves

Writing IAM policies means manually reasoning about least-privilege every single time — did I scope this resource correctly? Did I leave a wildcard action in? Is there a condition I'm missing? It's tedious and easy to get wrong, especially while learning for the AWS Solutions Architect Associate (SAA-C03) exam.

Cloud Config Reviewer takes an IAM policy JSON and tells you exactly what's risky, why it matters, and how to fix it — in seconds.

## How it works

1. **Deterministic static analysis runs first.** The Lambda function parses the policy JSON and checks for known IAM risk patterns: wildcard actions (`"Action": "*"` or `"s3:*"`), wildcard resources, high-risk actions (like `iam:CreateAccessKey`, `iam:PassRole`), missing `Condition` blocks on risky permissions, wildcard principals, and risky use of `NotAction`/`NotResource`. This step is 100% code — same input always produces the same findings, no AI guessing involved.
2. **Amazon Bedrock (Nova Lite) explains the findings.** The raw findings get passed to Bedrock, which turns them into plain-English risk explanations and concrete JSON fixes.
3. **DynamoDB logs a summary of every check** for history tracking.

This split matters: the "brain" that decides what's wrong is deterministic and testable, and the AI only handles the explanation layer — not the security judgment.

## Architecture

```
[Browser: S3 static site]
        |
        | POST /review (IAM policy JSON)
        v
[API Gateway - HTTP API]
        |
        v
[Lambda: cloudConfigReviewer]
   |-- Static rule checks (wildcard action/resource, missing condition, etc.)
   |-- Bedrock (Nova Lite): explain findings in plain English
   |-- DynamoDB: log check history
        |
        v
[Response: issues[] + explanation] --> rendered in browser
```

## AWS services used

- **AWS Lambda** — runs the static analysis + orchestrates the Bedrock call
- **Amazon Bedrock (Nova Lite)** — generates plain-English explanations and fixes
- **Amazon API Gateway (HTTP API)** — exposes the Lambda as a public POST endpoint
- **Amazon DynamoDB** — logs review history
- **Amazon S3** — hosts the static frontend

## Files

| File | Purpose |
|---|---|
| `lambda_function.py` | Core Lambda handler — static IAM checks + Bedrock explanation call |
| `index.html` | Frontend — paste a policy, see results |
| `lambda_execution_policy.json` | IAM permissions the Lambda needs (Bedrock invoke, DynamoDB write, logs) |
| `sample_policies/risky_policy.json` | Test policy with multiple intentional IAM issues |
| `sample_policies/safe_policy.json` | Test policy with no issues (validates no false positives) |
| `DEPLOYMENT_GUIDE.md` | Full step-by-step console deployment instructions |

## Try it

Open the live demo above, click **"Load risky sample"**, then **"Review Policy"** to see it flag real IAM issues with explanations and fixes.
