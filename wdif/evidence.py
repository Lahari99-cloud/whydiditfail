from __future__ import annotations

import hashlib
import json
import base64
from dataclasses import dataclass, field
from typing import Any

from wdif.models import SpanType, TraceSpan

EVIDENCE_SCHEMA_VERSION = "wdif.evidence.v2"
FINGERPRINT_VERSION = "wdif.operation-fingerprint.v1"

IDENTITY_ATTRIBUTE_KEYS = (
    "openinference.span.kind",
    "gen_ai.operation.name",
    "gen_ai.tool.name",
    "gen_ai.tool.type",
    "db.system",
    "db.namespace",
    "db.operation.name",
    "http.request.method",
    "http.route",
    "messaging.system",
    "messaging.destination.name",
    "messaging.operation.name",
    "rpc.service",
    "rpc.method",
    "span.kind",
)


@dataclass(frozen=True)
class AttributeEntry:
    key: str
    value: Any
    value_type: str
    source_index: int | None = None
    unknown_fields: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_otlp(cls, item: dict[str, Any], source_index: int | None = None) -> "AttributeEntry":
        known = {"key", "value"}
        value, value_type, unknown_value_fields = decode_any_value(item.get("value"))
        return cls(
            key=str(item.get("key", "")),
            value=value,
            value_type=value_type,
            source_index=source_index,
            unknown_fields={
                **_unknown_fields(item, known),
                "raw_value": item.get("value"),
                **({"value": unknown_value_fields} if unknown_value_fields else {}),
            },
        )

    @classmethod
    def from_mapping_item(
        cls,
        key: str,
        value: Any,
        source_index: int | None = None,
    ) -> "AttributeEntry":
        return cls(
            key=str(key),
            value=value,
            value_type=python_value_type(value),
            source_index=source_index,
        )

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "key": self.key,
                "value": self.value,
                "value_type": self.value_type,
                "source_index": self.source_index,
                "unknown_fields": self.unknown_fields,
            }
        )


@dataclass(frozen=True)
class ServiceIdentity:
    namespace: str | None = None
    name: str | None = None
    version: str | None = None
    instance_id: str | None = None

    @classmethod
    def from_attributes(cls, attributes: list[AttributeEntry]) -> "ServiceIdentity":
        mapping = attributes_to_mapping(attributes)
        return cls(
            namespace=_string_or_none(mapping.get("service.namespace")),
            name=_string_or_none(mapping.get("service.name")),
            version=_string_or_none(mapping.get("service.version")),
            instance_id=_string_or_none(mapping.get("service.instance.id")),
        )

    def logical_key(self) -> dict[str, Any]:
        return {
            "namespace": self.namespace,
            "name": self.name,
        }

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "namespace": self.namespace,
                "name": self.name,
                "version": self.version,
                "instance_id": self.instance_id,
            }
        )


@dataclass(frozen=True)
class ResourceEvidence:
    resource_id: str
    attributes: list[AttributeEntry] = field(default_factory=list)
    dropped_attributes_count: int = 0
    schema_url: str | None = None
    source_index: int | None = None
    unknown_fields: dict[str, Any] = field(default_factory=dict)

    @property
    def service_identity(self) -> ServiceIdentity:
        return ServiceIdentity.from_attributes(self.attributes)

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "resource_id": self.resource_id,
                "attributes": [item.to_dict() for item in self.attributes],
                "dropped_attributes_count": self.dropped_attributes_count,
                "schema_url": self.schema_url,
                "source_index": self.source_index,
                "service_identity": self.service_identity.to_dict(),
                "unknown_fields": self.unknown_fields,
            }
        )


@dataclass(frozen=True)
class InstrumentationScopeEvidence:
    scope_id: str
    name: str | None = None
    version: str | None = None
    attributes: list[AttributeEntry] = field(default_factory=list)
    dropped_attributes_count: int = 0
    schema_url: str | None = None
    source_index: int | None = None
    unknown_fields: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "scope_id": self.scope_id,
                "name": self.name,
                "version": self.version,
                "attributes": [item.to_dict() for item in self.attributes],
                "dropped_attributes_count": self.dropped_attributes_count,
                "schema_url": self.schema_url,
                "source_index": self.source_index,
                "unknown_fields": self.unknown_fields,
            }
        )


@dataclass(frozen=True)
class SpanEventEvidence:
    name: str
    time_unix_nano: int | None = None
    attributes: list[AttributeEntry] = field(default_factory=list)
    dropped_attributes_count: int = 0
    source_index: int | None = None
    unknown_fields: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "name": self.name,
                "time_unix_nano": self.time_unix_nano,
                "attributes": [item.to_dict() for item in self.attributes],
                "dropped_attributes_count": self.dropped_attributes_count,
                "source_index": self.source_index,
                "unknown_fields": self.unknown_fields,
            }
        )


@dataclass(frozen=True)
class SpanLinkEvidence:
    trace_id: str | None = None
    span_id: str | None = None
    trace_state: str | None = None
    attributes: list[AttributeEntry] = field(default_factory=list)
    dropped_attributes_count: int = 0
    flags: int | None = None
    source_index: int | None = None
    unknown_fields: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "trace_id": self.trace_id,
                "span_id": self.span_id,
                "trace_state": self.trace_state,
                "attributes": [item.to_dict() for item in self.attributes],
                "dropped_attributes_count": self.dropped_attributes_count,
                "flags": self.flags,
                "source_index": self.source_index,
                "unknown_fields": self.unknown_fields,
            }
        )


