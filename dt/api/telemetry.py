"""The API's request metrics, sent as OpenTelemetry over OTLP to the account's collector (decision 0058). Off unless OTEL_EXPORTER_OTLP_ENDPOINT is set.

Unset, `instrument` returns None at once: no OpenTelemetry module is imported, no meter provider or exporter is made and no thread starts, so the
application is exactly the one `dt/api/app.py` built. Set, it makes one meter provider that is not the global one, with one reader that exports
every OTEL_METRIC_EXPORT_INTERVAL (default 60 s), and instruments the FastAPI application with it:

  exporter   OTLP over HTTP/protobuf (opentelemetry-exporter-otlp-proto-http), to <endpoint>/v1/metrics. The gRPC exporter would add grpcio, a
             native wheel per platform, for a link from the API to a collector on the same host; HTTP/protobuf needs only requests and protobuf,
             which the lock already holds. The exporter reads its own standard OTEL_EXPORTER_OTLP_* variables (endpoint, headers, timeout).
  metric     http.server.request.duration, a histogram in seconds under the stable HTTP semantic conventions: its count is the request rate, its
             status codes the errors, its buckets the latency. The instrumentation's other instruments (active requests, body sizes) are
             dropped by a view.
  attributes an allowlist, applied by that view inside the SDK before anything is exported: http.route (the route template, such as
             /v1/stations/{key}, never the raw path), http.request.method and http.response.status_code. The client address, the user, the
             query string, the headers and the URL are never recorded.
  resource   from the standard OTEL_SERVICE_NAME and OTEL_RESOURCE_ATTRIBUTES, kept to service.name (default pgdt-api),
             deployment.environment.name and pgdt.audience; every other resource attribute is dropped.
  excluded   /healthz, which the service level of decision 0058 does not count.

No tracer provider and no log exporter are made: the instrumentation is handed a no-op tracer provider, so no span is recorded whatever the
process's global provider is. The collector that receives the metrics arrives with conf/observability/ (decision 0058, slice 3).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

if TYPE_CHECKING:
    from fastapi import FastAPI

ENDPOINT_ENV = "OTEL_EXPORTER_OTLP_ENDPOINT"
DEFAULT_SERVICE_NAME = "pgdt-api"
METRIC = "http.server.request.duration"
METRIC_ATTRIBUTES = frozenset({"http.route", "http.request.method", "http.response.status_code"})
RESOURCE_ATTRIBUTES = frozenset({"service.name", "deployment.environment.name", "pgdt.audience"})
# Matched against scheme://host/path (the instrumentation's URL, without the query): /healthz and nothing that merely contains it.
EXCLUDED_URLS = r"^[a-z]+://[^/]*/healthz$"
# The instrumentation records http.server.request.duration only under the stable HTTP conventions, which this standard variable turns on;
# without it, it records the older http.server.duration in milliseconds.
SEMCONV_OPT_IN_ENV = "OTEL_SEMCONV_STABILITY_OPT_IN"
SEMCONV_HTTP = ("http", "http/dup")


def enabled(env: Mapping[str, str] = os.environ) -> bool:
    return bool((env.get(ENDPOINT_ENV) or "").strip())


def resource(env: Mapping[str, str] = os.environ) -> Any:
    """The resource from the standard variables, kept to the allowlist; service.name is pgdt-api unless OTEL_SERVICE_NAME or
    OTEL_RESOURCE_ATTRIBUTES names another."""
    from opentelemetry.sdk.resources import Resource

    attributes: dict[str, str] = {"service.name": DEFAULT_SERVICE_NAME}
    for pair in (env.get("OTEL_RESOURCE_ATTRIBUTES") or "").split(","):
        key, sep, value = pair.partition("=")
        # The specification percent-encodes the values.
        if sep and key.strip() and value.strip():
            attributes[key.strip()] = unquote(value.strip())
    if (env.get("OTEL_SERVICE_NAME") or "").strip():
        attributes["service.name"] = env["OTEL_SERVICE_NAME"].strip()
    return Resource({k: v for k, v in attributes.items() if k in RESOURCE_ATTRIBUTES})


def views() -> list[Any]:
    """One view keeps the request duration with the allowlisted attributes; the other drops every other instrument. An instrument that
    matches both views gets one stream from each, and the dropping one exports nothing."""
    from opentelemetry.sdk.metrics.view import DropAggregation, View

    return [
        View(instrument_name=METRIC, attribute_keys=set(METRIC_ATTRIBUTES)),
        View(instrument_name="*", aggregation=DropAggregation()),
    ]


def exporting_reader() -> Any:
    """The production reader: OTLP over HTTP/protobuf, exported periodically. Configured by the standard OTEL_EXPORTER_OTLP_* variables."""
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

    return PeriodicExportingMetricReader(OTLPMetricExporter())


def _stable_http_conventions() -> None:
    """Turn on the stable HTTP conventions for this process, keeping any other opt-in the variable already holds."""
    opted = [s.strip() for s in (os.environ.get(SEMCONV_OPT_IN_ENV) or "").split(",") if s.strip()]
    if not any(s in SEMCONV_HTTP for s in opted):
        os.environ[SEMCONV_OPT_IN_ENV] = ",".join([*opted, "http"])


def instrument(app: FastAPI, env: Mapping[str, str] = os.environ) -> Any:
    """Instrument `app` when OTEL_EXPORTER_OTLP_ENDPOINT is set and return its meter provider; otherwise do nothing and return None.
    The tests replace `exporting_reader` with the SDK's in-memory reader."""
    if not enabled(env):
        return None
    _stable_http_conventions()
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.trace import NoOpTracerProvider

    provider = MeterProvider(
        metric_readers=[exporting_reader()],
        resource=resource(env),
        views=views(),
    )
    FastAPIInstrumentor.instrument_app(
        app,
        meter_provider=provider,
        tracer_provider=NoOpTracerProvider(),
        excluded_urls=EXCLUDED_URLS,
    )
    return provider
