resource "aws_apigatewayv2_api" "http" {
  name          = "${local.name}-api"
  protocol_type = "HTTP"

  # Only our website (and localhost during development) may call the API from a browser
  cors_configuration {
    allow_origins = concat([local.site_origin], var.dev_origins)
    allow_methods = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 3600
  }
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.http.id
  name             = "cognito-jwt"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.users.id}"
    audience = [aws_cognito_user_pool_client.web.id]
  }
}

locals {
  routes = {
    "POST /swap"    = { fn = "api-swap", auth = true }
    "GET /profile"  = { fn = "api-profile", auth = true }
    "PUT /profile"  = { fn = "api-profile", auth = true }
    "POST /uploads" = { fn = "api-upload", auth = true }
    "POST /ratings" = { fn = "api-ratings", auth = true }
    "GET /history"  = { fn = "api-history", auth = true }
    "GET /top"      = { fn = "api-top", auth = true }
    "GET /health"   = { fn = "api-health", auth = false }
    "POST /recipes" = { fn = "api-recipes", auth = true }
    "GET /recipes"  = { fn = "api-recipes", auth = true }
    # Social: usernames, profiles, follows, feed
    "GET /usernames/{username}"       = { fn = "api-social", auth = false }
    "PUT /profile/username"           = { fn = "api-social", auth = true }
    "GET /users/{username}"           = { fn = "api-social", auth = true }
    "POST /users/{username}/follow"   = { fn = "api-social", auth = true }
    "DELETE /users/{username}/follow" = { fn = "api-social", auth = true }
    "GET /feed"                       = { fn = "api-social", auth = true }
    # Saved recipes in folders
    "GET /folders"                                  = { fn = "api-library", auth = true }
    "POST /folders"                                 = { fn = "api-library", auth = true }
    "GET /folders/{folderId}"                       = { fn = "api-library", auth = true }
    "PUT /folders/{folderId}"                       = { fn = "api-library", auth = true }
    "DELETE /folders/{folderId}"                    = { fn = "api-library", auth = true }
    "POST /folders/{folderId}/recipes"              = { fn = "api-library", auth = true }
    "DELETE /folders/{folderId}/recipes/{recipeId}" = { fn = "api-library", auth = true }
    # Website (public): https://<api-id>.execute-api.<region>.amazonaws.com/
    "GET /"         = { fn = "web", auth = false }
    "GET /{proxy+}" = { fn = "web", auth = false }
  }
  api_functions = toset([for r in values(local.routes) : r.fn])
}

resource "aws_apigatewayv2_integration" "fn" {
  for_each               = local.api_functions
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.fn[each.key].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "r" {
  for_each           = local.routes
  api_id             = aws_apigatewayv2_api.http.id
  route_key          = each.key
  target             = "integrations/${aws_apigatewayv2_integration.fn[each.value.fn].id}"
  authorization_type = each.value.auth ? "JWT" : "NONE"
  authorizer_id      = each.value.auth ? aws_apigatewayv2_authorizer.cognito.id : null
}

resource "aws_lambda_permission" "api" {
  for_each      = local.api_functions
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn[each.key].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/apigateway/${local.name}-api"
  retention_in_days = var.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true

  # Throttling protects the backend (and our Learner Lab budget) from abuse
  default_route_settings {
    throttling_rate_limit  = var.api_throttle_rate
    throttling_burst_limit = var.api_throttle_burst
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api.arn
    format = jsonencode({
      requestId = "$context.requestId"
      ip        = "$context.identity.sourceIp"
      route     = "$context.routeKey"
      status    = "$context.status"
      latencyMs = "$context.responseLatency"
      user      = "$context.authorizer.claims.sub"
      error     = "$context.authorizer.error"
    })
  }
}
