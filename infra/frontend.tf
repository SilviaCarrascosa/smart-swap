# Static PWA hosting. Two modes (see var.frontend_mode):
#  - cloudfront: private bucket + CloudFront Origin Access Identity. HTTPS is
#    required for PWAs (service worker, install) - this is the target design.
#  - s3-website: public S3 static website over HTTP, for labs where CloudFront
#    creation is not allowed. Same app, without the PWA install/offline features.
#
# The bucket itself is created by scripts/bootstrap-state.sh (see storage.tf).
data "aws_s3_bucket" "frontend" {
  bucket = "${local.name}-web-${data.aws_caller_identity.current.account_id}"
}

locals {
  use_cloudfront = var.frontend_mode == "cloudfront"
  site_url = (local.use_cloudfront
    ? "https://${aws_cloudfront_distribution.frontend[0].domain_name}"
  : "http://${aws_s3_bucket_website_configuration.frontend[0].website_endpoint}")
  site_origin = local.site_url
}

resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket                  = data.aws_s3_bucket.frontend.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = local.use_cloudfront
  restrict_public_buckets = local.use_cloudfront
}

# ---------------------------------------------------------------- CloudFront mode
resource "aws_cloudfront_origin_access_identity" "frontend" {
  count   = local.use_cloudfront ? 1 : 0
  comment = "${local.name} website"
}

resource "aws_cloudfront_distribution" "frontend" {
  count               = local.use_cloudfront ? 1 : 0
  enabled             = true
  comment             = "Smart Swap PWA"
  default_root_object = "index.html"
  price_class         = "PriceClass_100" # Europe + North America edges only (cheapest)

  origin {
    domain_name = data.aws_s3_bucket.frontend.bucket_regional_domain_name
    origin_id   = "s3-frontend"
    s3_origin_config {
      origin_access_identity = aws_cloudfront_origin_access_identity.frontend[0].cloudfront_access_identity_path
    }
  }

  default_cache_behavior {
    target_origin_id           = "s3-frontend"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = "658327ea-f89d-4fab-a63d-7e88639e58f6" # AWS managed "CachingOptimized"
    response_headers_policy_id = "67f7725c-6f97-4210-82d7-5512b31e9d03" # AWS managed "SecurityHeadersPolicy" (HSTS, nosniff, frame-options...)
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

# ---------------------------------------------------------------- S3 website mode
resource "aws_s3_bucket_website_configuration" "frontend" {
  count  = local.use_cloudfront ? 0 : 1
  bucket = data.aws_s3_bucket.frontend.id
  index_document {
    suffix = "index.html"
  }
}

# ---------------------------------------------------------------- bucket policy
data "aws_iam_policy_document" "frontend" {
  statement {
    sid       = local.use_cloudfront ? "AllowCloudFrontOnly" : "PublicReadWebsite"
    actions   = ["s3:GetObject"]
    resources = ["${data.aws_s3_bucket.frontend.arn}/*"]
    principals {
      type        = "AWS"
      identifiers = local.use_cloudfront ? [aws_cloudfront_origin_access_identity.frontend[0].iam_arn] : ["*"]
    }
  }
}

resource "aws_s3_bucket_policy" "frontend" {
  bucket     = data.aws_s3_bucket.frontend.id
  policy     = data.aws_iam_policy_document.frontend.json
  depends_on = [aws_s3_bucket_public_access_block.frontend]
}

# ---------------------------------------------------------------- upload the site
locals {
  web_dir = "${path.module}/../frontend"
  mime = {
    html        = "text/html; charset=utf-8"
    css         = "text/css; charset=utf-8"
    js          = "application/javascript; charset=utf-8"
    json        = "application/json"
    webmanifest = "application/manifest+json"
    svg         = "image/svg+xml"
    png         = "image/png"
    ico         = "image/x-icon"
  }
  web_files = [for f in fileset(local.web_dir, "**") : f if f != "config.js" && !startswith(f, "node_modules/")]
}

resource "aws_s3_object" "web" {
  for_each      = toset(local.web_files)
  bucket        = data.aws_s3_bucket.frontend.id
  key           = each.value
  source        = "${local.web_dir}/${each.value}"
  etag          = filemd5("${local.web_dir}/${each.value}")
  content_type  = lookup(local.mime, reverse(split(".", each.value))[0], "application/octet-stream")
  cache_control = can(regex("\\.(svg|png|ico)$", each.value)) ? "public, max-age=86400" : "no-cache"
}

# Runtime configuration generated from the infrastructure outputs
resource "aws_s3_object" "config" {
  bucket        = data.aws_s3_bucket.frontend.id
  key           = "config.js"
  content_type  = "application/javascript; charset=utf-8"
  cache_control = "no-cache"
  content = "window.SMART_SWAP_CONFIG = ${jsonencode({
    apiUrl     = aws_apigatewayv2_api.http.api_endpoint
    region     = var.region
    userPoolId = aws_cognito_user_pool.users.id
    clientId   = aws_cognito_user_pool_client.web.id
    demo       = false
  })};\n"
}
