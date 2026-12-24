terraform {
  required_version = ">=1.9, <2.0"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "5.100.0" }
    archive = { source = "hashicorp/archive", version = "2.7.1" }
  }
}
variable "region" {
  default = "us-east-1"
}
provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "EnterpriseBankingAPISecurity", Environment = "dev" }
  }
}
data "aws_caller_identity" "me" {}
locals {
  name     = "bankapi-${data.aws_caller_identity.me.account_id}-${var.region}"
  callback = "http://localhost:8765/callback"
}
resource "aws_cognito_user_pool" "bank" {
  name = local.name
  admin_create_user_config {
    allow_admin_create_user_only = true
  }
  password_policy {
    minimum_length    = 16
    require_lowercase = true
    require_uppercase = true
    require_symbols   = true
    require_numbers   = true
  }
}
resource "aws_cognito_user_pool_domain" "bank" {
  domain       = "bankapi-${substr(sha256(aws_cognito_user_pool.bank.id), 0, 18)}"
  user_pool_id = aws_cognito_user_pool.bank.id
}
resource "aws_cognito_resource_server" "api" {
  identifier   = "bank"
  name         = "Banking"
  user_pool_id = aws_cognito_user_pool.bank.id
  dynamic "scope" {
    for_each = toset(["balances", "statements"])
    content {
      scope_name        = scope.value
      scope_description = "Read own ${scope.value}"
    }
  }
}
resource "aws_cognito_user_pool_client" "cli" {
  name                                 = "local-pkce"
  user_pool_id                         = aws_cognito_user_pool.bank.id
  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = concat(["openid"], tolist(aws_cognito_resource_server.api.scope_identifiers))
  callback_urls                        = [local.callback]
  supported_identity_providers         = ["COGNITO"]
  prevent_user_existence_errors        = "ENABLED"
  access_token_validity                = 10
  id_token_validity                    = 10
  refresh_token_validity               = 1
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}
resource "aws_dynamodb_table" "data" {
  name         = local.name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  range_key    = "sk"
  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  ttl {
    attribute_name = "expires"
    enabled        = true
  }
}
