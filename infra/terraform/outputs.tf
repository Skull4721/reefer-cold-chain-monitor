output "readings_queue_url" {
  description = "Point the simulator here: --sink sqs --queue-url <this>"
  value       = aws_sqs_queue.readings.url
}

output "api_url" {
  description = "Base URL for the dashboard API (VITE_API_URL)."
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "dashboard_url" {
  value = "https://${aws_cloudfront_distribution.dashboard.domain_name}"
}

output "dashboard_bucket" {
  value = aws_s3_bucket.dashboard.bucket
}

output "cloudfront_distribution_id" {
  value = aws_cloudfront_distribution.dashboard.id
}

output "alert_topic_arn" {
  value = aws_sns_topic.alerts.arn
}
