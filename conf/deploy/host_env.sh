# Source this file; do not run it.  . conf/deploy/host_env.sh
#
# pgdt_setting NAME: a host setting for a shell script, by the rule of dt/paths.py (Zetrach-Solution/power-grid-dt-history#1841): the environment variable NAME when it is
# set and not empty, else the line NAME=value of the host env file ($PGDT_HOST_ENV, or ~/.config/pgdt/host.env), else nothing.
# It prints the value, or nothing, and always returns 0; the caller decides what a missing value means. The names and their meanings
# are in conf/deploy/host.env.template. The file format is the one dt/paths.py reads: a value ends where whitespace and # begin a
# comment, spaces around it are dropped, a carriage return and a UTF-8 byte order mark are ignored, and nothing is expanded.

pgdt_host_env_file() {
  printf '%s' "${PGDT_HOST_ENV:-$HOME/.config/pgdt/host.env}"
}

pgdt_setting() {
  local name="$1" file value
  [[ "$name" =~ ^[A-Z][A-Z0-9_]*$ ]] || { echo "pgdt_setting: '$name' is not a setting name" >&2; return 0; }
  if [ -n "${!name:-}" ]; then printf '%s' "${!name}"; return 0; fi
  file="$(pgdt_host_env_file)"
  [ -f "$file" ] || return 0
  value="$(sed -e '1s/^\xef\xbb\xbf//' -e 's/\r$//' "$file" \
           | sed -n -e "s/^[[:space:]]*${name}=//p" | tail -n 1 \
           | sed -e 's/[[:space:]]#.*$//' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  printf '%s' "$value"
}
