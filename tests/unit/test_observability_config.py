"""The one metrics store of decision 0058 (E28 slice 1, #482): conf/observability/ and the two units of conf/deploy/host_tasks.yaml
svc_host_services that run it on the data platform account pgdt-svc. Read as files: no listener beyond the loopback or a Unix socket, the
retention flags, exactly the six attributes of decision 0058 point 4, a Healthchecks check named by every alert, and the units written
disabled with a memory limit. `promtool check config` and `promtool check rules` run where promtool is on PATH, and are skipped elsewhere.
"""
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
OBS = REPO / "conf" / "observability"
sys.path.insert(0, str(REPO / "governance"))
import host_tasks as ht  # noqa: E402

DECLARED = ht.load(ht.DECLARED)
SVC_UNITS = {unit: text for unit, (_, text) in ht.user_host_units(DECLARED, "svc").items()}
UNITS = ("pgdt-prometheus.service", "pgdt-otelcol.service")
PROMETHEUS = yaml.safe_load((OBS / "prometheus.yml").read_text(encoding="utf-8"))
GATEWAY = yaml.safe_load((OBS / "otelcol-gateway.yaml").read_text(encoding="utf-8"))
RULES = yaml.safe_load((OBS / "rules.yaml").read_text(encoding="utf-8"))
SIX = {"service.name", "deployment.environment.name", "pgdt.audience", "http.route", "http.request.method", "http.response.status_code"}
LOOPBACK = re.compile(r"^127\.0\.0\.1:\d+$")


def _service(unit):
    """The unit's [Service] lines as (key, value) pairs, in order."""
    section, out = None, []
    for line in SVC_UNITS[unit].splitlines():
        if re.fullmatch(r"\[\w+\]", line):
            section = line
        elif section == "[Service]" and "=" in line:
            out.append(tuple(line.split("=", 1)))
    return out


def _exec_start(unit):
    return next(v for k, v in _service(unit) if k == "ExecStart")


def test_the_folder_holds_the_three_files_and_the_template_and_no_secret():
    assert sorted(p.name for p in OBS.iterdir()) == ["otelcol-gateway.yaml", "prometheus.yml", "rules.yaml", "web-config.template.yml"]
    template = yaml.safe_load((OBS / "web-config.template.yml").read_text(encoding="utf-8"))
    assert list(template) == ["basic_auth_users"] and list(template["basic_auth_users"]) == ["pgdt"]
    assert template["basic_auth_users"]["pgdt"].startswith("$2y$10$REPLACE")                       # a placeholder, never a real hash
    for path in OBS.iterdir():
        text = path.read_text(encoding="utf-8")
        assert text.isascii() and "\r" not in text, path.name
        assert not re.search(r"(?im)^\s*password:\s*[^$\s{]", text), path.name                   # a password only by reference
        assert "0.0.0.0" not in text and "[::]" not in text, path.name


def test_prometheus_scrapes_only_the_loopback_and_reads_the_rules():
    assert PROMETHEUS["rule_files"] == ["rules.yaml"]
    targets = {job["job_name"]: [t for sc in job["static_configs"] for t in sc["targets"]] for job in PROMETHEUS["scrape_configs"]}
    assert targets == {"prometheus": ["127.0.0.1:19090"], "otelcol": ["127.0.0.1:18888"]}
    own = next(job for job in PROMETHEUS["scrape_configs"] if job["job_name"] == "prometheus")
    assert own["basic_auth"] == {"username": "pgdt", "password_file": "client.password"}           # the store asks its own login
    assert set(PROMETHEUS["otlp"]["promote_resource_attributes"]) < SIX                             # the environment and the audience


def test_the_store_unit_listens_on_the_loopback_with_its_otlp_receiver_retention_and_login():
    run = _exec_start("pgdt-prometheus.service")
    flags = [w for w in shlex.split(run)[-1].split() if w.startswith("--")]
    for flag in ("--web.listen-address=127.0.0.1:19090", "--web.enable-otlp-receiver", "--storage.tsdb.retention.time=35d",
                 "--storage.tsdb.retention.size=10GB", "--storage.tsdb.path=%h/pgdt/prometheus", '--web.config.file="$$web"'):
        assert flag in flags, flag
    assert "PGDT_PROMETHEUS_WEB_CONFIG" in ht.host_setting_names() and '"$$(pgdt_setting PGDT_PROMETHEUS_WEB_CONFIG)"' in run
    assert run.split("exec ", 1)[1].startswith("%h/.local/lib/pgdt/prometheus/prometheus ")
    pre = next(v for k, v in _service("pgdt-prometheus.service") if k == "ExecStartPre")
    assert "names no file" in pre and "exit 1" in pre                                               # never without its login
    for name in ("prometheus.yml", "rules.yaml"):
        assert f'ln -sfn %h/pgdt/repo/conf/observability/{name} "$$dir/{name}"' in pre, name


