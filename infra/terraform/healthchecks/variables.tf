variable "healthchecks_api_key" {
  description = "The Healthchecks.io project's read-write API key. Given as TF_VAR_healthchecks_api_key from the project lead's secret store; never in a file."
  type        = string
  sensitive   = true
  nullable    = false
}

variable "existing_check_ids" {
  description = "For the first apply only: the UUID of each check that already exists on the account, by the key of local.checks, so the apply adopts it rather than creating a second one. Given as TF_VAR_existing_check_ids from the secret store (a ping URL holds its UUID); empty once the state holds the checks."
  type        = map(string)
  default     = {}
}
