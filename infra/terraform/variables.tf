variable "project" {
  description = "Name prefix for every resource."
  type        = string
  default     = "reefer-coldchain"
}

variable "environment" {
  description = "Deployment environment (dev, prod)."
  type        = string
  default     = "dev"
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "alert_email" {
  description = "Email that receives breach alerts. AWS sends a confirmation link first. Leave empty to skip."
  type        = string
  default     = ""
}

variable "alert_sms_number" {
  description = "Optional E.164 phone number (+16055551234) for SMS alerts. Leave empty to skip."
  type        = string
  default     = ""
}

variable "temp_grace_minutes" {
  description = "Minutes a trailer must stay out of range before a breach alert fires."
  type        = number
  default     = 10
}

variable "door_grace_minutes" {
  description = "Minutes a door may stay open before an alert fires."
  type        = number
  default     = 15
}

variable "reading_ttl_days" {
  description = "Raw readings expire from DynamoDB after this many days."
  type        = number
  default     = 30
}

variable "log_retention_days" {
  type    = number
  default = 14
}