@dataclass(frozen=True)
class SpanStatusEvidence:
    code: str | int | None = None
    message: str | None = None
    unknown_fields: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(
            {
                "code": self.code,
                "message": self.message,
                "unknown_fields": self.unknown_fields,
            }
        )


@dataclass(frozen=True)
class OperationFingerprint:
    version: str
    digest: str
    material: dict[str, Any]
    ambiguity_key: str

    @property
    def value(self) -> str:
        return f"{self.version}:{self.digest}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "digest": self.digest,
            "value": self.value,
            "material": self.material,
            "ambiguity_key": self.ambiguity_key,
        }


@dataclass(frozen=True)
class SpanEvidence:
    trace_id: str | None
    span_id: str
    parent_span_id: str | None
    name: str
    kind: str | None = None
    start_time_unix_nano: int | None = None
    end_time_unix_nano: int | None = None
    trace_state: str | None = None
    trace_flags: int | None = None
    flags: int | None = None
    resource_id: str | None = None
    instrumentation_scope_id: str | None = None
    attributes: list[AttributeEntry] = field(default_factory=list)
    events: list[SpanEventEvidence] = field(default_factory=list)
    links: list[SpanLinkEvidence] = field(default_factory=list)
    status: SpanStatusEvidence | None = None
    dropped_attributes_count: int = 0
    dropped_events_count: int = 0
    dropped_links_count: int = 0
    source_index: int | None = None
    source_format: str | None = None
    legacy_time: dict[str, Any] = field(default_factory=dict)
    unknown_fields: dict[str, Any] = field(default_factory=dict)

    def operation_type(self) -> str:
        attributes = attributes_to_mapping(self.attributes)
        return str(
            attributes.get("openinference.span.kind")
            or attributes.get("gen_ai.operation.name")
            or self.kind
            or "unknown"
        ).lower()

    def fingerprint(self, service_identity: ServiceIdentity | None = None) -> OperationFingerprint:
        material = {
            "operation_type": self.operation_type(),
            "logical_service_identity": (service_identity or ServiceIdentity()).logical_key(),
            "span_name": normalize_name(self.name),
            "span_kind": self.kind,
            "identity_attributes": identity_attributes(self.attributes),
        }
        digest = _sha256(material)
        ambiguity_key = _sha256(
            {
                "operation_type": material["operation_type"],
                "span_name": material["span_name"],
                "identity_attributes": material["identity_attributes"],
            }
        )
        return OperationFingerprint(
            version=FINGERPRINT_VERSION,
            digest=digest,
            material=material,
            ambiguity_key=ambiguity_key,
        )

    def to_dict(
        self,
        service_identity: ServiceIdentity | None = None,
        equivalent_fingerprint_count: int = 1,
    ) -> dict[str, Any]:
        return _drop_none(
            {
                "trace_id": self.trace_id,
                "span_id": self.span_id,
                "parent_span_id": self.parent_span_id,
                "name": self.name,
                "kind": self.kind,
                "start_time_unix_nano": self.start_time_unix_nano,
                "end_time_unix_nano": self.end_time_unix_nano,
                "trace_state": self.trace_state,
                "trace_flags": self.trace_flags,
                "flags": self.flags,
                "resource_id": self.resource_id,
                "instrumentation_scope_id": self.instrumentation_scope_id,
                "attributes": [item.to_dict() for item in self.attributes],
                "events": [item.to_dict() for item in self.events],
                "links": [item.to_dict() for item in self.links],
                "status": self.status.to_dict() if self.status else None,
                "dropped_attributes_count": self.dropped_attributes_count,
                "dropped_events_count": self.dropped_events_count,
                "dropped_links_count": self.dropped_links_count,
                "source_index": self.source_index,
                "source_format": self.source_format,
                "legacy_time": self.legacy_time,
                "operation_fingerprint": self.fingerprint(service_identity).to_dict(),
                "fingerprint_ambiguity": {
                    "ambiguous": equivalent_fingerprint_count > 1,
                    "equivalent_count": equivalent_fingerprint_count,
                },
                "unknown_fields": self.unknown_fields,
            }
        )


