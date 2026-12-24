resource "aws_wafv2_web_acl" "bank" {
  name  = local.name
  scope = "REGIONAL"
  default_action {
    allow {}
  }
  rule {
    name     = "ip-volume"
    priority = 1
    action {
      block {}
    }
    statement {
      rate_based_statement {
        limit              = 300
        aggregate_key_type = "IP"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "BankIpVolume"
      sampled_requests_enabled   = false
    }
  }
  rule {
    name     = "common"
    priority = 2
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "BankCommon"
      sampled_requests_enabled   = false
    }
  }
  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "BankEdge"
    sampled_requests_enabled   = false
  }
}
resource "aws_wafv2_web_acl_association" "bank" {
  resource_arn = aws_api_gateway_stage.dev.arn
  web_acl_arn  = aws_wafv2_web_acl.bank.arn
}
resource "aws_cloudwatch_log_metric_filter" "signals" {
  for_each       = toset(["Anomaly", "Denied", "StoreFailure", "Throttled"])
  name           = "${local.name}-${each.key}"
  log_group_name = aws_cloudwatch_log_group.fn.name
  pattern        = "{ $.event = \"${each.key}\" }"
  metric_transformation {
    name      = each.key
    namespace = local.name
    value     = "1"
  }
}
resource "aws_sns_topic" "alerts" {
  name = local.name
}
variable "alert_email" {
  type    = string
  default = ""
}
resource "aws_sns_topic_subscription" "email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
resource "aws_cloudwatch_metric_alarm" "signals" {
  for_each            = toset(["Anomaly", "StoreFailure", "Errors"])
  alarm_name          = "${local.name}-${each.key}"
  namespace           = each.key == "Errors" ? "AWS/Lambda" : local.name
  dimensions          = each.key == "Errors" ? { FunctionName = aws_lambda_function.fn.function_name } : {}
  metric_name         = each.key
  period              = 60
  evaluation_periods  = 1
  threshold           = 1
  statistic           = "Sum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
resource "aws_cloudwatch_dashboard" "bank" {
  dashboard_name = local.name
  dashboard_body = jsonencode({ widgets = [for i, title in ["Authorization and service signals", "REST API traffic", "WAF blocks"] : {
    type = "metric", width = 12, height = 6, x = 0, y = i * 6,
    properties = { title = title, region = var.region, period = 60, stat = "Sum", view = "timeSeries",
    metrics = i == 0 ? [for m in ["Denied", "Anomaly", "Throttled", "StoreFailure"] : [local.name, m]] : i == 1 ? [for m in ["Count", "4XXError", "5XXError"] : ["AWS/ApiGateway", m, "ApiName", local.name, "Stage", "dev"]] : [["AWS/WAFV2", "BlockedRequests", "WebACL", "BankEdge", "Region", var.region, "Rule", "ALL"]] }
  }] })
}
