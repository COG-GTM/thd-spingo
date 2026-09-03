variable "service_account_name" {
  type = string
}

variable "service_account_prefix" {
  type    = string
  default = "svc"
}

variable "bucket_name" {
  type = string
}

variable "gcp_project" {
  type        = string
  description = "GCP project name"
}

variable "roles" {
  type = list(string)
}

variable "create_and_store_key" {
  type        = bool
  default     = false
  description = "Generate a long-lived JSON key for this service account and store it in Vault. Prefer false (Workload Identity / attached VM identity)."
}

variable "store_key_in_bucket" {
  type        = bool
  default     = false
  description = "Also write the JSON key to .gcp/<name>.json in var.bucket_name. Only for accounts whose key halyard scripts read from the synced bucket."
}