def test_the_gateway_listens_only_on_a_unix_socket_and_its_own_telemetry_on_the_loopback():
    assert set(GATEWAY["receivers"]) == {"otlp", "hostmetrics"}
    protocols = GATEWAY["receivers"]["otlp"]["protocols"]
    assert protocols == {"grpc": {"transport": "unix", "endpoint": "${env:XDG_RUNTIME_DIR}/pgdt-otel/otlp.sock"}}
    host = GATEWAY["receivers"]["hostmetrics"]
    assert host["collection_interval"] == "60s" and set(host["scrapers"]) == {"cpu", "memory", "filesystem", "load", "network"}
    assert "process" not in host["scrapers"] and "processes" not in host["scrapers"]
    assert GATEWAY["exporters"] == {"otlphttp/prometheus": {"endpoint": "http://127.0.0.1:19090/api/v1/otlp",
                                                            "auth": {"authenticator": "basicauth/prometheus"}}}
    assert set(GATEWAY["extensions"]) == set(GATEWAY["service"]["extensions"]) == {"basicauth/prometheus"}   # a client only: no listener
    assert set(GATEWAY["extensions"]["basicauth/prometheus"]) == {"client_auth"}
    assert GATEWAY["extensions"]["basicauth/prometheus"]["client_auth"]["password"] == "${env:PGDT_PROMETHEUS_PASSWORD}"
    readers = GATEWAY["service"]["telemetry"]["metrics"]["readers"]
    assert [r["pull"]["exporter"]["prometheus"] for r in readers] == [{"host": "127.0.0.1", "port": 18888}]
    endpoints = re.findall(r"(?m)^\s*(?:endpoint|host):\s*(\S+)", (OBS / "otelcol-gateway.yaml").read_text(encoding="utf-8"))
    assert all(e.startswith(("127.0.0.1", "http://127.0.0.1:", "${env:XDG_RUNTIME_DIR}/")) for e in endpoints), endpoints


def test_the_allowlist_keeps_exactly_the_six_attributes_on_the_pipeline_that_receives_otlp():
    processors = GATEWAY["processors"]
    assert {"memory_limiter", "batch", "transform/allowlist"} == set(processors)
    kept = set()
    for block in processors["transform/allowlist"]["metric_statements"]:
        for statement in block["statements"]:
            m = re.fullmatch(r"keep_keys\(attributes, \[(.*)\]\)", statement)
            assert m, statement
            kept |= set(re.findall(r'"([^"]+)"', m.group(1)))
    assert kept == SIX
    sys.path.insert(0, str(REPO))
    from dt.api import telemetry                                                                    # the SDK's own allowlist, the same six
    assert kept == telemetry.RESOURCE_ATTRIBUTES | telemetry.METRIC_ATTRIBUTES
    pipelines = GATEWAY["service"]["pipelines"]
    otlp = [p for p in pipelines.values() if "otlp" in p["receivers"]]
    assert len(otlp) == 1 and otlp[0]["processors"] == ["memory_limiter", "transform/allowlist", "batch"]
    for p in pipelines.values():
        assert p["processors"][0] == "memory_limiter" and p["processors"][-1] == "batch" and p["exporters"] == ["otlphttp/prometheus"]


def test_every_alert_names_its_healthchecks_check_and_the_groups_are_the_issues():
    groups = {g["name"]: g["rules"] for g in RULES["groups"]}
    assert list(groups) == ["pgdt-platform-esi", "pgdt-slo-members"]
    alerts = [r for rules in groups.values() for r in rules if "alert" in r]
    assert len(alerts) == 5
    for rule in alerts:
        assert re.fullmatch(r"[a-z0-9-]+", rule["labels"]["check"]), rule["alert"]
    platform = {r["alert"]: r for r in groups["pgdt-platform-esi"]}
    assert all(r["for"] == "10m" for r in platform.values()) and len(platform) == 3
    exprs = " ".join(r["expr"] for r in platform.values())
    assert ">= 0.90" in exprs and "< 0.10" in exprs and "up == 0" in exprs
    slo = groups["pgdt-slo-members"]
    raw = re.compile(r"\bhttp_server_request_duration_seconds_(?:count|bucket)\{")                   # the histogram itself, not a recorded series
    for rule in slo:
        if "record" in rule:                                                                       # each reads the histogram, never the two routes
            uses = len(raw.findall(rule["expr"]))
            assert uses >= 1 and rule["expr"].count('http_route!="/healthz"') == rule["expr"].count('http_route!~"/v1/export/.*"') == uses, rule
        else:
            assert not raw.search(rule["expr"]) and rule["expr"].lstrip().startswith("pgdt:"), rule  # an alert reads the recorded series
    slo_alerts = {r["alert"]: r for r in slo if "alert" in r}
    burn = slo_alerts["PgdtMembersApiErrorBudgetFastBurn"]["expr"]
    assert "ratio_rate1h > (14.4 * 0.01)" in burn and "ratio_rate5m > (14.4 * 0.01)" in burn and "increase1h >= 20" in burn
    slow = slo_alerts["PgdtMembersApiSlow"]
    assert slow["for"] == "15m" and slow["expr"].endswith("> 0.25")