@dataclass(frozen=True)
class EvidenceBundle:
    schema_version: str = EVIDENCE_SCHEMA_VERSION
    source_format: str = "unknown"
    resources: list[ResourceEvidence] = field(default_factory=list)
    instrumentation_scopes: list[InstrumentationScopeEvidence] = field(default_factory=list)
    spans: list[SpanEvidence] = field(default_factory=list)
    ingestion_provenance: dict[str, Any] = field(default_factory=dict)
    normalization_manifest: dict[str, Any] = field(default_factory=dict)
    unknown_fields: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: Any, source_format: str | None = None) -> "EvidenceBundle":
        if isinstance(payload, list):
            return cls.from_openinference_spans(payload, source_format=source_format or "openinference-json")
        if not isinstance(payload, dict):
            raise ValueError("Evidence payload must be a JSON object or array.")
        if "resourceSpans" in payload:
            return cls.from_otlp_json(payload)
        if "spans" in payload and isinstance(payload["spans"], list):
            return cls.from_openinference_spans(
                payload["spans"],
                source_format=source_format or "openinference-json",
                container_unknown_fields=_unknown_fields(payload, {"spans"}),
            )
        return cls.from_openinference_spans([payload], source_format=source_format or "openinference-json")

    @classmethod
    def from_canonical_json(cls, payload: str | bytes) -> "EvidenceBundle":
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8")
        return cls.from_canonical_dict(json.loads(payload))

    @classmethod
    def from_canonical_dict(cls, data: dict[str, Any]) -> "EvidenceBundle":
        resources = [
            ResourceEvidence(
                resource_id=str(item["resource_id"]),
                attributes=[attribute_from_canonical(value) for value in item.get("attributes", [])],
                dropped_attributes_count=int(item.get("dropped_attributes_count", 0)),
                schema_url=item.get("schema_url"),
                source_index=item.get("source_index"),
                unknown_fields=dict(item.get("unknown_fields", {})),
            )
            for item in data.get("resources", [])
        ]
        scopes = [
            InstrumentationScopeEvidence(
                scope_id=str(item["scope_id"]),
                name=item.get("name"),
                version=item.get("version"),
                attributes=[attribute_from_canonical(value) for value in item.get("attributes", [])],
                dropped_attributes_count=int(item.get("dropped_attributes_count", 0)),
                schema_url=item.get("schema_url"),
                source_index=item.get("source_index"),
                unknown_fields=dict(item.get("unknown_fields", {})),
            )
            for item in data.get("instrumentation_scopes", [])
        ]
        spans = [span_from_canonical(item) for item in data.get("spans", [])]
        return cls(
            schema_version=str(data.get("schema_version", EVIDENCE_SCHEMA_VERSION)),
            source_format=str(data.get("source_format", "unknown")),
            resources=resources,
            instrumentation_scopes=scopes,
            spans=spans,
            ingestion_provenance=dict(data.get("ingestion_provenance", {})),
            normalization_manifest=dict(data.get("normalization_manifest", {})),
            unknown_fields=dict(data.get("unknown_fields", {})),
        )

    @classmethod
    def from_otlp_json(cls, payload: dict[str, Any]) -> "EvidenceBundle":
        resources: list[ResourceEvidence] = []
        scopes: list[InstrumentationScopeEvidence] = []
        spans: list[SpanEvidence] = []
        known_top = {"resourceSpans"}
        for resource_index, resource_span in enumerate(payload.get("resourceSpans", [])):
            resource = resource_span.get("resource") or {}
            resource_id = f"resource:{resource_index}"
            resources.append(
                ResourceEvidence(
                    resource_id=resource_id,
                    attributes=attributes_from_otlp(resource.get("attributes", [])),
                    dropped_attributes_count=int(resource.get("droppedAttributesCount", 0) or 0),
                    schema_url=resource_span.get("schemaUrl") or resource.get("schemaUrl"),
                    source_index=resource_index,
                    unknown_fields={
                        "resource_span": _unknown_fields(resource_span, {"resource", "scopeSpans", "schemaUrl"}),
                        "resource": _unknown_fields(resource, {"attributes", "droppedAttributesCount", "schemaUrl"}),
                    },
                )
            )
            for scope_index, scope_span in enumerate(resource_span.get("scopeSpans", [])):
                scope = scope_span.get("scope") or {}
                scope_id = f"resource:{resource_index}/scope:{scope_index}"
                scopes.append(
                    InstrumentationScopeEvidence(
                        scope_id=scope_id,
                        name=_string_or_none(scope.get("name")),
                        version=_string_or_none(scope.get("version")),
                        attributes=attributes_from_otlp(scope.get("attributes", [])),
                        dropped_attributes_count=int(scope.get("droppedAttributesCount", 0) or 0),
                        schema_url=scope_span.get("schemaUrl") or scope.get("schemaUrl"),
                        source_index=scope_index,
                        unknown_fields={
                            "scope_span": _unknown_fields(scope_span, {"scope", "spans", "schemaUrl"}),
                            "scope": _unknown_fields(
                                scope,
                                {"name", "version", "attributes", "droppedAttributesCount", "schemaUrl"},
                            ),
                        },
                    )
                )
                for span_index, raw_span in enumerate(scope_span.get("spans", [])):
                    spans.append(
                        span_from_otlp_json(
                            raw_span,
                            resource_id=resource_id,
                            scope_id=scope_id,
                            source_index=span_index,
                        )
                    )
        return cls(
            source_format="otlp-json",
            resources=resources,
            instrumentation_scopes=scopes,
            spans=spans,
            normalization_manifest=normalization_manifest("otlp-json"),
            unknown_fields=_unknown_fields(payload, known_top),
        )

    @classmethod
    def from_openinference_spans(
        cls,
        raw_spans: list[dict[str, Any]],
        source_format: str = "openinference-json",
        container_unknown_fields: dict[str, Any] | None = None,
    ) -> "EvidenceBundle":
        resources_by_id: dict[str, ResourceEvidence] = {}
        scopes_by_id: dict[str, InstrumentationScopeEvidence] = {}
        spans: list[SpanEvidence] = []
        for index, raw in enumerate(raw_spans):
            if not isinstance(raw, dict):
                continue
            resource = resource_from_openinference(raw, index)
            scope = scope_from_openinference(raw, resource.resource_id, index)
            resources_by_id.setdefault(resource.resource_id, resource)
            scopes_by_id.setdefault(scope.scope_id, scope)
            spans.append(
                span_from_openinference(
                    raw,
                    source_index=index,
                    resource_id=resource.resource_id,
                    scope_id=scope.scope_id,
                )
            )
        return cls(
            source_format=source_format,
            resources=list(resources_by_id.values()),
            instrumentation_scopes=list(scopes_by_id.values()),
            spans=spans,
            normalization_manifest=normalization_manifest(source_format),
            unknown_fields=container_unknown_fields or {},
        )

    @classmethod
    def from_trace_roots(cls, roots: list[TraceSpan]) -> "EvidenceBundle":
        resource = ResourceEvidence(resource_id="resource:legacy")
        scope = InstrumentationScopeEvidence(scope_id="resource:legacy/scope:legacy")
        spans = [
            span_from_trace_span(span, index)
            for index, span in enumerate(_walk_roots(roots))
        ]
        return cls(
            source_format="legacy-tracespan-v1",
            resources=[resource],
            instrumentation_scopes=[scope],
            spans=spans,
            normalization_manifest=normalization_manifest("legacy-tracespan-v1"),
            unknown_fields={"legacy_loss": ["resource", "instrumentation_scope", "events", "links", "trace_state"]},
        )

    @classmethod
    def from_otlp_protobuf(cls, payload: bytes) -> "EvidenceBundle":
        try:
            from google.protobuf.json_format import MessageToDict
            from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
                ExportTraceServiceRequest,
            )
        except ImportError as exc:
            raise RuntimeError("opentelemetry-proto and protobuf are required for OTLP protobuf ingestion.") from exc

        request = ExportTraceServiceRequest()
        request.ParseFromString(payload)
        as_dict = MessageToDict(
            request,
            preserving_proto_field_name=False,
            always_print_fields_with_no_presence=False,
        )
        bundle = cls.from_otlp_json(as_dict)
        return cls(
            source_format="otlp-protobuf",
            resources=bundle.resources,
            instrumentation_scopes=bundle.instrumentation_scopes,
            spans=bundle.spans,
            ingestion_provenance={
                "protobuf_message": "ExportTraceServiceRequest",
                "source_payload_base64": base64.b64encode(payload).decode("ascii"),
                "source_payload_sha256": hashlib.sha256(payload).hexdigest(),
            },
            normalization_manifest=normalization_manifest("otlp-protobuf"),
            unknown_fields=bundle.unknown_fields,
        )

    def canonical_dict(self) -> dict[str, Any]:
        resources_by_id = {resource.resource_id: resource for resource in self.resources}
        fingerprints = {
            id(span): span.fingerprint(
                resources_by_id[span.resource_id].service_identity
                if span.resource_id in resources_by_id
                else None
            )
            for span in self.spans
        }
        fingerprint_counts: dict[str, int] = {}
        for fingerprint in fingerprints.values():
            fingerprint_counts[fingerprint.value] = fingerprint_counts.get(fingerprint.value, 0) + 1
        return {
            "schema_version": self.schema_version,
            "source_format": self.source_format,
            "resources": [
                item.to_dict()
                for item in sorted(self.resources, key=lambda resource: resource.resource_id)
            ],
            "instrumentation_scopes": [
                item.to_dict()
                for item in sorted(self.instrumentation_scopes, key=lambda scope: scope.scope_id)
            ],
            "spans": [
                span.to_dict(
                    resources_by_id[span.resource_id].service_identity
                    if span.resource_id in resources_by_id
                    else None,
                    equivalent_fingerprint_count=fingerprint_counts[fingerprints[id(span)].value],
                )
                for span in sorted(self.spans, key=lambda item: (item.trace_id or "", item.span_id))
            ],
            "ingestion_provenance": self.ingestion_provenance,
            "normalization_manifest": self.normalization_manifest,
            "unknown_fields": self.unknown_fields,
        }

    def canonical_json(self) -> str:
        return canonical_json(self.canonical_dict())

    def canonical_bytes(self) -> bytes:
        return self.canonical_json().encode("utf-8")

    def evidence_hash(self) -> str:
        return _sha256(self.canonical_dict())

    def to_otlp_protobuf(self) -> bytes:
        encoded = self.ingestion_provenance.get("source_payload_base64")
        if self.source_format != "otlp-protobuf" or not isinstance(encoded, str):
            raise ValueError("The bundle does not contain an original OTLP protobuf payload.")
        return base64.b64decode(encoded)

    def to_trace_roots(self) -> list[TraceSpan]:
        span_map: dict[str, TraceSpan] = {}
        roots: list[TraceSpan] = []
        for evidence in self.spans:
            attributes = attributes_to_mapping(evidence.attributes)
            span = TraceSpan(
                span_id=evidence.span_id,
                trace_id=evidence.trace_id,
                parent_id=evidence.parent_span_id,
                name=evidence.name,
                span_type=_legacy_span_type(evidence),
                start_time_ms=_legacy_time_ms(evidence, "start"),
                end_time_ms=_legacy_time_ms(evidence, "end"),
                input_data=dict(
                    evidence.unknown_fields.get("input_data")
                    or _mapping_from_attribute(attributes, "input")
                ),
                output_data=dict(
                    evidence.unknown_fields.get("output_data")
                    or _mapping_from_attribute(attributes, "output")
                ),
                attributes=attributes,
            )
            span_map[span.span_id] = span
        for span in span_map.values():
            if span.parent_id and span.parent_id in span_map:
                span_map[span.parent_id].children.append(span)
            else:
                roots.append(span)
        for span in span_map.values():
            span.children.sort(key=lambda child: (child.start_time_ms, child.name, child.span_id))
        return sorted(roots, key=lambda span: (span.start_time_ms, span.name, span.span_id))


