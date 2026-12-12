# The checks the account already holds, adopted once. Their UUIDs are not in the repository (each is the secret part of a ping URL), so the
# project lead gives them as var.existing_check_ids at the first apply (RUNBOOK, "The outside dead-man switch (Healthchecks.io)").

import {
  for_each = var.existing_check_ids
  to       = healthchecksio_check.this[each.key]
  id       = each.value
}
