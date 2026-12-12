output "ping_urls" {
  description = "The ping URL of each check, by the key of local.checks: the content of $PGDT_STATE_DIR/secrets/healthchecks_<key>.url, which orchestration/liveness_ping.py reads."
  value       = { for key, check in healthchecksio_check.this : key => check.ping_url }
  sensitive   = true
}
