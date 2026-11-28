# Architecture decisions: what we used, what we did not, and why

These are the services and ideas we noted while watching the other groups present.
For each one: did we use it, why, and how to defend the choice if the professor asks.

| Idea / service | Decision | One-line reason |
|---|---|---|
| Step Functions | **Use** | Orchestrates the multi-step weekly ingestion with retries, per-category error isolation and a final report |
| EventBridge | **Use** | Weekly schedule that starts the ingestion (Open Food Facts + recipes) |
| Storage beyond DynamoDB | **Use S3** as data lake | Raw API dumps, user photos (auto-deleted after 1 day), search index, website |
| VPC / NAT Gateway / Internet Gateway | **Do not use** | Fully serverless; Lambdas need outbound internet, which they have outside a VPC. A NAT Gateway would cost ~$32/month idle for nothing |
| EC2 instances | **Do not use** | Nothing runs 24/7; Lambda scales to zero and we pay per request |
| Tests / security scans | **Use** | 72 unit tests, ruff, Bandit, pip-audit, Checkov, gitleaks in GitHub Actions, plus an API smoke test after deploy |
| Protecting the API | **Use Cognito JWT authorizer + CORS + throttling** | Every route except /health requires a valid token |
| Billing | **Explained** (see ARCHITECTURE.md costs) | Pay-per-request everywhere; ~$0 idle, a few dollars/month at MVP scale |
| ECR | **Do not use** | Our Lambdas are plain zip packages with zero dependencies (14 KB). Containers are for >250 MB packages or custom runtimes |
| CloudWatch | **Use** | Dashboard, 17 alarms, custom business metrics (EMF), log retention |
| SQS | **Use, for one clear reason** | Write-behind cache: products discovered during a search are saved asynchronously, with retries and a dead-letter queue |
| SageMaker | **Do not use** | No model to train; an inference endpoint bills 24/7 (~$40+/month) and would drain the Learner Lab budget. Ranking is transparent rules; language is Bedrock |
| SNS | **Use, only for the team** | Ingestion report + alarms by email. Not to email end users (see scalability question) |
| How we use S3 | **Use** | 3 roles: website origin (private, via CloudFront), data lake (`raw/`), uploads (`uploads/`, presigned PUT, 1-day lifecycle) and `index/` |
| Terraform | **Use** | Whole stack is code: one `terraform apply` creates over 100 resources; same code runs locally and in CI |
| Serverless? | **Yes, 100%** | Lambda, API Gateway, DynamoDB on-demand, S3, CloudFront, Step Functions, SQS, SNS, Cognito |
| Cognito gives the user a token? | **Yes** | ID, access and refresh JWTs; the browser sends the ID token; API Gateway validates it before Lambda runs |
| EventBridge + CloudWatch must actually work | **Yes, and demoable** | Show the Step Functions execution graph + the SNS email + the dashboard during the demo |
| Bedrock in mock mode | **Use (`auto` mode)** | Try Bedrock; if Learner Lab denies it, fall back to rule-based explanations. The UI says which engine answered |
| GitHub / GitOps | **Use** | CI on every push; merge to main triggers Terraform deploy + smoke test |
| Sign-in verification code email | **Use** | Cognito sends a 6-digit code on sign-up |
| Streamlit | **Do not use** | A static PWA on S3 + CloudFront costs nothing idle; Streamlit would need a server (EC2/ECS) running all the time |
| CloudFront | **Designed, blocked by Learner Lab** | Target design (HTTPS, private bucket, edge cache). The lab denies every CloudFront create call, so the site is served over HTTPS by API Gateway + a small Lambda (see below) |
| Spot instances | **Do not use** | No long batch compute; our heaviest job is a few minutes of HTTP calls |
| Prettier, more visual HTML | **Done** | Nutrient comparison bars, Nutri-Score badges, photo search, recipes with swaps |
| User ratings + ranking | **Done** | 1–5 stars per swap; Bayesian average feeds the ranking and a "Top swaps" page |

---

## Details

### Step Functions (used)
The weekly ingestion has 5 steps and calls two external APIs that can fail or rate-limit us
(Open Food Facts allows ~10 searches/minute). Doing that in one Lambda would hit the 15-minute
limit and one failure would lose everything. The state machine gives us:
- a **Map** state over 12 categories (max 2 in parallel + a 12 s wait to respect the rate limit),
- **Retry** with exponential backoff and jitter on `RateLimited` / `UpstreamError`,
- **Catch** per category: one broken category is marked `FAILED`, the rest continue,
- a **Choice** at the end: if *all* categories failed, the execution fails (and the CloudWatch alarm emails us); if some failed, it is `PARTIAL` and the SNS report says which.
- a visual execution graph that we can show live in the demo.

