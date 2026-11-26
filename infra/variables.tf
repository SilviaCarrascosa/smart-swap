variable "region" {
  description = "Learner Lab only allows us-east-1 and us-west-2"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "lab_role_arn" {
  description = "Leave empty to use arn:aws:iam::<account>:role/LabRole"
  type        = string
  default     = ""
}

variable "alert_email" {
  description = "Email that receives ingestion reports and CloudWatch alarms (confirm the SNS subscription email!)"
  type        = string
  default     = ""
}

variable "ingestion_schedule" {
  description = "EventBridge schedule for the Open Food Facts + recipes ingestion"
  type        = string
  default     = "cron(0 3 ? * MON *)" # every Monday 03:00 UTC
}

variable "off_categories" {
  description = "Open Food Facts categories ingested every week"
  type        = list(string)
  default = [
    "en:yogurts",
    "en:breakfast-cereals",
    "en:biscuits",
    "en:chocolate-spreads",
    "en:sodas",
    "en:crisps",
    "en:breads",
    "en:cheeses",
    "en:ice-creams",
    "en:cereal-bars",
    "en:fruit-juices",
    "en:pizzas",
  ]
}

variable "off_country" {
  description = "Restrict ingestion to products sold in this country ('' = worldwide)"
  type        = string
  default     = "spain"
}

variable "off_pages_per_category" {
  type    = number
  default = 2
}

variable "bedrock_mode" {
  description = "auto = try Bedrock and fall back to rules; live = always try; mock = never call Bedrock"
  type        = string
  default     = "auto"

  validation {
    condition     = contains(["auto", "live", "mock"], var.bedrock_mode)
    error_message = "bedrock_mode must be auto, live or mock."
  }
}

variable "bedrock_model_id" {
  type    = string
  default = "anthropic.claude-3-haiku-20240307-v1:0"
}

variable "dev_origins" {
  description = "Extra CORS origins for local development of the frontend"
  type        = list(string)
  default     = ["http://localhost:8080"]
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "api_throttle_rate" {
  description = "Steady-state requests per second for the whole API"
  type        = number
  default     = 20
}

variable "api_throttle_burst" {
  type    = number
  default = 40
}

variable "frontend_mode" {
  description = <<-EOT
    How the website is served:
    "cloudfront"  = private S3 bucket behind CloudFront (Origin Access Identity), HTTPS. Preferred.
    "s3-website"  = public S3 static website (HTTP). Fallback when the lab does not allow CloudFront.
    scripts/check-permissions.sh picks the right one for your lab.
  EOT
  type        = string
  default     = "cloudfront"

  validation {
    condition     = contains(["cloudfront", "s3-website"], var.frontend_mode)
    error_message = "frontend_mode must be cloudfront or s3-website."
  }
}

variable "spoonacular_api_key" {
  description = "Spoonacular Food API key (free plan). Empty = only TheMealDB and community recipes. Put it in terraform.tfvars, never in code."
  type        = string
  default     = ""
  sensitive   = true
}