def span_from_otlp_json(
    raw: dict[str, Any],
    resource_id: str,
    scope_id: str,
    source_index: int | None = None,
) -> SpanEvidence:
    known = {
        "traceId",
        "spanId",
        "parentSpanId",
        "traceState",
        "name",
        "kind",
        "startTimeUnixNano",
        "endTimeUnixNano",
        "attributes",
        "events",
        "links",
        "status",
        "droppedAttributesCount",
        "droppedEventsCount",
        "droppedLinksCount",
        "flags",
    }
    flags = _int_or_none(raw.get("flags"))
    return SpanEvidence(
        trace_id=_string_or_none(raw.get("traceId")),
        span_id=str(raw.get("spanId", "")),
        parent_span_id=_string_or_none(raw.get("parentSpanId")),
        name=str(raw.get("name", "")),
        kind=_string_or_none(raw.get("kind")),
        start_time_unix_nano=_int_or_none(raw.get("startTimeUnixNano")),
        end_time_unix_nano=_int_or_none(raw.get("endTimeUnixNano")),
        trace_state=_string_or_none(raw.get("traceState")),
        trace_flags=(flags & 0xFF) if flags is not None else None,
        flags=flags,
        resource_id=resource_id,
        instrumentation_scope_id=scope_id,
        attributes=attributes_from_otlp(raw.get("attributes", [])),
        events=[
            event_from_otlp(event, index)
            for index, event in enumerate(raw.get("events", []))
            if isinstance(event, dict)
        ],
        links=[
            link_from_otlp(link, index)
            for index, link in enumerate(raw.get("links", []))
            if isinstance(link, dict)
        ],
        status=status_from_otlp(raw.get("status")),
        dropped_attributes_count=int(raw.get("droppedAttributesCount", 0) or 0),
        dropped_events_count=int(raw.get("droppedEventsCount", 0) or 0),
        dropped_links_count=int(raw.get("droppedLinksCount", 0) or 0),
        source_index=source_index,
        source_format="otlp-json",
        unknown_fields=_unknown_fields(raw, known),
    )


