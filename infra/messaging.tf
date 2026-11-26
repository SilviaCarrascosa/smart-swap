# ---------------------------------------------------------------------------
# SQS: write-behind cache for products discovered during user searches
# ---------------------------------------------------------------------------
resource "aws_sqs_queue" "cache_dlq" {
  name                      = "${local.name}-cache-writes-dlq"
  message_retention_seconds = 1209600 # 14 days to inspect failures
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "cache" {
  name                       = "${local.name}-cache-writes"
  visibility_timeout_seconds = 180 # >= 6x the consumer timeout (30 s)
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.cache_dlq.arn
    maxReceiveCount     = 3
  })
}

# ---------------------------------------------------------------------------
# SNS: operational notifications for the team (ingestion reports + alarms)
# ---------------------------------------------------------------------------
resource "aws_sns_topic" "ops" {
  name = "${local.name}-ops"
}

resource "aws_sns_topic_subscription" "ops_email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.ops.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
