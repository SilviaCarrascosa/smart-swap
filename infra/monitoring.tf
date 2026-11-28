# ---------------------------------------------------------------------------
# Alarms -> SNS (email to the team)
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  for_each            = local.functions
  alarm_name          = "${local.name}-${each.key}-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.fn[each.key].function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "${local.name}-cache-dlq-not-empty"
  alarm_description   = "Products failed to be cached 3 times - inspect the DLQ"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.cache_dlq.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

resource "aws_cloudwatch_metric_alarm" "ingestion_failed" {
  alarm_name          = "${local.name}-ingestion-failed"
  namespace           = "AWS/States"
  metric_name         = "ExecutionsFailed"
  dimensions          = { StateMachineArn = aws_sfn_state_machine.ingestion.arn }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

resource "aws_cloudwatch_metric_alarm" "api_5xx" {
  alarm_name          = "${local.name}-api-5xx"
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  dimensions          = { ApiId = aws_apigatewayv2_api.http.id, Stage = "$default" }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 5
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

resource "aws_cloudwatch_metric_alarm" "swap_latency" {
  alarm_name          = "${local.name}-swap-p90-latency"
  alarm_description   = "Search is getting slow for users"
  namespace           = "AWS/Lambda"
  metric_name         = "Duration"
  dimensions          = { FunctionName = aws_lambda_function.fn["api-swap"].function_name }
  extended_statistic  = "p90"
  period              = 300
  evaluation_periods  = 2
  threshold           = 5000
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

# ---------------------------------------------------------------------------
# Dashboard: the "big picture" of the system in one screen
# ---------------------------------------------------------------------------
locals {
  api_fn_names = [for k in ["api-swap", "api-profile", "api-ratings", "api-upload", "api-top", "api-history", "api-recipes", "api-social", "api-library"] : aws_lambda_function.fn[k].function_name]
  all_fn_names = [for k, f in aws_lambda_function.fn : f.function_name]
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = "${local.name}-overview"
  dashboard_body = jsonencode({
    widgets = [
      {
        type = "metric", x = 0, y = 0, width = 8, height = 6
        properties = {
          title = "API requests & errors", region = var.region, view = "timeSeries", stat = "Sum", period = 300
          metrics = [
            ["AWS/ApiGateway", "Count", "ApiId", aws_apigatewayv2_api.http.id],
            [".", "4xx", ".", "."],
            [".", "5xx", ".", "."],
          ]
        }
      },
      {
        type = "metric", x = 8, y = 0, width = 8, height = 6
        properties = {
          title = "Search latency (ms)", region = var.region, view = "timeSeries", period = 300
          metrics = [
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.fn["api-swap"].function_name, { stat = "p50" }],
            ["...", { stat = "p90" }],
            ["AWS/ApiGateway", "Latency", "ApiId", aws_apigatewayv2_api.http.id, { stat = "p90" }],
          ]
        }
      },
      {
        type = "metric", x = 16, y = 0, width = 8, height = 6
        properties = {
          title = "Business metrics", region = var.region, view = "timeSeries", stat = "Sum", period = 3600
          metrics = [
            ["SmartSwap", "Searches", "origin", "index"],
            ["...", "cache"],
            ["...", "openfoodfacts"],
            ["SmartSwap", "SearchNotFound"],
            ["SmartSwap", "Ratings", "stars", "5"],
            ["SmartSwap", "BedrockFallback"],
          ]
        }
      },
      {
        type = "metric", x = 0, y = 6, width = 12, height = 6
        properties = {
          title   = "Lambda errors (all functions)", region = var.region, view = "timeSeries", stat = "Sum", period = 300
          metrics = [for n in local.all_fn_names : ["AWS/Lambda", "Errors", "FunctionName", n]]
        }
      },
      {
        type = "metric", x = 12, y = 6, width = 6, height = 6
        properties = {
          title = "Cache queue", region = var.region, view = "timeSeries", stat = "Maximum", period = 300
          metrics = [
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.cache.name],
            ["...", aws_sqs_queue.cache_dlq.name],
          ]
        }
      },
      {
        type = "metric", x = 18, y = 6, width = 6, height = 6
        properties = {
          title = "Weekly ingestion", region = var.region, view = "singleValue", stat = "Sum", period = 604800
          metrics = [
            ["AWS/States", "ExecutionsSucceeded", "StateMachineArn", aws_sfn_state_machine.ingestion.arn],
            [".", "ExecutionsFailed", ".", "."],
            ["SmartSwap", "IndexEntries"],
          ]
        }
      },
      {
        type = "metric", x = 0, y = 12, width = 12, height = 6
        properties = {
          title = "DynamoDB consumed capacity", region = var.region, view = "timeSeries", stat = "Sum", period = 300
          metrics = [
            ["AWS/DynamoDB", "ConsumedReadCapacityUnits", "TableName", aws_dynamodb_table.products.name],
            [".", "ConsumedWriteCapacityUnits", ".", "."],
            [".", "ConsumedReadCapacityUnits", ".", aws_dynamodb_table.ratings.name],
          ]
        }
      },
      {
        type = "log", x = 12, y = 12, width = 12, height = 6
        properties = {
          title = "Recent errors", region = var.region, view = "table"
          query = "SOURCE '/aws/lambda/${local.name}-api-swap' | SOURCE '/aws/lambda/${local.name}-worker-cache-writer' | fields @timestamp, @message | filter @message like /error/ | sort @timestamp desc | limit 20"
        }
      },
    ]
  })
}
