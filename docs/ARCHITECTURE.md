# Smart Swap: architecture

## Big picture

Smart Swap has three independent flows that share the same data:

1. **Use the app**: a user searches for a product and gets ranked healthier alternatives (synchronous, < 2 s).
2. **Keep the catalogue fresh**: every week a pipeline downloads products and recipes (asynchronous, scheduled).
3. **Watch it**: CloudWatch measures everything and emails the team when something breaks.

```mermaid
flowchart LR
  subgraph Client
    U[User - PWA in browser / phone]
  end

  subgraph Edge
    CF[CloudFront<br/>HTTPS + security headers]
    S3W[(S3 website bucket<br/>private, OAI)]
  end

  subgraph Auth
    COG[Cognito User Pool<br/>email code, JWT]
  end

  subgraph API
    APIGW[API Gateway HTTP API<br/>JWT authorizer, CORS, throttling]
    LSWAP[λ api-swap]
    LOTHER[λ profile / ratings / top / history / upload]
  end

  subgraph Data
    DDB[(DynamoDB<br/>products, recipes, users, ratings, searches)]
    S3D[(S3 data lake<br/>raw/ uploads/ index/)]
  end

  subgraph AI
    REK[Rekognition<br/>text + labels]
    BR[Bedrock<br/>explanations, auto-fallback]
  end

  subgraph Async
    SQS[[SQS cache-writes]] --> LCW[λ cache-writer]
    SQS -. 3 failures .-> DLQ[[DLQ]]
  end

  subgraph Ingestion [Weekly ingestion]
    EB[EventBridge<br/>Mon 03:00] --> SFN[Step Functions]
    SFN --> LF[λ fetch category x12] --> LP[λ process]
    SFN --> LR[λ recipes] --> LI[λ build index] --> LREP[λ report]
  end

  OFF[(Open Food Facts API)]
  MDB[(TheMealDB API)]
  SNS[SNS ops topic → team email]
  CW[CloudWatch<br/>dashboard, alarms, logs, EMF metrics]

  U --> CF --> S3W
  U <--> COG
  U -- Bearer ID token --> APIGW
  U -- presigned PUT photo --> S3D
  APIGW --> LSWAP & LOTHER
  LSWAP --> DDB & S3D & REK & BR & OFF
  LSWAP --> SQS
  LCW --> DDB
  LOTHER --> DDB & S3D
  LF --> OFF
  LF --> S3D
  LP --> DDB
  LR --> MDB
  LR --> DDB
  LI --> S3D
  LREP --> SNS
  CW --> SNS
```

## Flow 1: a search, step by step

1. The user opens `https://<id>.cloudfront.net`. CloudFront serves the PWA from a **private** S3 bucket.
2. Sign-up: Cognito emails a 6-digit code. Sign-in returns ID/access/refresh **JWTs**.
3. The user types "strawberry yogurt", scans a barcode or takes a photo, and picks goals (e.g. less sugar, more protein).
   - Photo: the browser tries to read the barcode itself (`BarcodeDetector`). If it cannot, it asks
     `POST /uploads` for a 5-minute presigned URL and uploads a resized JPEG **directly to S3**.
4. `POST /swap` with `Authorization: Bearer <ID token>`. API Gateway validates the JWT; invalid → 401, Lambda never runs.
5. `api-swap` Lambda:
   1. **Identify the product**: barcode → DynamoDB → else Open Food Facts; text → in-memory index (from S3) → else Open Food Facts search; photo → Rekognition (text + labels) → barcode/text path.
   2. **Preferences**: saved profile from DynamoDB + temporary overrides from this search (not saved).
   3. **Candidates**: DynamoDB GSI `category-index` (same Open Food Facts comparison category, most popular first). If fewer than 8, fetch more from Open Food Facts.
   4. **Rank** (pure Python, explainable):
      `score = 0.45·nutrition + 0.35·similarity + 0.10·Nutri-Score change + 0.10·community rating`.
      Filters: must improve the main goal ≥ 5%, diet (vegan/vegetarian), allergens. Regressions (e.g. +50% salt) are penalised and disclosed.
   5. **Explain**: Bedrock (Converse API) writes the text; if unavailable → rule-based explanation with the exact numbers.
   6. **Recipes**: matching TheMealDB recipes + ingredient swaps for the user's goals.
   7. New products found on Open Food Facts → **SQS** → `cache-writer` saves them (next search is a cache hit).
   8. Save the search in history (TTL 30 days). Emit metrics (EMF).
6. The user rates a swap (`POST /ratings`), which updates the community score used in step 5.4 and the "Top swaps" page.

## Flow 2: weekly ingestion

EventBridge rule (Monday 03:00 UTC) → Step Functions:

| State | What it does | Failure handling |
|---|---|---|
| Config | 12 categories, country = Spain, 2 pages each | – |
| Map (max 2 parallel) → FetchCategory | Open Food Facts search → raw JSON to `s3://…/raw/openfoodfacts/<date>/` | Retry ×3 with backoff + jitter on rate limit / 5xx; Catch → category marked FAILED, others continue |
| → ProcessCategory | Normalize, drop products without enough nutrition data, batch write to DynamoDB | Retry on throttling; Catch → FAILED |
| → Wait 12 s | Respect the ~10 req/min limit of the API | – |
| IngestRecipes | TheMealDB a–z → S3 raw + DynamoDB | Retry ×2; Catch → continue without recipes |
| BuildSearchIndex | Scan products → `index/products.json` | Retry ×2 |
| Report | Summary (OK / PARTIAL / FAILED) → SNS email | – |
| Choice | If every category failed → Fail (→ alarm) | – |

