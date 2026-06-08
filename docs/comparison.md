# Project Comparison

This comparison describes primary responsibilities as documented by each
project. It is not a claim that competing projects can never implement adjacent
features.

| Project | Primary responsibility | Typical interface | Evaluations/datasets | Portable deterministic replay contract | ID-independent structural diff |
| --- | --- | --- | ---: | ---: | ---: |
| WDIF | Local evidence integrity, replay, alignment, and structural regression | CLI and Python library | No | Yes | Yes |
| LangSmith | Trace observability, debugging, evaluation, experiments, and monitoring | Hosted/hybrid/self-hosted platform and SDK | Yes | Not its primary contract | Not its primary contract |
| Langfuse | Open-source LLM observability, tracing, evaluation, prompt and experiment workflows | Hosted or self-hosted platform and SDK | Yes | Not its primary contract | Not its primary contract |
| Phoenix | Open-source AI tracing, evaluation, prompt engineering, datasets, and experiments | Self-hosted/server UI and SDK | Yes | Not its primary contract | Not its primary contract |
| OpenTelemetry | Vendor-neutral APIs, semantic conventions, SDKs, Collector, and OTLP transport | Instrumentation and collection standard | No | No | No |

## Intended Composition

WDIF is not positioned as a replacement for these systems:

```text
application instrumentation
        |
        v
OpenTelemetry / OpenInference
        |
        +--> LangSmith, Langfuse, Phoenix, or another backend
        |
        +--> WDIF evidence capture, replay, alignment, and structural diff
```

Use an observability platform when operators need interactive trace inspection,
evaluation workflows, datasets, monitoring, or dashboards. Use WDIF when a
build, incident review, or audit requires a portable deterministic evidence
artifact and structural before/after comparison.

## Sources

- [LangSmith observability concepts](https://docs.langchain.com/langsmith/observability-concepts)
- [LangSmith evaluation](https://docs.langchain.com/langsmith/evaluation)
- [Langfuse observability](https://langfuse.com/docs/observability/overview)
- [Langfuse datasets and experiments](https://langfuse.com/docs/evaluation/experiments/datasets)
- [Langfuse OpenTelemetry ingestion](https://langfuse.com/integrations/native/opentelemetry)
- [Arize Phoenix](https://arize.com/docs/phoenix/)
- [OpenTelemetry overview](https://opentelemetry.io/docs/what-is-opentelemetry/)

Last reviewed: June 2026.
