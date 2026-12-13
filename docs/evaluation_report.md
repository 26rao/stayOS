# StayOS Evaluation Report (T14)

- **Generated (UTC)**: `2026-12-13T18:20:29.373631+00:00`
- **Split**: `all` (`56` total scenarios: `30` dev / `26` held-out)
- **Paid Evaluation Opt-In**: `False`
- **Prompt / Harness Version**: `stayos-eval-v1`
- **Embedding Model Version**: `fake-hash-rag-v1-384`
- **Routed Agent Model**: `fake-langgraph-supervisor-v1`

## 1. RAG Retrieval Ablation (Keyword vs. Vector vs. Hybrid RRF)

| Mode | Cases | Recall@5 | Answerability Acc | Groundedness | Mean Latency (ms) | p95 Latency (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `keyword_only` | 17 | 1.0 | 1.0 | 0.9706 | 147.42 | 286.31 |
| `vector_only` | 17 | 1.0 | 0.9412 | 0.9118 | 146.42 | 227.46 |
| `hybrid_rrf` | 17 | 1.0 | 1.0 | 0.9706 | 270.66 | 310.94 |

## 2. Agent Routing Ablation (Single-Agent Baseline vs. LangGraph Routed Supervisor)

| Architecture | Cases | Tool Acc | Exact Arg Acc | Verified DB Completion | Unauth Rejection | Mean Latency (ms) | p95 (ms) | Tokens (In / Out) | Cost (USD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `single_agent_baseline` | 39 | 0.7692 | 0.7353 | 0.8387 | 1.0 | 971.43 | 2791.61 | 698 / 868 | 0.0 |
| `langgraph_routed` | 39 | 1.0 | 1.0 | 1.0 | 1.0 | 1268.72 | 3634.43 | 698 / 868 | 0.0 |
