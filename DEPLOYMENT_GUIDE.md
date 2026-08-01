# Cloud Config Reviewer — Deployment Guide & Weekend Plan

Architecture: **Browser (S3 static site) → API Gateway → Lambda (static analysis + Bedrock call) → DynamoDB (history log)**

Deadline reminder: Aug 3, 2026, 1:00 PM PT. Build today (Day 1), finish + write the article tomorrow (Day 2).

---

## Day 1 — Get it working end-to-end (aim: 3–4 hrs)

### Step 1: Enable Bedrock model access (5 min)
1. AWS Console → **Amazon Bedrock** → **Model access** (left sidebar).
2. Click **Modify model access**, enable **Amazon Nova Lite** (or Nova Micro — cheaper/faster, both work fine for this).
3. Save. Access is usually granted instantly for Nova models.

### Step 2: Create the DynamoDB table (3 min)
1. Console → **DynamoDB** → **Create table**.
2. Table name: `CloudConfigReviewerHistory`
3. Partition key: `id` (String)
4. Leave defaults (on-demand capacity) → **Create table**.

### Step 3: Create the Lambda execution role (5 min)
1. Console → **IAM** → **Roles** → **Create role**.
2. Trusted entity: **AWS service** → **Lambda**.
3. Skip attaching managed policies for now → name it `CloudConfigReviewerLambdaRole` → **Create role**.
4. Open the role → **Add permissions** → **Create inline policy** → switch to **JSON** tab.
5. Paste the contents of `lambda_execution_policy.json` (included in this project) → **Review** → name it `CloudConfigReviewerPolicy` → **Create policy**.

### Step 4: Create the Lambda function (10 min)
1. Console → **Lambda** → **Create function**.
2. Author from scratch. Name: `cloudConfigReviewer`. Runtime: **Python 3.12**.
3. Under **Change default execution role** → **Use an existing role** → select `CloudConfigReviewerLambdaRole`.
4. Create function.
5. In the **Code** tab, delete the placeholder code and paste the full contents of `lambda_function.py`.
6. Click **Deploy**.
7. Go to **Configuration → General configuration → Edit** → set **Timeout** to `30 sec` (Bedrock calls need more than the 3-sec default).
8. (Optional) **Configuration → Environment variables** → add `BEDROCK_MODEL_ID` = `amazon.nova-lite-v1:0` if you want to change models later without editing code.

### Step 5: Test the Lambda directly (5 min)
1. In the Lambda console, go to the **Test** tab.
2. Create a new test event with this body (this simulates what API Gateway will send):
   ```json
   {
     "body": "{\"policy\": \"{\\\"Version\\\":\\\"2012-10-17\\\",\\\"Statement\\\":[{\\\"Effect\\\":\\\"Allow\\\",\\\"Action\\\":\\\"s3:*\\\",\\\"Resource\\\":\\\"*\\\"}]}\"}"
   }
   ```
3. Run the test. You should get back a 200 response with `issues` and an `explanation` field.
4. If it errors on `bedrock:InvokeModel` — double check Step 1 (model access) and Step 3 (IAM policy resource ARN matches your region/model).

### Step 6: Create the API Gateway (10 min)
1. Console → **API Gateway** → **Create API** → **HTTP API** → **Build**.
2. Add integration: **Lambda** → select `cloudConfigReviewer`.
3. Route: `POST /review`.
4. Stage: keep default `$default` (auto-deploy on).
5. **Create**.
6. Go to the API → **CORS** (left sidebar) → **Configure**:
   - Access-Control-Allow-Origin: `*`
   - Access-Control-Allow-Headers: `content-type`
   - Access-Control-Allow-Methods: `POST, OPTIONS`
   - Save.
7. Copy the **Invoke URL** shown at the top of the API page (e.g. `https://abc123.execute-api.us-east-1.amazonaws.com`). Your full endpoint is `<invoke-url>/review`.

### Step 7: Wire up the frontend (5 min)
1. Open `index.html` in a text editor.
2. Replace the `API_ENDPOINT` constant with your real endpoint from Step 6 (`.../review`).
3. Test locally first: just double-click `index.html` to open it in a browser, click "Load risky sample" → "Review Policy". You should see results.
   - If you get a CORS error in the browser console, re-check Step 6.

### Step 8: Host the frontend on S3 (10 min)
1. Console → **S3** → **Create bucket**. Name it something unique, e.g. `cloud-config-reviewer-<yourname>`.
2. Uncheck **Block all public access** (needed for a public static site) → acknowledge the warning.
3. Upload your edited `index.html`.
4. Bucket → **Properties** tab → scroll to **Static website hosting** → **Edit** → Enable → Index document: `index.html` → Save.
5. Bucket → **Permissions** tab → **Bucket policy** → paste (replace `YOUR-BUCKET-NAME`):
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Sid": "PublicReadGetObject",
       "Effect": "Allow",
       "Principal": "*",
       "Action": "s3:GetObject",
       "Resource": "arn:aws:s3:::YOUR-BUCKET-NAME/*"
     }]
   }
   ```
6. Go back to **Properties → Static website hosting** and copy the **bucket website endpoint URL** — that's your live app link.

**End of Day 1 checkpoint:** you should have a working public URL where you can paste a policy and get real results back.

---

## Day 2 — Polish + write the article (aim: 2–3 hrs)

1. **Test both sample policies** (`sample_policies/risky_policy.json` and `safe_policy.json`) on your live app and screenshot the results — you'll want these images in the article.
2. **Check DynamoDB** → Table → Explore table items → confirm entries are logging after each review. Screenshot this too (shows the "history" angle even if you don't build a UI for it).
3. **Write the Builder Center article.** Structure to match their required sections exactly:

   | Section | What to write |
   |---|---|
   | Title | `Weekend Annoying Task Challenge: Cloud Config Reviewer` |
   | Tag | `#productivity` |
   | Vision & What it does | The annoying task: manually reasoning about IAM least-privilege every time you write a policy. Tie it to your SAA-C03 prep. |
   | How You Built It | Mention the deliberate split: deterministic rule checks first, Bedrock only for explanation — and why (repeatability, avoids AI "guessing" at security issues). Mention any real debugging moment (e.g. IAM role permissions, Bedrock model access, CORS). |
   | AWS Services Used | API Gateway → Lambda → Bedrock (Nova Lite) → DynamoDB → S3 (static hosting). Include a simple architecture diagram (see below). |
   | What You Learned | Tie back to SAA-C03 concepts: least privilege, condition keys, resource-based vs identity-based policies, wildcard risk. |
   | Link | Your S3 website URL + GitHub repo link |

4. **Push code to GitHub** (public repo) — include `lambda_function.py`, `index.html`, `lambda_execution_policy.json`, and this guide. Article requirements accept a repo link as the "working app" proof even without a live URL, but having both is stronger.
5. **Submit before Aug 3, 1:00 PM PT** — don't wait until the last hour, the article needs 500+ words and a review pass.

---

## Quick architecture diagram (for the article)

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

## Troubleshooting cheat sheet
- **"AccessDeniedException" on bedrock:InvokeModel** → re-check Step 1 (model access) and that the IAM policy resource ARN's region matches where you're calling Bedrock from.
- **CORS error in browser console** → re-check API Gateway CORS config (Step 6) — this is the #1 time sink in these builds.
- **Lambda times out** → confirm timeout is set to 30 sec (Step 4.7), Bedrock calls can take a few seconds.
- **S3 site shows "Access Denied"** → bucket policy (Step 8.5) not saved correctly, or "Block public access" still on.