### EventBridge (used)
Rule `cron(0 3 ? * MON *)` starts the state machine every Monday at 03:00 UTC.
Yes, it downloads Open Food Facts **and** recipes every week. We use a classic EventBridge rule
rather than EventBridge Scheduler because both work in Learner Lab and the rule needs one less
resource; Scheduler would add time zones and one-off schedules we do not need.

### Storage (DynamoDB + S3)
DynamoDB (5 tables, on-demand) for everything the app reads with a key: products (with a GSI by
category, sorted by popularity, to fetch candidates), recipes, user profiles, ratings (with a sparse
GSI for the leaderboard), search history (TTL 30 days). S3 for files: raw JSON from the APIs (data
lake: we can re-process without calling the API again), user photos, the text-search index and the
website. **Why not RDS?** No joins needed, no server to keep running, and DynamoDB scales to zero cost.
**Why not OpenSearch for text search?** OpenSearch Serverless has a minimum capacity that costs roughly $170+/month even when idle. A
200 KB JSON index loaded into Lambda memory is enough for a few thousand products; we name
OpenSearch as the next step if the catalogue grows to millions.

### Network (no VPC, no NAT)
Lambda functions that are *not* attached to a VPC already have internet access, which is all we
need (Open Food Facts, TheMealDB). All other services (DynamoDB, S3, SQS…) are reached through
public AWS endpoints over HTTPS with IAM authentication. Putting Lambdas into a VPC would force us
to add a NAT Gateway (~$0.045/h ≈ $32/month + data) only to get back the internet access we had
for free. We would use a VPC if we had RDS or ElastiCache, which we do not.

### EC2 (not used)
Nothing in Smart Swap needs a server running all the time. EC2 would cost money while idle, need
patching and need an Auto Scaling group to handle peaks. Lambda handles peaks automatically.

### Tests and security
- **Unit tests** (pytest, 72 tests): normalization, ranking, filters (vegan, allergens), Bedrock
  fallback, recipes, search index, the whole search flow with fake AWS dependencies, input validation,
  SQS partial failures.
- **Static analysis**: ruff (lint), **Bandit** (Python security), **pip-audit** (CVEs),
  **Checkov** (Terraform misconfigurations), **gitleaks** (secrets committed by mistake).
- **Smoke test after deploy**: calls the real API with no token and with a forged token and expects 401.
- Lambda packages have **zero third-party dependencies** (only the standard library + boto3 from
  the runtime) → smaller attack surface, nothing to patch.

