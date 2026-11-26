resource "aws_sfn_state_machine" "ingestion" {
  name     = "${local.name}-ingestion"
  role_arn = local.lab_role_arn

  definition = templatefile("${path.module}/templates/ingestion.asl.json", {
    categories  = jsonencode(var.off_categories)
    country     = var.off_country
    pages       = var.off_pages_per_category
    fetch_arn   = aws_lambda_function.fn["ingest-fetch"].arn
    process_arn = aws_lambda_function.fn["ingest-process"].arn
    recipes_arn = aws_lambda_function.fn["ingest-recipes"].arn
    index_arn   = aws_lambda_function.fn["ingest-build-index"].arn
    report_arn  = aws_lambda_function.fn["ingest-report"].arn
  })
}

# EventBridge rule: start the ingestion every week so the catalogue stays fresh
resource "aws_cloudwatch_event_rule" "weekly_ingestion" {
  name                = "${local.name}-weekly-ingestion"
  description         = "Weekly Open Food Facts + recipes refresh"
  schedule_expression = var.ingestion_schedule
}

resource "aws_cloudwatch_event_target" "weekly_ingestion" {
  rule     = aws_cloudwatch_event_rule.weekly_ingestion.name
  arn      = aws_sfn_state_machine.ingestion.arn
  role_arn = local.lab_role_arn
  input    = jsonencode({ trigger = "schedule" })
}
