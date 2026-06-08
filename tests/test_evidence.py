from __future__ import annotations

import json
import uuid

from hypothesis import given, strategies as st
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)

from wdif.evidence import (
    EVIDENCE_SCHEMA_VERSION,
    FINGERPRINT_VERSION,
    EvidenceBundle,
)
from wdif.models import SpanType, TraceSpan


def full_otlp_payload() -> dict:
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.namespace", "value": {"stringValue": "ai"}},
                        {"key": "service.name", "value": {"stringValue": "planner"}},
                        {"key": "service.version", "value": {"stringValue": "2.1.0"}},
                        {"key": "service.instance.id", "value": {"stringValue": "pod-7"}},
                    ],
                    "droppedAttributesCount": 2,
                    "resourceVendorField": {"kept": True},
                },
                "schemaUrl": "https://opentelemetry.io/schemas/1.30.0",
                "resourceSpanVendorField": "preserved",
                "scopeSpans": [
                    {
                        "scope": {
                            "name": "openinference.instrumentation",
                            "version": "1.2.3",
                            "attributes": [
                                {"key": "scope.mode", "value": {"stringValue": "test"}}
                            ],
                            "droppedAttributesCount": 1,
                            "scopeVendorField": 7,
                        },
                        "schemaUrl": "https://example.test/scope-schema",
                        "scopeSpanVendorField": ["preserved"],
                        "spans": [
                            {
                                "traceId": "00112233445566778899aabbccddeeff",
                                "spanId": "0011223344556677",
                                "parentSpanId": "ffeeddccbbaa9988",
                                "traceState": "vendor=value",
                                "flags": 257,
                                "name": "execute_tool Search",
                                "kind": "SPAN_KIND_INTERNAL",
                                "startTimeUnixNano": "1710000000000000001",
                                "endTimeUnixNano": "1710000000000000999",
                                "attributes": [
                                    {
                                        "key": "gen_ai.operation.name",
                                        "value": {"stringValue": "execute_tool"},
                                    },
                                    {
                                        "key": "gen_ai.tool.name",
                                        "value": {"stringValue": "Search"},
                                    },
                                    {
                                        "key": "custom.structured",
                                        "value": {
                                            "kvlistValue": {
                                                "values": [
                                                    {
                                                        "key": "attempt",
                                                        "value": {"intValue": "2"},
                                                    }
                                                ]
                                            }
                                        },
                                    },
                                ],
                                "events": [
                                    {
                                        "timeUnixNano": "1710000000000000500",
                                        "name": "exception",
                                        "attributes": [
                                            {
                                                "key": "exception.type",
                                                "value": {"stringValue": "TimeoutError"},
                                            }
                                        ],
                                        "droppedAttributesCount": 3,
                                        "eventVendorField": "kept",
                                    }
                                ],
                                "links": [
                                    {
                                        "traceId": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                                        "spanId": "bbbbbbbbbbbbbbbb",
                                        "traceState": "linked=value",
                                        "flags": 1,
                                        "attributes": [
                                            {
                                                "key": "link.kind",
                                                "value": {"stringValue": "retry_of"},
                                            }
                                        ],
                                        "droppedAttributesCount": 4,
                                        "linkVendorField": "kept",
                                    }
                                ],
                                "status": {
                                    "code": "STATUS_CODE_ERROR",
                                    "message": "timeout",
                                    "statusVendorField": "kept",
                                },
                                "droppedAttributesCount": 5,
                                "droppedEventsCount": 6,
                                "droppedLinksCount": 7,
                                "spanVendorField": {"opaque": "preserved"},
                            }
                        ],
                    }
                ],
            }
        ],
        "topLevelVendorField": {"preserved": True},
    }