def span_from_canonical(raw: dict[str, Any]) -> SpanEvidence:
    status = raw.get("status")
    return SpanEvidence(
        trace_id=raw.get("trace_id"),
        span_id=str(raw.get("span_id", "")),
        parent_span_id=raw.get("parent_span_id"),
        name=str(raw.get("name", "")),
        kind=raw.get("kind"),
        start_time_unix_nano=raw.get("start_time_unix_nano"),
        end_time_unix_nano=raw.get("end_time_unix_nano"),
        trace_state=raw.get("trace_state"),
        trace_flags=raw.get("trace_flags"),
        flags=raw.get("flags"),
        resource_id=raw.get("resource_id"),
        instrumentation_scope_id=raw.get("instrumentation_scope_id"),
        attributes=[attribute_from_canonical(item) for item in raw.get("attributes", [])],
        events=[
            SpanEventEvidence(
                name=str(item.get("name", "")),
                time_unix_nano=item.get("time_unix_nano"),
                attributes=[attribute_from_canonical(value) for value in item.get("attributes", [])],
                dropped_attributes_count=int(item.get("dropped_attributes_count", 0)),
                source_index=item.get("source_index"),
                unknown_fields=dict(item.get("unknown_fields", {})),
            )
            for item in raw.get("events", [])
        ],
        links=[
            SpanLinkEvidence(
                trace_id=item.get("trace_id"),
                span_id=item.get("span_id"),
                trace_state=item.get("trace_state"),
                attributes=[attribute_from_canonical(value) for value in item.get("attributes", [])],
                dropped_attributes_count=int(item.get("dropped_attributes_count", 0)),
                flags=item.get("flags"),
                source_index=item.get("source_index"),
                unknown_fields=dict(item.get("unknown_fields", {})),
            )
            for item in raw.get("links", [])
        ],
        status=(
            SpanStatusEvidence(
                code=status.get("code"),
                message=status.get("message"),
                unknown_fields=dict(status.get("unknown_fields", {})),
            )
            if isinstance(status, dict)
            else None
        ),
        dropped_attributes_count=int(raw.get("dropped_attributes_count", 0)),
        dropped_events_count=int(raw.get("dropped_events_count", 0)),
        dropped_links_count=int(raw.get("dropped_links_count", 0)),
        source_index=raw.get("source_index"),
        source_format=raw.get("source_format"),
        legacy_time=dict(raw.get("legacy_time", {})),
        unknown_fields=dict(raw.get("unknown_fields", {})),
    )


