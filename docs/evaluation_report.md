# StayOS Evaluation Report (T14)

- **Generated (UTC)**: `2026-12-13T15:03:22.869232+00:00`
- **Split**: `all` (`56` total scenarios: `30` dev / `26` held-out)
- **Paid Evaluation Opt-In**: `False`
- **Prompt / Harness Version**: `stayos-eval-v1`
- **Embedding Model Version**: `fake-hash-rag-v1-384`
- **Routed Agent Model**: `fake-langgraph-supervisor-v1`

## 1. RAG Retrieval Ablation (Keyword vs. Vector vs. Hybrid RRF)

| Mode | Cases | Recall@5 | Answerability Acc | Groundedness | Mean Latency (ms) | p95 Latency (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `keyword_only` | 17 | 1.0 | 1.0 | 0.9706 | 423.07 | 935.82 |
| `vector_only` | 17 | 1.0 | 0.9412 | 0.9118 | 566.58 | 1470.78 |
| `hybrid_rrf` | 17 | 1.0 | 1.0 | 0.9706 | 655.56 | 1095.94 |

## 2. Agent Routing Ablation (Single-Agent Baseline vs. LangGraph Routed Supervisor)

| Architecture | Cases | Tool Acc | Exact Arg Acc | Verified DB Completion | Unauth Rejection | Mean Latency (ms) | p95 (ms) | Tokens (In / Out) | Cost (USD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `single_agent_baseline` | 39 | 0.7692 | 0.7353 | 0.8387 | 1.0 | 2082.82 | 5367.58 | 698 / 868 | 0.0 |
| `langgraph_routed` | 39 | 1.0 | 1.0 | 1.0 | 1.0 | 2509.63 | 6803.02 | 698 / 868 | 0.0 |