def test_otlp_evidence_preserves_resource_scope_event_link_status_and_unknowns():
    bundle = EvidenceBundle.from_otlp_json(full_otlp_payload())

    assert bundle.schema_version == EVIDENCE_SCHEMA_VERSION
    assert bundle.resources[0].service_identity.name == "planner"
    assert bundle.resources[0].dropped_attributes_count == 2
    assert bundle.resources[0].unknown_fields["resource"]["resourceVendorField"] == {
        "kept": True
    }
    assert bundle.instrumentation_scopes[0].name == "openinference.instrumentation"
    assert bundle.instrumentation_scopes[0].unknown_fields["scope"]["scopeVendorField"] == 7

    span = bundle.spans[0]
    assert span.start_time_unix_nano == 1710000000000000001
    assert span.end_time_unix_nano == 1710000000000000999
    assert span.trace_state == "vendor=value"
    assert span.flags == 257
    assert span.trace_flags == 1
    assert span.events[0].time_unix_nano == 1710000000000000500
    assert span.events[0].unknown_fields["eventVendorField"] == "kept"
    assert span.links[0].trace_state == "linked=value"
    assert span.links[0].unknown_fields["linkVendorField"] == "kept"
    assert span.status is not None
    assert span.status.message == "timeout"
    assert span.status.unknown_fields["statusVendorField"] == "kept"
    assert span.unknown_fields["spanVendorField"] == {"opaque": "preserved"}
    assert bundle.unknown_fields["topLevelVendorField"] == {"preserved": True}


def test_openinference_missing_nanoseconds_remain_absent():
    bundle = EvidenceBundle.from_payload(
        {
            "spans": [
                {
                    "id": "one",
                    "name": "legacy",
                    "start_time_ms": 12,
                    "end_time_ms": 14,
                    "attributes": {"openinference.span.kind": "CHAIN"},
                }
            ]
        }
    )

    span = bundle.spans[0]
    assert span.start_time_unix_nano is None
    assert span.end_time_unix_nano is None
    assert span.legacy_time == {"start_time_ms": 12, "end_time_ms": 14}


def test_openinference_preserves_typed_resource_scope_and_trace_context():
    bundle = EvidenceBundle.from_payload(
        {
            "spans": [
                {
                    "id": "one",
                    "name": "chat",
                    "kind": "CLIENT",
                    "trace_state": "vendor=state",
                    "flags": 257,
                    "resource": {
                        "attributes": {
                            "service.namespace": "ai",
                            "service.name": "gateway",
                        },
                        "resourceUnknown": "kept",
                    },
                    "instrumentation_scope": {
                        "name": "openinference",
                        "version": "1.0",
                        "scopeUnknown": "kept",
                    },
                    "attributes": {"openinference.span.kind": "LLM"},
                }
            ]
        }
    )

    assert bundle.resources[0].service_identity.name == "gateway"
    assert bundle.resources[0].unknown_fields["resourceUnknown"] == "kept"
    assert bundle.instrumentation_scopes[0].name == "openinference"
    assert bundle.instrumentation_scopes[0].unknown_fields["scopeUnknown"] == "kept"
    assert bundle.spans[0].trace_state == "vendor=state"
    assert bundle.spans[0].trace_flags == 1
    assert bundle.spans[0].kind == "CLIENT"


def test_canonical_serialization_is_byte_stable_and_round_trips():
    bundle = EvidenceBundle.from_otlp_json(full_otlp_payload())

    first = bundle.canonical_bytes()
    second = bundle.canonical_bytes()
    restored = EvidenceBundle.from_canonical_json(first)

    assert first == second
    assert restored.canonical_bytes() == first
    assert restored.evidence_hash() == bundle.evidence_hash()
    assert json.loads(first)["schema_version"] == EVIDENCE_SCHEMA_VERSION


def test_otlp_protobuf_round_trip_preserves_original_wire_bytes():
    request = ExportTraceServiceRequest()
    resource_span = request.resource_spans.add()
    resource_span.resource.attributes.add(
        key="service.name"
    ).value.string_value = "planner"
    scope_span = resource_span.scope_spans.add()
    scope_span.scope.name = "test.instrumentation"
    span = scope_span.spans.add()
    span.trace_id = bytes.fromhex("00112233445566778899aabbccddeeff")
    span.span_id = bytes.fromhex("0011223344556677")
    span.name = "chat model"
    span.start_time_unix_nano = 1710000000000000001
    span.end_time_unix_nano = 1710000000000000999
    span.trace_state = "vendor=value"
    span.events.add(name="completed", time_unix_nano=1710000000000000900)
    span.links.add(
        trace_id=bytes.fromhex("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"),
        span_id=bytes.fromhex("bbbbbbbbbbbbbbbb"),
    )
    span.status.code = 2
    span.status.message = "failed"

    wire = request.SerializeToString(deterministic=True)
    bundle = EvidenceBundle.from_otlp_protobuf(wire)

    assert bundle.to_otlp_protobuf() == wire
    assert bundle.spans[0].start_time_unix_nano == 1710000000000000001
    assert bundle.spans[0].events[0].time_unix_nano == 1710000000000000900
    assert bundle.ingestion_provenance["source_payload_sha256"] == __import__(
        "hashlib"
    ).sha256(wire).hexdigest()