## Flow 3: monitoring

- **Dashboard** `smartswap-dev-overview`: API requests/4xx/5xx, search latency p50/p90, business metrics
  (searches by origin, not found, ratings, Bedrock fallbacks), Lambda errors, queue depth + DLQ,
  ingestion results, DynamoDB capacity, recent error logs.
- **Alarms → SNS email**: any Lambda error, DLQ not empty, ingestion failed, API 5xx > 5 in 5 min, search p90 > 5 s.
- **Logs**: structured JSON, 14-day retention (default is "never expire", which keeps costing money).
- **API access logs** with request id, route, status, latency and user id.

## Data model (DynamoDB)

| Table | Key | Indexes / features | Content |
|---|---|---|---|
| products | `barcode` | GSI `category-index` (main_category, popularity) | name, brand, nutriments per 100 g, Nutri-Score, NOVA, ingredients, allergens, vegan flags |
| recipes | `recipe_id` | – | name, ingredients, instructions, keywords |
| users | `user_id` (Cognito sub) | PITR | goals, diet, allergens |
| ratings | `pair` + `sk` (user id or `#AGG`) | sparse GSI `top-index` (agg_type, bayes), PITR | one rating per user per swap + aggregate |
| searches | `user_id` + `created_at` | TTL `expires_at` (30 days) | search history |

## Cost estimate (us-east-1, on-demand prices)

Assumption for an MVP: 1,000 users, 20,000 searches/month.

| Service | Usage | ≈ $/month |
|---|---|---|
| Lambda (arm64) | 20k searches × ~800 ms × 512 MB + other calls | < 0.50 (mostly free tier) |
| API Gateway HTTP | ~60k requests | 0.06 |
| DynamoDB on-demand | ~1M reads, ~50k writes, < 1 GB | 0.40 |
| S3 | < 1 GB + requests | 0.05 |
| CloudFront | ~5 GB out | 0.45 (free tier: 1 TB) |
| Step Functions | 4 runs × ~80 transitions | ~0.01 |
| SQS / SNS | < 100k messages | 0 (free tier) |
| Cognito | 1,000 MAU | 0 (free up to 10k MAU) |
| Rekognition | ~2k photos × 2 calls | 4.00 |
| Bedrock (Claude 3 Haiku) | 20k × (~1.2k input + ~400 output tokens) | ~15 |
| CloudWatch | 17 alarms (10 free), logs, 1 dashboard (3 free) | ~2 |
| **Total** | | **≈ $23/month; ≈ $4 without AI** |

What we deliberately avoided: NAT Gateway (~$32), an EC2 t3.small for Streamlit (~$15), SageMaker
real-time endpoint (~$40+), OpenSearch (~$170+), all of which would cost money even with zero users.

## Scalability

- Every component scales automatically and independently (Lambda concurrency, DynamoDB on-demand, CloudFront).
- Hot path is cache-first: most searches hit DynamoDB + the in-memory index, not Open Food Facts.
- Writes are async (SQS) and idempotent.
- Bottlenecks we know: Open Food Facts rate limits (mitigated by the weekly ingestion and the cache), the
  in-memory index (move to OpenSearch beyond ~100k products), Learner Lab's Lambda concurrency cap.

## Resilience: "what happens if one part fails?"

| Failure | Effect | Mitigation |
|---|---|---|
| Open Food Facts down / rate-limited | Searches for products we have still work | Cache + weekly ingestion; retries with backoff in Step Functions |
| One category fails during ingestion | Others are still ingested | Catch per Map item; PARTIAL report by email |
| Bedrock unavailable | Explanations still shown | Automatic fallback to rules |
| Rekognition can't read the photo | 404 with a clear message | User can type the name or barcode |
| DynamoDB throttles cache writes | User not affected | SQS retries, DLQ + alarm |
| Recipes table empty | Search still works | Recipes are optional in the response |
| Lambda bug | 500 for that route only | One function per route; error alarm by email |

## Learner Lab constraints and how we handled them

| Constraint | Our solution |
|---|---|
| Cannot create IAM roles | Every resource uses `LabRole` (no least-privilege per function, noted as a limitation) |
| Credentials expire every 4 h | Terraform state in S3; GitHub secrets updated before deploying |
| Bedrock may be unavailable | `BEDROCK_MODE=auto` fallback |
| Only us-east-1 / us-west-2 | `region` variable, default us-east-1 |
| Limited budget | Pay-per-request only, log retention, lifecycle rules, no idle resources |
| Lab may be reset | Everything is Terraform: rebuild in ~10 minutes + one ingestion run |

## Limitations and future work

- Shared `LabRole` instead of one least-privilege role per Lambda; no AWS WAF.
- Recipe nutrition is not calculated (TheMealDB has none); we suggest evidence-based ingredient swaps instead.
- Similarity is rule-based; with enough ratings we could learn it (SageMaker serverless inference or a Bedrock embeddings + vector search).
- Cognito's default email sender is limited to 50 emails/day; production would use SES.
- Product data quality depends on Open Food Facts (crowdsourced).
