# StayOS Evaluation Report (T14)

- **Generated (UTC)**: `2026-12-14T06:24:21.990245+00:00`
- **Split**: `heldout` (`26` total scenarios: `0` dev / `26` held-out)
- **Paid Evaluation Opt-In**: `True`
- **Prompt / Harness Version**: `stayos-eval-v1`
- **Embedding Model Version**: `sentence-transformers/all-MiniLM-L6-v2-384`
- **Routed Agent Model**: `openai/gpt-oss-120b`

## 1. RAG Retrieval Ablation (Keyword vs. Vector vs. Hybrid RRF)

| Mode | Cases | Recall@5 | Answerability Acc | Groundedness | Mean Latency (ms) | p95 Latency (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `keyword_only` | 8 | 1.0 | 1.0 | 0.75 | 2871.5 | 5096.64 |
| `vector_only` | 8 | 1.0 | 1.0 | 0.75 | 4055.19 | 5333.36 |
| `hybrid_rrf` | 8 | 1.0 | 1.0 | 0.75 | 4209.59 | 5223.92 |

## 2. Agent Routing Ablation (Single-Agent Baseline vs. LangGraph Routed Supervisor)

| Architecture | Cases | Tool Acc | Exact Arg Acc | Verified DB Completion | Unauth Rejection | Mean Latency (ms) | p95 (ms) | Tokens (In / Out) | Cost (USD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `single_agent_baseline` | 18 | 0.5556 | 0.3125 | 0.4667 | 0.3333 | 4545.01 | 10545.01 | 7777 / 1794 | 0.0 |
| `langgraph_routed` | 18 | 0.6667 | 0.375 | 0.6 | 0.3333 | 4891.95 | 15394.71 | 7777 / 1793 | 0.0 |

## 3. Free-Tier API & Token Consumption

- **Total API Requests**: `57`
- **Prompt / Completion / Total Tokens**: `28228 / 5883 / 34111`
- **HTTP 429 Rate-Limit Events / Retries**: `0 / 0`
- **Quota Exhausted**: `False`