@given(
    trace_id=st.uuids().map(lambda value: value.hex),
    span_id=st.uuids().map(lambda value: value.hex[:16]),
    parent_id=st.one_of(st.none(), st.uuids().map(lambda value: value.hex[:16])),
    start_ns=st.integers(min_value=1, max_value=2**63 - 2),
    duration_ns=st.integers(min_value=0, max_value=1_000_000),
)
def test_fingerprint_is_invariant_to_ids_and_timestamps(
    trace_id: str,
    span_id: str,
    parent_id: str | None,
    start_ns: int,
    duration_ns: int,
):
    payload = full_otlp_payload()
    raw_span = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    raw_span["traceId"] = trace_id
    raw_span["spanId"] = span_id
    raw_span["parentSpanId"] = parent_id
    raw_span["startTimeUnixNano"] = str(start_ns)
    raw_span["endTimeUnixNano"] = str(start_ns + duration_ns)

    fingerprint = EvidenceBundle.from_otlp_json(payload).spans[0].fingerprint(
        EvidenceBundle.from_otlp_json(payload).resources[0].service_identity
    )

    baseline = EvidenceBundle.from_otlp_json(full_otlp_payload())
    baseline_fingerprint = baseline.spans[0].fingerprint(
        baseline.resources[0].service_identity
    )
    assert fingerprint.version == FINGERPRINT_VERSION
    assert fingerprint.value == baseline_fingerprint.value


@given(
    service_instance=st.text(min_size=1, max_size=40),
    service_version=st.text(min_size=1, max_size=20),
)
def test_fingerprint_ignores_ephemeral_service_identity(
    service_instance: str,
    service_version: str,
):
    payload = full_otlp_payload()
    attributes = payload["resourceSpans"][0]["resource"]["attributes"]
    attributes[2]["value"]["stringValue"] = service_version
    attributes[3]["value"]["stringValue"] = service_instance

    changed = EvidenceBundle.from_otlp_json(payload)
    baseline = EvidenceBundle.from_otlp_json(full_otlp_payload())

    assert changed.spans[0].fingerprint(
        changed.resources[0].service_identity
    ).value == baseline.spans[0].fingerprint(
        baseline.resources[0].service_identity
    ).value


def test_v1_trace_adapter_preserves_replay_projection_without_fake_nanoseconds():
    root = TraceSpan(
        span_id="root",
        parent_id=None,
        name="pipeline",
        span_type=SpanType.CHAIN,
        start_time_ms=10,
        end_time_ms=20,
        trace_id=str(uuid.uuid4()),
        input_data={"prompt": "hello"},
        output_data={"answer": "world"},
        attributes={"openinference.span.kind": "CHAIN"},
    )
    bundle = EvidenceBundle.from_trace_roots([root])

    assert bundle.spans[0].start_time_unix_nano is None
    assert bundle.spans[0].legacy_time["start_time_ms"] == 10
    restored = bundle.to_trace_roots()
    assert restored[0].to_snapshot() == root.to_snapshot()


def test_duplicate_operation_fingerprints_preserve_ambiguity_explicitly():
    payload = full_otlp_payload()
    original = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    duplicate = json.loads(json.dumps(original))
    duplicate["traceId"] = "ffffffffffffffffffffffffffffffff"
    duplicate["spanId"] = "ffffffffffffffff"
    payload["resourceSpans"][0]["scopeSpans"][0]["spans"].append(duplicate)

    canonical = EvidenceBundle.from_otlp_json(payload).canonical_dict()

    assert len(canonical["spans"]) == 2
    assert all(
        span["fingerprint_ambiguity"] == {
            "ambiguous": True,
            "equivalent_count": 2,
        }
        for span in canonical["spans"]
    )
