"""HTTP API on the standard library only.

Endpoints:
  GET  /health    liveness plus registry counts
  GET  /models    registered model versions (optional ?name=&stage=)
  POST /evaluate  drift + gate for inline reference/current columns

No auth, TLS or rate limiting: put it behind a gateway before exposing
it anywhere. See SECURITY.md.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping, Optional, Union
from urllib.parse import parse_qs, urlparse

from .drift import DriftConfig, detect_drift
from .gate import GateConfig, evaluate_gate
from .registry import ModelRegistry
from .report import build_evaluation_report

MAX_BODY_BYTES = 5 * 1024 * 1024


class DriftGateService:
    """Transport-independent logic so tests need no sockets."""

    def __init__(self, registry_path: Union[str, Path] = "registry.json") -> None:
        self.registry_path = registry_path

    def health(self) -> dict[str, Any]:
        registry = ModelRegistry(self.registry_path)
        models = registry.list_models()
        return {
            "status": "ok",
            "models": len(models),
            "in_production": sum(1 for m in models if m.stage == "production"),
        }

    def models(self, name: Optional[str] = None,
               stage: Optional[str] = None) -> dict[str, Any]:
        registry = ModelRegistry(self.registry_path)
        return {"models": [m.to_dict() for m in registry.list_models(name, stage)]}

    def evaluate(self, payload: Mapping) -> dict[str, Any]:  # type: ignore[type-arg]
        reference = payload.get("reference")
        current = payload.get("current")
        if not isinstance(reference, dict) or not isinstance(current, dict):
            raise ValueError("payload needs 'reference' and 'current' objects")
        metrics = payload.get("metrics") or {}
        if not isinstance(metrics, dict):
            raise ValueError("'metrics' must be an object")
        drift = detect_drift(reference, current, DriftConfig(
            bins=int(payload.get("bins", 10))))
        gate = evaluate_gate(
            metrics,
            drift=drift,
            champion_metrics=payload.get("champion_metrics"),
            config=GateConfig(
                min_metrics=payload.get("min_metrics") or {},
                max_psi=float(payload.get("max_psi", 0.25)),
            ),
        )
        return build_evaluation_report(
            str(payload.get("model_name", "model")),
            str(payload.get("model_version", "0.0.0")),
            metrics,
            drift=drift,
            gate=gate,
        )


def make_handler(service: DriftGateService) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:  # keep test output clean
            pass

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            try:
                if parsed.path == "/health":
                    self._send(200, service.health())
                elif parsed.path == "/models":
                    query = parse_qs(parsed.query)
                    self._send(200, service.models(
                        name=query.get("name", [None])[0],
                        stage=query.get("stage", [None])[0],
                    ))
                else:
                    self._send(404, {"error": f"no route {parsed.path}"})
            except Exception as exc:  # surface as JSON, never a stack page
                self._send(400, {"error": str(exc)})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/evaluate":
                self._send(404, {"error": f"no route {parsed.path}"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY_BYTES:
                self._send(413, {"error": "request body too large"})
                return
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
                self._send(200, service.evaluate(payload))
            except (ValueError, TypeError) as exc:
                self._send(400, {"error": str(exc)})

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8080,
          registry_path: Union[str, Path] = "registry.json") -> None:
    server = ThreadingHTTPServer((host, port),
                                 make_handler(DriftGateService(registry_path)))
    print(f"listening on http://{host}:{port}")
    server.serve_forever()
