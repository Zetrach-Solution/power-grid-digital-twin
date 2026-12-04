"""Estimation engines, one package per method version.

Rules that keep this from becoming six half-dead engines:
  - a version is frozen once published; only bug fixes land in it
  - every version carries its own golden reference
  - a new version is a new directory, never an edit to the old one in place
"""
