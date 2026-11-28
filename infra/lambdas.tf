# One deployment package (only our code, zero third-party dependencies),
# many functions: each route / task is a separate Lambda so it scales, fails
# and is monitored independently.
data "archive_file" "backend" {
  type        = "zip"
  source_dir  = "${path.module}/../backend/src"
  output_path = "${path.module}/build/backend.zip"
  excludes    = ["**/__pycache__/**"]
}

locals {
  functions = {
    # API (behind API Gateway + Cognito JWT authorizer)
    api-swap    = { handler = "handlers.api_swap.handler", timeout = 29, memory = 512 }
    api-profile = { handler = "handlers.api_profile.handler", timeout = 10, memory = 256 }
    api-upload  = { handler = "handlers.api_upload.handler", timeout = 10, memory = 256 }
    api-ratings = { handler = "handlers.api_ratings.handler", timeout = 10, memory = 256 }
    api-top     = { handler = "handlers.api_top.handler", timeout = 10, memory = 256 }
    api-history = { handler = "handlers.api_history.handler", timeout = 10, memory = 256 }
    api-health  = { handler = "handlers.api_health.handler", timeout = 5, memory = 128 }
    api-recipes = { handler = "handlers.api_recipes.handler", timeout = 10, memory = 256 }
    api-social  = { handler = "handlers.api_social.handler", timeout = 15, memory = 256 }
    api-library = { handler = "handlers.api_library.handler", timeout = 15, memory = 256 }
    # Website over HTTPS through API Gateway (Learner Lab blocks CloudFront)
    web = { handler = "handlers.web_static.handler", timeout = 10, memory = 256 }
    # Async worker (SQS)
    worker-cache-writer = { handler = "handlers.worker_cache_writer.handler", timeout = 30, memory = 256 }
    # Ingestion tasks (Step Functions)
    ingest-fetch       = { handler = "handlers.ingest_fetch.handler", timeout = 600, memory = 512 }
    ingest-process     = { handler = "handlers.ingest_process.handler", timeout = 120, memory = 512 }
    ingest-recipes     = { handler = "handlers.ingest_recipes.handler", timeout = 180, memory = 256 }
    ingest-build-index = { handler = "handlers.ingest_build_index.handler", timeout = 120, memory = 512 }
    ingest-report      = { handler = "handlers.ingest_report.handler", timeout = 30, memory = 128 }
  }

  common_env = {
    PRODUCTS_TABLE   = aws_dynamodb_table.products.name
    RECIPES_TABLE    = aws_dynamodb_table.recipes.name
    USERS_TABLE      = aws_dynamodb_table.users.name
    RATINGS_TABLE    = aws_dynamodb_table.ratings.name
    SEARCHES_TABLE   = aws_dynamodb_table.searches.name
    USERNAMES_TABLE  = aws_dynamodb_table.usernames.name
    FOLLOWS_TABLE    = aws_dynamodb_table.follows.name
    LIBRARY_TABLE    = aws_dynamodb_table.library.name
    DATA_BUCKET      = data.aws_s3_bucket.data.bucket
    WEB_BUCKET       = data.aws_s3_bucket.frontend.bucket
    CACHE_QUEUE_URL  = aws_sqs_queue.cache.url
    REPORT_TOPIC_ARN = aws_sns_topic.ops.arn
    BEDROCK_MODE     = var.bedrock_mode
    BEDROCK_MODEL_ID = var.bedrock_model_id
  }
}

resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.functions
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "fn" {
  for_each = local.functions

  function_name    = "${local.name}-${each.key}"
  role             = local.lab_role_arn
  runtime          = "python3.12"
  architectures    = ["arm64"] # Graviton: ~20% cheaper per GB-second
  handler          = each.value.handler
  filename         = data.archive_file.backend.output_path
  source_code_hash = data.archive_file.backend.output_base64sha256
  timeout          = each.value.timeout
  memory_size      = each.value.memory

  environment {
    # only the search function gets the third-party API key
    variables = each.key == "api-swap" ? merge(local.common_env, { SPOONACULAR_API_KEY = var.spoonacular_api_key }) : local.common_env
  }

  depends_on = [aws_cloudwatch_log_group.fn]
}

resource "aws_lambda_event_source_mapping" "cache_writer" {
  event_source_arn                   = aws_sqs_queue.cache.arn
  function_name                      = aws_lambda_function.fn["worker-cache-writer"].arn
  batch_size                         = 10
  maximum_batching_window_in_seconds = 5
  function_response_types            = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 2 # protects DynamoDB / Learner Lab concurrency limits
  }
}
