"""A small JSON-backed model registry with an audit trail.

One file, atomic replace on write, no database to run. That is the
right size for a single team promoting a handful of models; the
interface (register / get / list / promote) is what a database-backed
registry would keep if this ever outgrows a file.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from .drift import DriftReport
from .gate import GateConfig, GateDecision, evaluate_gate

STAGES = ("candidate", "staging", "production", "archived")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ModelVersion:
    name: str
    version: str
    metrics: dict[str, float]
    artifact_uri: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    tags: dict[str, str] = field(default_factory=dict)
    stage: str = "candidate"
    created_at: str = field(default_factory=_now)
    promoted_at: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ModelVersion":
        return cls(
            name=data["name"],
            version=data["version"],
            metrics=dict(data.get("metrics", {})),
            artifact_uri=data.get("artifact_uri", ""),
            params=dict(data.get("params", {})),
            tags=dict(data.get("tags", {})),
            stage=data.get("stage", "candidate"),
            created_at=data.get("created_at", _now()),
            promoted_at=data.get("promoted_at"),
        )


class RegistryError(Exception):
    pass


class ModelRegistry:
    def __init__(self, path: Union[str, Path]) -> None:
        self.path = Path(path)
        self._models: list[ModelVersion] = []
        self._audit: list[dict[str, Any]] = []
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._models = [ModelVersion.from_dict(m) for m in raw.get("models", [])]
            self._audit = list(raw.get("audit", []))

    # -- persistence ---------------------------------------------------
    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "models": [m.to_dict() for m in self._models],
            "audit": self._audit,
        }
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, sort_keys=True)
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def _record(self, action: str, model: ModelVersion, detail: str = "") -> None:
        self._audit.append({
            "at": _now(),
            "action": action,
            "model": model.name,
            "version": model.version,
            "detail": detail,
        })

    # -- queries ---------------------------------------------------------
    def get(self, name: str, version: str) -> ModelVersion:
        for model in self._models:
            if model.name == name and model.version == version:
                return model
        raise RegistryError(f"model {name!r} version {version!r} not found")

    def list_models(self, name: Optional[str] = None,
                    stage: Optional[str] = None) -> list[ModelVersion]:
        return [
            m for m in self._models
            if (name is None or m.name == name)
            and (stage is None or m.stage == stage)
        ]

    def champion(self, name: str) -> Optional[ModelVersion]:
        for model in self._models:
            if model.name == name and model.stage == "production":
                return model
        return None

    @property
    def audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit)

    # -- mutations -------------------------------------------------------
    def register(
        self,
        name: str,
        version: str,
        metrics: Mapping[str, float],
        artifact_uri: str = "",
        params: Optional[Mapping[str, Any]] = None,
        tags: Optional[Mapping[str, str]] = None,
    ) -> ModelVersion:
        if not name.strip():
            raise RegistryError("model name must not be empty")
        if not _VERSION_RE.match(version):
            raise RegistryError(f"version {version!r} must look like 1.2.3")
        if any(m.name == name and m.version == version for m in self._models):
            raise RegistryError(f"{name} {version} is already registered")
        clean_metrics = {}
        for key, value in metrics.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise RegistryError(f"metric {key!r} must be a number")
            clean_metrics[key] = float(value)
        model = ModelVersion(
            name=name,
            version=version,
            metrics=clean_metrics,
            artifact_uri=artifact_uri,
            params=dict(params or {}),
            tags=dict(tags or {}),
        )
        self._models.append(model)
        self._record("register", model)
        self._save()
        return model

    def promote(
        self,
        name: str,
        version: str,
        drift: Optional[Union[DriftReport, Mapping[str, Any]]] = None,
        config: Optional[GateConfig] = None,
    ) -> tuple[GateDecision, Optional[ModelVersion]]:
        """Run the gate; on success move the candidate to production.

        Returns (decision, promoted model or None). A failed gate changes
        nothing except the audit log, which records the rejection and why.
        """
        candidate = self.get(name, version)
        if candidate.stage == "production":
            raise RegistryError(f"{name} {version} is already in production")
        champion = self.champion(name)
        decision = evaluate_gate(
            candidate.metrics,
            drift=drift,
            champion_metrics=champion.metrics if champion else None,
            config=config,
        )
        if not decision.passed:
            reasons = "; ".join(c.detail for c in decision.failures)
            self._record("promote-rejected", candidate, reasons)
            self._save()
            return decision, None
        if champion is not None:
            champion.stage = "archived"
            self._record("archive", champion, f"replaced by {version}")
        candidate.stage = "production"
        candidate.promoted_at = _now()
        self._record("promote", candidate)
        self._save()
        return decision, candidate
