locals {
  name = "${var.project}-${var.environment}"
}

data "aws_caller_identity" "current" {}

# ---------------------------------------------------------------- DynamoDB
resource "aws_dynamodb_table" "readings" {
  name         = "${local.name}-readings"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "trailer_id"
  range_key    = "ts"

  attribute {
    name = "trailer_id"
    type = "S"
  }

  attribute {
    name = "ts"
    type = "N"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }
}

resource "aws_dynamodb_table" "trailer_state" {
  name         = "${local.name}-trailer-state"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "trailer_id"

  attribute {
    name = "trailer_id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }
}

# --------------------------------------------------------------------- SQS
resource "aws_sqs_queue" "readings_dlq" {
  name                      = "${local.name}-readings-dlq"
  message_retention_seconds = 1209600 # 14 days to inspect bad data
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "readings" {
  name                       = "${local.name}-readings"
  visibility_timeout_seconds = 180 # 6x the ingest Lambda timeout, per AWS guidance
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.readings_dlq.arn
    maxReceiveCount     = 5
  })
}

# --------------------------------------------------------------------- SNS
resource "aws_sns_topic" "alerts" {
  name              = "${local.name}-alerts"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_sns_topic_subscription" "sms" {
  count     = var.alert_sms_number == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "sms"
  endpoint  = var.alert_sms_number

  # Text only the critical stuff; recovery/door notices go to email.
  filter_policy = jsonencode({ severity = ["CRITICAL"] })
}

# Separate topic for operational alarms (pipeline health, not cargo).
# No KMS key here on purpose: CloudWatch alarms cannot publish to a topic
# encrypted with the AWS-managed aws/sns key (they would need a customer key).
resource "aws_sns_topic" "ops" {
  name = "${local.name}-ops"
}

resource "aws_sns_topic_subscription" "ops_email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.ops.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