def test_the_units_are_written_disabled_with_a_memory_limit_and_no_docker():
    assert list(DECLARED[ht.SVC_HOST_SERVICES]["metrics store"]["units"]) == ["pgdt-prometheus.service"]
    assert list(DECLARED[ht.SVC_HOST_SERVICES]["gateway collector"]["units"]) == ["pgdt-otelcol.service"]
    for role in ht.HOST_ROLES:
        enabled = ht.enabled_host_timers(DECLARED, role)
        assert not set(UNITS) & set(enabled), role                                                  # the installer enables no service
    limits = {unit: dict(_service(unit))["MemoryMax"] for unit in UNITS}
    assert limits == {"pgdt-prometheus.service": "1G", "pgdt-otelcol.service": "256M"}
    for unit in UNITS:
        text = SVC_UNITS[unit]
        assert "docker" not in text.lower() and not ht.PLACEHOLDER.search(text) and "0.0.0.0" not in text, unit
        assert ("Restart", "on-failure") in _service(unit) and "WantedBy=default.target" in text, unit
    collector = _service("pgdt-otelcol.service")
    assert [v for k, v in collector if k == "ExecStartPre"] == ["/bin/mkdir -p %t/pgdt-otel", "/bin/chmod 0700 %t/pgdt-otel",
                                                               "/bin/rm -f %t/pgdt-otel/otlp.sock"]
    run = _exec_start("pgdt-otelcol.service")
    assert run.split("exec ", 1)[1] == ("%h/.local/lib/pgdt/otelcol-contrib/otelcol-contrib "
                                        "--config=%h/pgdt/repo/conf/observability/otelcol-gateway.yaml'")
    assert "export PGDT_PROMETHEUS_PASSWORD XDG_RUNTIME_DIR=%t;" in run


@pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="the unit's shell line runs on a POSIX host")
def test_the_collector_shell_reads_the_password_into_its_environment_and_refuses_without_it(tmp_path):
    """What the collector unit's ExecStart runs, once systemd has made `$$` a `$` and %h and %t paths: the password reaches the collector's
    environment, never its arguments, and with no client.password beside the web config the start stops before the collector runs."""
    home, run = tmp_path / "home", tmp_path / "run"
    binary = home / ".local" / "lib" / "pgdt" / "otelcol-contrib" / "otelcol-contrib"
    binary.parent.mkdir(parents=True)
    binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$HOME/argv"; env > "$HOME/env"\n', encoding="utf-8")
    binary.chmod(0o755)
    folder = tmp_path / "prometheus-conf"
    folder.mkdir()
    (folder / "web-config.yml").write_text("basic_auth_users: {}\n", encoding="utf-8")
    host_env = tmp_path / "host.env"
    host_env.write_text(f"PGDT_PROMETHEUS_WEB_CONFIG={(folder / 'web-config.yml').as_posix()}\n", encoding="utf-8")
    command = (shlex.split(_exec_start("pgdt-otelcol.service"))[-1].replace("$$", "$")
               .replace("%h", home.as_posix()).replace("%t", run.as_posix()))
    env = {k: v for k, v in os.environ.items() if not k.startswith("PGDT_PROMETHEUS")}
    env.update(HOME=home.as_posix(), PGDT_HOST_ENV=host_env.as_posix())
    r = subprocess.run(["bash", "-c", command], capture_output=True, text=True, env=env, cwd=REPO, timeout=30)
    assert r.returncode == 1 and "no client.password" in r.stderr and not (home / "argv").exists()
    (folder / "client.password").write_text("not-in-argv\n", encoding="utf-8")
    r = subprocess.run(["bash", "-c", command], capture_output=True, text=True, env=env, cwd=REPO, timeout=30)
    assert r.returncode == 0, r.stderr
    assert "not-in-argv" not in (home / "argv").read_text(encoding="utf-8")
    seen = (home / "env").read_text(encoding="utf-8").splitlines()
    assert "PGDT_PROMETHEUS_PASSWORD=not-in-argv" in seen and f"XDG_RUNTIME_DIR={run.as_posix()}" in seen


PROMTOOL = shutil.which("promtool")


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH")
def test_promtool_accepts_the_configuration_and_the_rules():
    r = subprocess.run([PROMTOOL, "check", "config", "--syntax-only", str(OBS / "prometheus.yml")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run([PROMTOOL, "check", "rules", str(OBS / "rules.yaml")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