def span_from_openinference(
    raw: dict[str, Any],
    source_index: int,
    resource_id: str,
    scope_id: str,
) -> SpanEvidence:
    known = {
        "trace_id",
        "traceId",
        "traceID",
        "span_id",
        "spanId",
        "id",
        "parent_id",
        "parent_span_id",
        "parentSpanId",
        "name",
        "kind",
        "attributes",
        "input",
        "inputs",
        "output",
        "outputs",
        "startTimeUnixNano",
        "endTimeUnixNano",
        "start_time_unix_nano",
        "end_time_unix_nano",
        "start_time_ms",
        "end_time_ms",
        "start_time",
        "end_time",
        "events",
        "links",
        "status",
        "traceState",
        "trace_state",
        "traceFlags",
        "trace_flags",
        "flags",
        "droppedAttributesCount",
        "droppedEventsCount",
        "droppedLinksCount",
        "resource",
        "resource_attributes",
        "instrumentation_scope",
        "scope",
        "schemaUrl",
    }
    attributes = attributes_from_mapping(raw.get("attributes", {}))
    for key, value in (raw.get("input") or raw.get("inputs") or {}).items():
        attributes.append(AttributeEntry.from_mapping_item(f"wdif.input.{key}", value))
    for key, value in (raw.get("output") or raw.get("outputs") or {}).items():
        attributes.append(AttributeEntry.from_mapping_item(f"wdif.output.{key}", value))
    legacy_time: dict[str, Any] = {}
    start_ns = _int_or_none(raw.get("startTimeUnixNano") or raw.get("start_time_unix_nano"))
    end_ns = _int_or_none(raw.get("endTimeUnixNano") or raw.get("end_time_unix_nano"))
    if start_ns is None and any(key in raw for key in ("start_time_ms", "start_time")):
        legacy_time["start_time_ms"] = raw.get("start_time_ms", raw.get("start_time"))
    if end_ns is None and any(key in raw for key in ("end_time_ms", "end_time")):
        legacy_time["end_time_ms"] = raw.get("end_time_ms", raw.get("end_time"))
    flags = _int_or_none(raw.get("flags"))
    explicit_trace_flags = _int_or_none(raw.get("traceFlags") or raw.get("trace_flags"))
    return SpanEvidence(
        trace_id=_first_string(raw, "trace_id", "traceId", "traceID"),
        span_id=str(_first_present(raw, "span_id", "spanId", "id") or ""),
        parent_span_id=_first_string(raw, "parent_id", "parent_span_id", "parentSpanId"),
        name=str(raw.get("name", "unnamed_span")),
        kind=_string_or_none(raw.get("kind")),
        start_time_unix_nano=start_ns,
        end_time_unix_nano=end_ns,
        trace_state=_first_string(raw, "traceState", "trace_state"),
        trace_flags=explicit_trace_flags if explicit_trace_flags is not None else ((flags & 0xFF) if flags is not None else None),
        flags=flags,
        resource_id=resource_id,
        instrumentation_scope_id=scope_id,
        attributes=attributes,
        events=[
            event_from_mapping(event, index)
            for index, event in enumerate(raw.get("events", []))
            if isinstance(event, dict)
        ],
        links=[
            link_from_mapping(link, index)
            for index, link in enumerate(raw.get("links", []))
            if isinstance(link, dict)
        ],
        status=status_from_mapping(raw.get("status")),
        dropped_attributes_count=int(raw.get("droppedAttributesCount", 0) or 0),
        dropped_events_count=int(raw.get("droppedEventsCount", 0) or 0),
        dropped_links_count=int(raw.get("droppedLinksCount", 0) or 0),
        source_index=source_index,
        source_format="openinference-json",
        legacy_time=legacy_time,
        unknown_fields=_unknown_fields(raw, known),
    )


def resource_from_openinference(raw: dict[str, Any], source_index: int) -> ResourceEvidence:
    resource_raw = raw.get("resource")
    if not isinstance(resource_raw, dict):
        resource_raw = {}
    raw_attributes = resource_raw.get("attributes", raw.get("resource_attributes", {}))
    attributes = attributes_from_otlp(raw_attributes)
    identity_material = [attribute.to_dict() for attribute in attributes]
    resource_id = f"resource:{_sha256(identity_material)[:16]}" if attributes else "resource:0"
    return ResourceEvidence(
        resource_id=resource_id,
        attributes=attributes,
        dropped_attributes_count=int(resource_raw.get("droppedAttributesCount", 0) or 0),
        schema_url=resource_raw.get("schemaUrl") or raw.get("schemaUrl"),
        source_index=source_index,
        unknown_fields=_unknown_fields(
            resource_raw,
            {"attributes", "droppedAttributesCount", "schemaUrl"},
        ),
    )


