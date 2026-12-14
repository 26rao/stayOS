# StayOS Evaluation Report (T14)

- **Generated (UTC)**: `2026-12-14T04:17:32.688433+00:00`
- **Split**: `all` (`56` total scenarios: `30` dev / `26` held-out)
- **Paid Evaluation Opt-In**: `False`
- **Prompt / Harness Version**: `stayos-eval-v1`
- **Embedding Model Version**: `fake-hash-rag-v1-384`
- **Routed Agent Model**: `fake-langgraph-supervisor-v1`

## 1. RAG Retrieval Ablation (Keyword vs. Vector vs. Hybrid RRF)

| Mode | Cases | Recall@5 | Answerability Acc | Groundedness | Mean Latency (ms) | p95 Latency (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `keyword_only` | 17 | 1.0 | 1.0 | 0.9706 | 319.56 | 738.04 |
| `vector_only` | 17 | 1.0 | 0.9412 | 0.9118 | 589.3 | 2463.28 |
| `hybrid_rrf` | 17 | 1.0 | 1.0 | 0.9706 | 562.37 | 801.44 |

## 2. Agent Routing Ablation (Single-Agent Baseline vs. LangGraph Routed Supervisor)

| Architecture | Cases | Tool Acc | Exact Arg Acc | Verified DB Completion | Unauth Rejection | Mean Latency (ms) | p95 (ms) | Tokens (In / Out) | Cost (USD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `single_agent_baseline` | 39 | 0.7692 | 0.7353 | 0.8387 | 1.0 | 1852.58 | 5306.08 | 698 / 868 | 0.0 |
| `langgraph_routed` | 39 | 1.0 | 1.0 | 1.0 | 1.0 | 2460.85 | 6652.68 | 698 / 868 | 0.0 |
