output "website_url" {
  description = "HTTPS website served through API Gateway (camera, PWA install and offline work here)"
  value       = "${aws_apigatewayv2_api.http.api_endpoint}/"
}

output "website_url_static" {
  description = "Same site served by CloudFront or by the S3 static website (HTTP), depending on frontend_mode"
  value       = local.site_url
}

output "api_url" {
  value = aws_apigatewayv2_api.http.api_endpoint
}

output "user_pool_id" {
  value = aws_cognito_user_pool.users.id
}

output "user_pool_client_id" {
  value = aws_cognito_user_pool_client.web.id
}

output "data_bucket" {
  value = data.aws_s3_bucket.data.bucket
}

output "ingestion_state_machine_arn" {
  value = aws_sfn_state_machine.ingestion.arn
}

output "dashboard_url" {
  value = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards:name=${aws_cloudwatch_dashboard.main.dashboard_name}"
}

output "local_frontend_config" {
  description = "Paste into frontend/config.js to run the site locally against the real backend"
  value = "window.SMART_SWAP_CONFIG = ${jsonencode({
    apiUrl     = aws_apigatewayv2_api.http.api_endpoint
    region     = var.region
    userPoolId = aws_cognito_user_pool.users.id
    clientId   = aws_cognito_user_pool_client.web.id
    demo       = false
  })};"
}

output "off_categories" {
  value = var.off_categories
}