def scope_from_openinference(
    raw: dict[str, Any],
    resource_id: str,
    source_index: int,
) -> InstrumentationScopeEvidence:
    scope_raw = raw.get("instrumentation_scope")
    if not isinstance(scope_raw, dict):
        scope_raw = raw.get("scope")
    if not isinstance(scope_raw, dict):
        scope_raw = {}
    attributes = attributes_from_otlp(scope_raw.get("attributes", []))
    scope_material = {
        "name": scope_raw.get("name"),
        "version": scope_raw.get("version"),
        "attributes": [attribute.to_dict() for attribute in attributes],
    }
    has_scope = any(value for value in scope_material.values())
    suffix = _sha256(scope_material)[:16] if has_scope else "0"
    return InstrumentationScopeEvidence(
        scope_id=f"{resource_id}/scope:{suffix}",
        name=_string_or_none(scope_raw.get("name")),
        version=_string_or_none(scope_raw.get("version")),
        attributes=attributes,
        dropped_attributes_count=int(scope_raw.get("droppedAttributesCount", 0) or 0),
        schema_url=scope_raw.get("schemaUrl"),
        source_index=source_index,
        unknown_fields=_unknown_fields(
            scope_raw,
            {"name", "version", "attributes", "droppedAttributesCount", "schemaUrl"},
        ),
    )


def span_from_trace_span(span: TraceSpan, source_index: int) -> SpanEvidence:
    attributes = attributes_from_mapping(span.attributes)
    return SpanEvidence(
        trace_id=span.trace_id,
        span_id=span.span_id,
        parent_span_id=span.parent_id,
        name=span.name,
        kind=span.span_type.value,
        resource_id="resource:legacy",
        instrumentation_scope_id="resource:legacy/scope:legacy",
        attributes=attributes,
        source_index=source_index,
        source_format="legacy-tracespan-v1",
        legacy_time={
            "start_time_ms": span.start_time_ms,
            "end_time_ms": span.end_time_ms,
            "precision": "milliseconds",
            "note": "Legacy v1 TraceSpan did not preserve nanosecond timestamps.",
        },
        unknown_fields={
            "input_data": span.input_data,
            "output_data": span.output_data,
            "legacy_span_type": span.span_type.value,
        },
    )


def attributes_from_otlp(attributes: Any) -> list[AttributeEntry]:
    if isinstance(attributes, dict):
        return attributes_from_mapping(attributes)
    if not isinstance(attributes, list):
        return []
    return [
        AttributeEntry.from_otlp(item, index)
        for index, item in enumerate(attributes)
        if isinstance(item, dict)
    ]


def attribute_from_canonical(raw: dict[str, Any]) -> AttributeEntry:
    return AttributeEntry(
        key=str(raw.get("key", "")),
        value=raw.get("value"),
        value_type=str(raw.get("value_type", "unknown")),
        source_index=raw.get("source_index"),
        unknown_fields=dict(raw.get("unknown_fields", {})),
    )


def attributes_from_mapping(attributes: Any) -> list[AttributeEntry]:
    if not isinstance(attributes, dict):
        return []
    return [
        AttributeEntry.from_mapping_item(key, value, index)
        for index, (key, value) in enumerate(attributes.items())
    ]


def event_from_otlp(raw: dict[str, Any], source_index: int) -> SpanEventEvidence:
    known = {"timeUnixNano", "name", "attributes", "droppedAttributesCount"}
    return SpanEventEvidence(
        name=str(raw.get("name", "")),
        time_unix_nano=_int_or_none(raw.get("timeUnixNano")),
        attributes=attributes_from_otlp(raw.get("attributes", [])),
        dropped_attributes_count=int(raw.get("droppedAttributesCount", 0) or 0),
        source_index=source_index,
        unknown_fields=_unknown_fields(raw, known),
    )


def event_from_mapping(raw: dict[str, Any], source_index: int) -> SpanEventEvidence:
    known = {"timeUnixNano", "time_unix_nano", "name", "attributes", "droppedAttributesCount"}
    return SpanEventEvidence(
        name=str(raw.get("name", "")),
        time_unix_nano=_int_or_none(raw.get("timeUnixNano") or raw.get("time_unix_nano")),
        attributes=attributes_from_otlp(raw.get("attributes", [])),
        dropped_attributes_count=int(raw.get("droppedAttributesCount", 0) or 0),
        source_index=source_index,
        unknown_fields=_unknown_fields(raw, known),
    )


def link_from_otlp(raw: dict[str, Any], source_index: int) -> SpanLinkEvidence:
    known = {"traceId", "spanId", "traceState", "attributes", "droppedAttributesCount", "flags"}
    return SpanLinkEvidence(
        trace_id=_string_or_none(raw.get("traceId")),
        span_id=_string_or_none(raw.get("spanId")),
        trace_state=_string_or_none(raw.get("traceState")),
        attributes=attributes_from_otlp(raw.get("attributes", [])),
        dropped_attributes_count=int(raw.get("droppedAttributesCount", 0) or 0),
        flags=_int_or_none(raw.get("flags")),
        source_index=source_index,
        unknown_fields=_unknown_fields(raw, known),
    )


