# Questions the professor is likely to ask (and our answers)

The questions we noted from other groups' presentations, answered for Smart Swap. Anyone on the
team may be picked to present, so everyone should be able to answer these.

**What was the starting point of the project?**
Our project idea document (Smart Swap) and two public data sources: Open Food Facts (crowdsourced
nutrition data for millions of products, free API) and TheMealDB (free recipe API). We started from an
empty AWS Academy Learner Lab account; everything is built from scratch in Terraform and Python.

**What was the impact / amount of work?**
About 13 Lambda functions, 5 DynamoDB tables, 2 S3 buckets, a Step Functions pipeline, Cognito,
API Gateway, CloudFront, SQS + DLQ, SNS and CloudWatch, which comes to over 100 AWS resources, all as code. A ranking
algorithm with an explainable score, a PWA frontend, 53 automated tests and a CI/CD pipeline with
security scans. (Adjust with the real numbers and how you split the work.)

**Give us the big picture before the details.**
Three flows on shared data: (1) the user searches → API Gateway → Lambda ranks alternatives from
DynamoDB; (2) every week EventBridge → Step Functions refreshes products and recipes into S3 and
DynamoDB; (3) CloudWatch watches both and emails us via SNS. Everything is serverless and pay-per-use.

**Is it serverless?** Yes, completely. No EC2, no containers, no VPC. Idle cost is close to zero.

**Why no VPC / NAT Gateway / EC2?**
Lambdas outside a VPC already have internet access (needed for the food APIs) and reach DynamoDB/S3
through IAM-authenticated HTTPS endpoints. A VPC would force a NAT Gateway (~$32/month idle) to get
the same internet access back. Nothing needs to run 24/7, so EC2 would be paying for idle time.

**How do you make sure nobody can use your API?**
Cognito JWT authorizer on API Gateway (signature, issuer, audience, expiry are checked before any Lambda
runs), user id taken from the token, CORS limited to our domain, throttling, input validation, private S3
buckets with presigned URLs, CloudFront security headers. We have a smoke test in the pipeline that
calls the API without a token and with a forged one and expects 401.

**Does Cognito give the user a token?**
Yes: an ID token, an access token (both valid 60 min) and a refresh token (7 days, revoked on sign-out).
The browser sends the ID token as `Authorization: Bearer …`.

**Why do you use SQS in front of the Lambda?**
To decouple the user's search from saving new products. The search answers immediately; a worker
saves products in batches, with retries and a dead-letter queue. If DynamoDB throttles, users don't notice.

**In what scenario is it possible to have duplicated messages?**
SQS standard is at-least-once. If the consumer Lambda times out after writing but before the message
is deleted, it is delivered again; also two users can discover the same product at the same time. Our
write is idempotent (conditional put by barcode, only if newer), so duplicates have no effect.

**Why did you decide to use SNS?**
To notify the team: weekly ingestion report and CloudWatch alarms. It is the native target for alarms and
Step Functions results, and it lets us add Slack/SMS subscribers without changing code.

**If you emailed every client, would that scale?**
Not with SNS email subscriptions (manual confirmation per address, no personalization). For users we would
use SES with templates, an SQS queue to stay under sending quotas, and unsubscribe preferences in DynamoDB.
That is why SNS is only used for operations.

**What happens if one part fails while the others keep working? Is it a problem?**
Each failure is contained: see the resilience table in ARCHITECTURE.md. Examples: one category failing in
the ingestion → Catch marks it FAILED and the others continue, the report says PARTIAL; Bedrock not
available → rule-based explanations; Open Food Facts down → we serve from our cache.

**Why CloudFront?** (and why the demo URL is API Gateway)
PWAs and camera access require HTTPS, and S3 static website hosting is HTTP only. In the Learner Lab
CloudFront creation is denied, so we serve the site over HTTPS through API Gateway + a Lambda that reads
the private bucket. In a real account we switch one variable to deploy CloudFront, which gives HTTPS,
keeps the bucket private (Origin Access Identity), caches at the edge and adds security headers (CSP, HSTS).

**Why Step Functions instead of one Lambda?**
The ingestion takes several minutes, calls rate-limited APIs and has independent parts. Step Functions
gives retries with backoff, per-item error handling, parallelism control, no 15-minute limit and a visual
execution history we can show.

**What do you use to connect Step Functions with spot instances?** (asked to another group)
We do not use instances. Step Functions invokes Lambda directly with the optimized `lambda:invoke` integration.

**How are you running Streamlit in AWS?** (asked to another group)
We are not: a static PWA on S3 + CloudFront has no server to run or pay for. Streamlit would need EC2 or ECS.

**For SageMaker, did you deploy an inference endpoint?**
We do not use SageMaker. We have no model to train; real-time endpoints bill hourly even with no traffic.
Ranking is a transparent formula, language generation is Bedrock. Future work: train a recommender on
ratings and serve it with SageMaker serverless inference.

**Does EventBridge actually work? And CloudWatch?**
Yes: show the rule in the console, the last execution of the state machine (graph view), the SNS email,
and the dashboard with real metrics. Before the presentation, run `scripts/run-ingestion.sh` and do a few searches.

**Why Bedrock in "mock" mode?**
Learner Lab may not allow Bedrock model access. In `auto` mode we try Bedrock and automatically fall
back to rule-based explanations; the response says which engine answered, and a CloudWatch metric
counts fallbacks. The architecture is real; switching to Bedrock is a configuration value.

**How is the ranking calculated?**
`0.45 × nutrition improvement for your goals (first goal counts double) + 0.35 × similarity (category,
ingredients, name) + 0.10 × Nutri-Score change + 0.10 × community rating (Bayesian average)`.
A candidate must improve the main goal by at least 5% and respect diet and allergens. Big regressions
(e.g. 50% more salt) are penalised and mentioned in the explanation.

**Why Terraform?**
The lab can be reset; Terraform rebuilds everything in about 10 minutes. It is reviewable, versioned and
used by the GitHub Actions pipeline (GitOps): CI tests → deploy → smoke test.

**How much does it cost? When are you billed?**
Only per use. About $4/month without AI and about $23/month with Bedrock and Rekognition for 1,000 users and 20,000 searches.
See the cost table in ARCHITECTURE.md.

**How do ratings change the results?**
Two ways. The community average (Bayesian, so a single vote can't dominate) is 15% of the score for
everyone. Your own rating is a personal adjustment only for you: 5 stars moves that swap up, 1 star moves it
down, the next time you search the same product.

**How do you handle allergens when Open Food Facts data is incomplete?**
We combine declared allergens, "may contain" traces and keywords in the ingredient list (Spanish and
English). If we know nothing about a product's composition and you have allergens set, we don't recommend it.

**What are the limitations?**
Shared LabRole (no least-privilege per function), no WAF, recipe nutrition not computed, rule-based
similarity, Cognito default email limit (50/day), Open Food Facts data quality.
