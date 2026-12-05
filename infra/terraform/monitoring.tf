# Pipeline-health alarms -> ops topic. These watch the system, not the cargo.

resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "${local.name}-dlq-has-messages"
  alarm_description   = "Readings are failing validation or processing and landing in the DLQ."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.readings_dlq.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

resource "aws_cloudwatch_metric_alarm" "queue_backlog_age" {
  alarm_name          = "${local.name}-queue-backlog"
  alarm_description   = "Oldest unprocessed reading is over 5 minutes old; alerts are delayed."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  dimensions          = { QueueName = aws_sqs_queue.readings.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 3
  threshold           = 300
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

resource "aws_cloudwatch_metric_alarm" "ingest_errors" {
  alarm_name          = "${local.name}-ingest-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.ingest.function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

# The ingest code logs ALERT_PUBLISH_FAILED if SNS rejects a cargo alert.
resource "aws_cloudwatch_log_metric_filter" "alert_publish_failed" {
  name           = "${local.name}-alert-publish-failed"
  log_group_name = aws_cloudwatch_log_group.ingest.name
  pattern        = "{ $.event = \"ALERT_PUBLISH_FAILED\" }"

  metric_transformation {
    name      = "AlertPublishFailed"
    namespace = "ReeferColdChain"
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "alert_publish_failed" {
  alarm_name          = "${local.name}-alert-publish-failed"
  alarm_description   = "A cargo temperature alert could not be delivered."
  namespace           = "ReeferColdChain"
  metric_name         = "AlertPublishFailed"
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}