def link_from_mapping(raw: dict[str, Any], source_index: int) -> SpanLinkEvidence:
    known = {"traceId", "trace_id", "spanId", "span_id", "traceState", "trace_state", "attributes", "droppedAttributesCount", "flags"}
    return SpanLinkEvidence(
        trace_id=_first_string(raw, "traceId", "trace_id"),
        span_id=_first_string(raw, "spanId", "span_id"),
        trace_state=_first_string(raw, "traceState", "trace_state"),
        attributes=attributes_from_otlp(raw.get("attributes", [])),
        dropped_attributes_count=int(raw.get("droppedAttributesCount", 0) or 0),
        flags=_int_or_none(raw.get("flags")),
        source_index=source_index,
        unknown_fields=_unknown_fields(raw, known),
    )


def status_from_otlp(raw: Any) -> SpanStatusEvidence | None:
    if not isinstance(raw, dict):
        return None
    return SpanStatusEvidence(
        code=raw.get("code"),
        message=_string_or_none(raw.get("message")),
        unknown_fields=_unknown_fields(raw, {"code", "message"}),
    )


def status_from_mapping(raw: Any) -> SpanStatusEvidence | None:
    if isinstance(raw, str):
        return SpanStatusEvidence(code=raw)
    return status_from_otlp(raw)


def decode_any_value(value: Any) -> tuple[Any, str, dict[str, Any]]:
    if not isinstance(value, dict):
        return value, python_value_type(value), {}
    known = {
        "stringValue",
        "boolValue",
        "intValue",
        "doubleValue",
        "arrayValue",
        "kvlistValue",
        "bytesValue",
    }
    if "stringValue" in value:
        return value["stringValue"], "string", _unknown_fields(value, known)
    if "boolValue" in value:
        return value["boolValue"], "bool", _unknown_fields(value, known)
    if "intValue" in value:
        return int(value["intValue"]), "int", _unknown_fields(value, known)
    if "doubleValue" in value:
        return float(value["doubleValue"]), "double", _unknown_fields(value, known)
    if "bytesValue" in value:
        return value["bytesValue"], "bytes", _unknown_fields(value, known)
    if "arrayValue" in value:
        values = value["arrayValue"].get("values", [])
        decoded = [decode_any_value(item)[0] for item in values]
        return decoded, "array", _unknown_fields(value, known)
    if "kvlistValue" in value:
        values = value["kvlistValue"].get("values", [])
        decoded = {
            str(item.get("key", "")): decode_any_value(item.get("value"))[0]
            for item in values
            if isinstance(item, dict)
        }
        return decoded, "kvlist", _unknown_fields(value, known)
    return value, "unknown", dict(value)


def python_value_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "double"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "kvlist"
    return type(value).__name__


def attributes_to_mapping(attributes: list[AttributeEntry]) -> dict[str, Any]:
    return {attribute.key: attribute.value for attribute in attributes}


def identity_attributes(attributes: list[AttributeEntry]) -> dict[str, Any]:
    mapping = attributes_to_mapping(attributes)
    return {
        key: mapping[key]
        for key in IDENTITY_ATTRIBUTE_KEYS
        if key in mapping
    }


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def normalization_manifest(source_format: str) -> dict[str, Any]:
    return {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "source_format": source_format,
        "timestamp_policy": "preserve_nanoseconds_only",
        "identity_policy": FINGERPRINT_VERSION,
        "missing_evidence_policy": "preserve_as_absent_do_not_infer",
    }


def normalize_name(name: str) -> str:
    return " ".join(str(name).strip().split())


def _legacy_span_type(evidence: SpanEvidence) -> SpanType:
    span_kind = evidence.operation_type().upper()
    if span_kind in SpanType.__members__:
        return SpanType[span_kind]
    return SpanType.UNKNOWN


def _legacy_time_ms(evidence: SpanEvidence, edge: str) -> int:
    ns_value = evidence.start_time_unix_nano if edge == "start" else evidence.end_time_unix_nano
    if ns_value is not None:
        return ns_value // 1_000_000
    legacy_key = f"{edge}_time_ms"
    if legacy_key in evidence.legacy_time:
        return int(evidence.legacy_time[legacy_key] or 0)
    return 0


def _mapping_from_attribute(attributes: dict[str, Any], prefix: str) -> dict[str, Any]:
    marker = f"wdif.{prefix}."
    return {key.removeprefix(marker): value for key, value in attributes.items() if key.startswith(marker)}


def _walk_roots(roots: list[TraceSpan]) -> list[TraceSpan]:
    spans: list[TraceSpan] = []
    for root in roots:
        spans.extend(root.walk())
    return spans


def _unknown_fields(raw: dict[str, Any], known: set[str]) -> dict[str, Any]:
    return {key: value for key, value in raw.items() if key not in known}


def _drop_none(data: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in data.items()
        if value is not None and value != {} and value != []
    }


def _sha256(data: Any) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def _int_or_none(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _string_or_none(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value)


def _first_present(raw: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in raw and raw[key] not in (None, ""):
            return raw[key]
    return None


def _first_string(raw: dict[str, Any], *keys: str) -> str | None:
    return _string_or_none(_first_present(raw, *keys))
