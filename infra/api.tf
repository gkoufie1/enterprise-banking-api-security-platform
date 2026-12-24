resource "aws_cloudwatch_log_group" "fn" {
  name              = "/aws/lambda/${local.name}"
  retention_in_days = 7
}
resource "aws_iam_role" "fn" {
  name = local.name
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
  Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" } }] })
}
resource "aws_iam_role_policy" "fn" {
  role = aws_iam_role.fn.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:UpdateItem"], Resource = aws_dynamodb_table.data.arn },
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.fn.arn}:*" }
  ] })
}
data "archive_file" "fn" {
  type        = "zip"
  source_file = "${path.module}/../app/handler.py"
  output_path = "${path.module}/function.zip"
}
resource "aws_lambda_function" "fn" {
  function_name    = local.name
  role             = aws_iam_role.fn.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.fn.output_path
  source_code_hash = data.archive_file.fn.output_base64sha256
  timeout          = 8
  environment {
    variables = {
      TABLE     = aws_dynamodb_table.data.name
      CLIENT_ID = aws_cognito_user_pool_client.cli.id
      ISSUER    = "https://${aws_cognito_user_pool.bank.endpoint}"
    }
  }
  depends_on = [aws_iam_role_policy.fn]
}
resource "aws_api_gateway_rest_api" "bank" {
  name = local.name
  endpoint_configuration {
    types = ["REGIONAL"]
  }
}
resource "aws_api_gateway_authorizer" "bank" {
  name          = "bankCognito"
  type          = "COGNITO_USER_POOLS"
  rest_api_id   = aws_api_gateway_rest_api.bank.id
  provider_arns = [aws_cognito_user_pool.bank.arn]
}
resource "aws_api_gateway_resource" "root" {
  for_each    = toset(["accounts", "statements"])
  rest_api_id = aws_api_gateway_rest_api.bank.id
  parent_id   = aws_api_gateway_rest_api.bank.root_resource_id
  path_part   = each.key
}
resource "aws_api_gateway_resource" "id" {
  rest_api_id = aws_api_gateway_rest_api.bank.id
  parent_id   = aws_api_gateway_resource.root["accounts"].id
  path_part   = "{id}"
}
resource "aws_api_gateway_model" "statement" {
  rest_api_id  = aws_api_gateway_rest_api.bank.id
  name         = "StatementRequest"
  content_type = "application/json"
  schema       = file("${path.module}/../app/statement.json")
}
resource "aws_api_gateway_request_validator" "schema" {
  name                        = "validate"
  rest_api_id                 = aws_api_gateway_rest_api.bank.id
  validate_request_body       = true
  validate_request_parameters = true
}
locals {
  routes = {
    GET  = { resource = aws_api_gateway_resource.id.id, scope = "bank/balances" }
    POST = { resource = aws_api_gateway_resource.root["statements"].id, scope = "bank/statements" }
  }
}
resource "aws_api_gateway_method" "route" {
  for_each             = local.routes
  rest_api_id          = aws_api_gateway_rest_api.bank.id
  resource_id          = each.value.resource
  http_method          = each.key
  authorization        = "COGNITO_USER_POOLS"
  authorizer_id        = aws_api_gateway_authorizer.bank.id
  authorization_scopes = [each.value.scope]
  request_validator_id = aws_api_gateway_request_validator.schema.id
  request_models       = each.key == "POST" ? { "$default" = aws_api_gateway_model.statement.name } : {}
  request_parameters   = each.key == "GET" ? { "method.request.path.id" = true } : {}
}
resource "aws_api_gateway_integration" "fn" {
  for_each                = local.routes
  rest_api_id             = aws_api_gateway_rest_api.bank.id
  resource_id             = each.value.resource
  http_method             = aws_api_gateway_method.route[each.key].http_method
  type                    = "AWS_PROXY"
  integration_http_method = "POST"
  uri                     = aws_lambda_function.fn.invoke_arn
}
resource "aws_lambda_permission" "gateway" {
  for_each      = { GET = "accounts/*", POST = "statements" }
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.bank.execution_arn}/dev/${each.key}/${each.value}"
}
resource "aws_api_gateway_deployment" "bank" {
  rest_api_id = aws_api_gateway_rest_api.bank.id
  triggers    = { config = sha1(jsonencode([filesha256("${path.module}/api.tf"), aws_api_gateway_model.statement.schema, aws_api_gateway_integration.fn, aws_api_gateway_method.route, aws_api_gateway_authorizer.bank.id])) }
  lifecycle {
    create_before_destroy = true
  }
}
resource "aws_api_gateway_stage" "dev" {
  stage_name    = "dev"
  rest_api_id   = aws_api_gateway_rest_api.bank.id
  deployment_id = aws_api_gateway_deployment.bank.id
}
resource "aws_api_gateway_method_settings" "limits" {
  rest_api_id = aws_api_gateway_rest_api.bank.id
  stage_name  = aws_api_gateway_stage.dev.stage_name
  method_path = "*/*"
  settings {
    metrics_enabled        = true
    throttling_burst_limit = 10
    throttling_rate_limit  = 5
  }
}
output "demo" {
  value = {
    region   = var.region
    api      = aws_api_gateway_stage.dev.invoke_url
    table    = aws_dynamodb_table.data.name
    pool     = aws_cognito_user_pool.bank.id
    client   = aws_cognito_user_pool_client.cli.id
    issuer   = "https://${aws_cognito_user_pool.bank.endpoint}"
    domain   = "https://${aws_cognito_user_pool_domain.bank.domain}.auth.${var.region}.amazoncognito.com"
    callback = local.callback
  }
}