### How we make sure nobody else can use the API
1. **Cognito JWT authorizer** on API Gateway: no valid token → 401 before any Lambda runs (we do not pay for it either).
2. Token is checked for signature (Cognito's public keys), issuer (our user pool), audience (our app client) and expiry (60 min; refresh token 7 days, revocable on sign-out).
3. Lambdas use the `sub` claim as the user id, so users can only read/write their own profile, history and photos (`imageKey` must start with `uploads/<sub>/`).
4. **CORS** only allows our CloudFront domain (and localhost for development).
5. **Throttling**: 20 req/s steady, burst 40 for the whole API.
6. **Input validation** in every handler (goals whitelist, barcode regex, body size limit, stars 1–5).
7. **CloudFront security headers**: CSP, HSTS, X-Frame-Options DENY, nosniff.
8. S3 buckets are **private** (Block Public Access); website only through CloudFront OAI; photos only by 5-minute presigned PUT URLs.
Honest limitation: Learner Lab forces all functions to share `LabRole`. In production each Lambda would have its own least-privilege role, and we would add AWS WAF.

### Billing — when do we pay?
Only when something happens: Lambda per request and per ms, API Gateway per million requests,
DynamoDB per read/write, S3 per GB stored, CloudFront per GB out, Step Functions per state
transition, Cognito free up to 10,000 monthly active users. Idle cost ≈ $0 (CloudWatch alarms, under $2/month, and
the S3 data are the only fixed costs). See the cost table in ARCHITECTURE.md.

### ECR (not used)
ECR stores Docker images. We would need it if we deployed Lambdas as container images (packages over
250 MB, e.g. ML libraries) or ran ECS/Fargate. Our code is a zip of a few dozen KB, so ECR adds build time,
storage cost and image scanning with no benefit.

### SQS (used, and why it sits in front of a Lambda)
When a user searches for a product we do not have, we fetch it from Open Food Facts and must store
it. Writing it during the request would add latency and, if DynamoDB throttles, fail the user's
search. Instead the search Lambda sends the product to SQS and answers immediately; the
`worker-cache-writer` Lambda saves it in batches of 10. Failures are retried 3 times per message
(`ReportBatchItemFailures`), then go to a **dead-letter queue** that has an alarm.

**When can there be duplicate messages?** SQS standard queues deliver *at least once*: a message can
be delivered twice if the consumer times out after writing but before deleting it, or two users can
search the same new product at the same time. Our write is **idempotent**: a conditional `PutItem`
keyed by barcode that only overwrites if `updated_at` is newer, so a duplicate does nothing.
(We chose standard over FIFO because ordering does not matter and FIFO has lower throughput.)

### SageMaker (not used)
We do not train a model. Similarity and ranking are transparent formulas that we can explain to the
user ("62% less sugar, same category"). A SageMaker real-time inference endpoint is an instance that
bills every hour even with no traffic. If we had more data (ratings), a future version could train a
recommendation model with SageMaker and use a **serverless** inference endpoint.

### SNS (used, only for operations)
One topic, `ops`, that the team subscribes to by email: weekly ingestion report and CloudWatch alarms.
**"If you sent an email to every client, would it scale?"** Not with SNS email subscriptions: each
needs manual confirmation, there is no templating and no per-user content. To notify users we would
use **Amazon SES** (or Pinpoint) fed by an SQS queue to respect sending limits, with an unsubscribe
preference stored in the users table. That is why we keep SNS for the team only.

### Terraform (used)
Reproducible: the Learner Lab can reset, and we rebuild everything in ~10 minutes. Reviewable in
pull requests. Works with Learner Lab because we never create IAM roles: everything references
`LabRole`. State is in S3 (shared between teammates and CI) with native S3 locking.

### Bedrock in mock mode (used as `auto`)
`BEDROCK_MODE=auto` tries the Bedrock Converse API once per Lambda container. If it is denied
(common in Learner Lab) the container switches to deterministic rule-based explanations, logs it and
publishes a `BedrockFallback` metric. The response tells the frontend which engine answered, so in
the demo we can be honest about it. `mock` and `live` modes exist too.

### Website hosting in the Learner Lab (CloudFront blocked)
Our `scripts/check-permissions.sh` showed that this lab denies `cloudfront:CreateDistribution`,
`CreateOriginAccessIdentity`, `CreateOriginAccessControl` and `CreateResponseHeadersPolicy`. An S3
static website works, but only over **HTTP**, and browsers only allow the camera, service workers
(offline / install as an app) on **HTTPS** pages. Solution: API Gateway already has an HTTPS endpoint,
so the routes `GET /` and `GET /{proxy+}` call a small `web` Lambda that streams the files from the
private S3 bucket (cached 30 s in memory) and adds security headers (HSTS, nosniff, frame DENY,
Permissions-Policy). Side benefit: the site and the API share one origin, so no CORS preflight.
Trade-off: no edge caching (fine for a few users). In a normal account `frontend_mode = "cloudfront"`
deploys the CloudFront version from the same Terraform code. The S3 website is still deployed as a
second (HTTP) URL.

Also blocked in the lab: `s3:GetBucketObjectLockConfiguration`, which Terraform's `aws_s3_bucket`
resource always reads. The two buckets are created by the bootstrap script with the AWS CLI and
Terraform manages all their settings.

### Image recognition
1. In the browser: Chrome's `BarcodeDetector` reads the barcode, so most photos are never uploaded.
2. Otherwise the browser uploads a resized photo directly to S3 (presigned URL) and **Amazon
   Rekognition** reads the text on the package (barcode digits, product name) and labels ("Yogurt").
3. Bedrock vision only in `live` mode. Rekognition is available in Learner Lab, Bedrock may not be.

### Recipes: Spoonacular + TheMealDB + community
- **Spoonacular Food API** is the main recipe source because it returns **nutrition per serving** and can sort
  by sugar, calories, protein… and filter by diet and intolerances (gluten, dairy…). We search for the
  *type* of product (e.g. "chocolate hazelnut spread") with the type word required in the title, sorted by
  the user's main goal. Results are cached in S3 for 7 days per (query, goal, diet, allergens) to stay in
  the free quota (150 points/day) and keep searches fast. The API key is a Terraform variable from the
  git-ignored `terraform.tfvars` (or a GitHub secret), injected only into the search Lambda.
- **TheMealDB** (free, ingested weekly) and **user-shared recipes** are the fallback when there is no key
  or the quota is used up.
- **Relevance rule:** a recipe is only suggested if its *title* says it is that kind of product
  ("Homemade hazelnut spread" for Nutella), not just because it uses it ("Nutella pancakes").
  Better no recipe than an irrelevant one.
- Users can turn recipes off (per search or as a default in My goals). Recipes with the user's allergens
  are filtered out.

### Ingestion: backfill once, then incremental
Each category is downloaded in full once (backfill, up to 300 products by popularity; `scripts/backfill.sh`
does it one category at a time). Afterwards the weekly run asks Open Food Facts for products sorted by
last modification and stops when it reaches products older than the last successful run (minus one day of
overlap), so unchanged products are never downloaded again. The run date is stored per category in S3
(`state/`) by the process step, only after the products are in DynamoDB; an incremental run that missed
pages does not move the date, so the next run re-checks the same period.

Open Food Facts is a free service that is often slow for requests from cloud IPs. The fetch step asks for
pages of 50, retries each page up to 3 times (the third time on OFF's newer Elasticsearch search service),
keeps the pages it got, and only fails a category when it got nothing. Categories run one at a time with a
pause between them. Failed categories keep last week's data in DynamoDB, so users are never affected.

### Goals: warn instead of hiding
An alternative must improve the user's first goal by at least 5%. If it makes another selected goal more
than 5% worse, it is still shown, after the ones that meet every goal, with a warning. Diet and allergens
stay strict filters because they are about safety.

### AI recipes with Bedrock
When no real recipe matches, the search Lambda asks Claude on Amazon Bedrock for one homemade version of
the product, written for the user's goals, diet and allergens, with estimated nutrition per 100 g. It is
labelled "Created by AI" and cached 30 days in S3. If the lab does not allow Bedrock, nothing is shown.

**Status in our Learner Lab (tested 26 November 2026):** the default model (Claude 3 Haiku) has been retired
by AWS, and every current model we tried (Claude Haiku 4.5, Claude 3.5 Haiku, Amazon Nova) was refused. So
in the demo the explanations come from the rule engine and no AI recipe appears. The integration is
complete and tested with a mocked Bedrock; in an account with model access it only needs
`bedrock_model_id` in `terraform.tfvars`.

### Ratings and ranking (new idea, implemented)
Users rate each suggested swap 1–5. One rating per user per pair (re-rating overwrites). An aggregate
item per pair stores sum and count; we compute a **Bayesian average** (prior of 3 stars weighted like 3
votes) so a swap with one 5-star vote does not beat one with fifty 4.5-star votes. It counts for 10%
of the ranking score and powers the "Top swaps" page.

### Social features: usernames, followers, saved folders (added 27 November)
- **Unique usernames.** Cognito's username is the email, so it cannot enforce a unique public name.
  The sign-up form sends the chosen name as Cognito's `preferred_username`; on first sign-in the
  backend claims it in a `usernames` table with a **conditional write** (`attribute_not_exists`),
  inside a DynamoDB **transaction** that also updates the user's profile. Two people asking for the
  same name at the same moment: one wins, the other gets a 409 and picks another. A public
  `GET /usernames/{name}` endpoint powers the live "available / taken" check. Existing accounts are
  asked to choose one at their next sign-in. Shared recipes now show `@username` instead of part of
  the email (privacy).
- **Followers.** `follows` table (follower, followee) + a GSI to list followers. Follow/unfollow and
  the follower counters change in one transaction, so counts never drift; repeating a follow is
  harmless (idempotent).
- **Feed = fan-out on read.** "Following" queries the latest recipes of each person you follow (GSI
  `author-index` on recipes) and merges them. Cheap writes, fine for up to ~100 follows per user.
  For audiences of thousands we would switch to **fan-out on write**: when someone posts, an SQS
  worker copies the recipe into every follower's feed item, which makes reads one query. This is
  the same scalability trade-off as "would emailing every client scale?".
- **Saved folders.** One `library` table, single-table design: `F#<folder>` items for folders and
  `R#<folder>#<recipe>` items for saved recipes (a validated snapshot, because Spoonacular and AI
  recipes are not in our database). Limits: 50 folders, 200 recipes per folder.
- **Two new Lambdas** (`api-social`, `api-library`) and 13 routes, all behind the Cognito
  authorizer except the username availability check.
