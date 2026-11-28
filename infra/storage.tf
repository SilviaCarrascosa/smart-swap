# Learner Lab blocks s3:GetBucketObjectLockConfiguration, which the Terraform
# aws_s3_bucket resource always reads. The two buckets are therefore created by
# scripts/bootstrap-state.sh (AWS CLI) and Terraform manages everything else
# about them (encryption, public access block, lifecycle, CORS, policy, objects).
data "aws_s3_bucket" "data" {
  bucket = "${local.name}-data-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = data.aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  bucket = data.aws_s3_bucket.data.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "data" {
  bucket = data.aws_s3_bucket.data.id

  rule {
    id     = "delete-user-photos-after-1-day"
    status = "Enabled"
    filter {
      prefix = "uploads/"
    }
    expiration {
      days = 1
    }
  }

  rule {
    id     = "raw-to-infrequent-access-then-expire"
    status = "Enabled"
    filter {
      prefix = "raw/"
    }
    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
    expiration {
      days = 180
    }
  }
}

resource "aws_s3_bucket_cors_configuration" "data" {
  bucket = data.aws_s3_bucket.data.id
  cors_rule {
    allowed_methods = ["PUT"]
    allowed_origins = concat([local.site_origin, aws_apigatewayv2_api.http.api_endpoint], var.dev_origins)
    allowed_headers = ["content-type"]
    max_age_seconds = 3000
  }
}

# ---------------------------------------------------------------------------
# DynamoDB (on-demand: pay per request, scales to zero)
# ---------------------------------------------------------------------------
resource "aws_dynamodb_table" "products" {
  name         = "${local.name}-products"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "barcode"

  attribute {
    name = "barcode"
    type = "S"
  }
  attribute {
    name = "main_category"
    type = "S"
  }
  attribute {
    name = "popularity"
    type = "N"
  }

  # Candidate retrieval: "all products of the same category, most popular first"
  global_secondary_index {
    name            = "category-index"
    hash_key        = "main_category"
    range_key       = "popularity"
    projection_type = "ALL"
  }
}

resource "aws_dynamodb_table" "recipes" {
  name         = "${local.name}-recipes"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "recipe_id"

  attribute {
    name = "recipe_id"
    type = "S"
  }
  attribute {
    name = "author"
    type = "S"
  }
  attribute {
    name = "updated_at"
    type = "N"
  }

  # Sparse index: only user-shared recipes have an author -> profiles and the feed
  global_secondary_index {
    name            = "author-index"
    hash_key        = "author"
    range_key       = "updated_at"
    projection_type = "ALL"
  }
}

resource "aws_dynamodb_table" "users" {
  name         = "${local.name}-users"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"

  attribute {
    name = "user_id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }
}

resource "aws_dynamodb_table" "ratings" {
  name         = "${local.name}-ratings"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pair" # "<original>#<alternative>"
  range_key    = "sk"   # user id, or "#AGG" for the aggregate item

  attribute {
    name = "pair"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  attribute {
    name = "agg_type"
    type = "S"
  }
  attribute {
    name = "bayes"
    type = "N"
  }

  # Sparse index: only aggregate items have agg_type -> community leaderboard
  global_secondary_index {
    name            = "top-index"
    hash_key        = "agg_type"
    range_key       = "bayes"
    projection_type = "ALL"
  }

  point_in_time_recovery {
    enabled = true
  }
}

resource "aws_dynamodb_table" "searches" {
  name         = "${local.name}-searches"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"
  range_key    = "created_at"

  attribute {
    name = "user_id"
    type = "S"
  }
  attribute {
    name = "created_at"
    type = "N"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

# ---------------------------------------------------------------------------
# Social: unique usernames, follows, saved-recipe folders
# ---------------------------------------------------------------------------
resource "aws_dynamodb_table" "usernames" {
  name         = "${local.name}-usernames"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "username" # a conditional put on this key makes names unique

  attribute {
    name = "username"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }
}

resource "aws_dynamodb_table" "follows" {
  name         = "${local.name}-follows"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "follower_id"
  range_key    = "followee_id"

  attribute {
    name = "follower_id"
    type = "S"
  }
  attribute {
    name = "followee_id"
    type = "S"
  }

  # "who follows this user"
  global_secondary_index {
    name            = "followers-index"
    hash_key        = "followee_id"
    range_key       = "follower_id"
    projection_type = "KEYS_ONLY"
  }
}

resource "aws_dynamodb_table" "library" {
  name         = "${local.name}-library"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"
  range_key    = "sk" # "F#<folder>" = folder, "R#<folder>#<recipe>" = saved recipe

  attribute {
    name = "user_id"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }
}
