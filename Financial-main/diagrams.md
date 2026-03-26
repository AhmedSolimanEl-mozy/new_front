# Financial RAG + Visualization System — Architecture Diagrams

---

## Diagram 1 — Full System Flowchart

```mermaid
flowchart TD
    classDef frontend   fill:#EEEDFE,stroke:#534AB7,color:#26215C
    classDef langgraph  fill:#E1F5EE,stroke:#0F6E56,color:#04342C
    classDef llm        fill:#FAEEDA,stroke:#854F0B,color:#412402
    classDef viz        fill:#FAECE7,stroke:#993C1D,color:#4A1B0C
    classDef storage    fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A
    classDef retrieval  fill:#E6F1FB,stroke:#185FA5,color:#042C53
    classDef decision   fill:#FAC775,stroke:#BA7517,color:#412402

    subgraph FRONTEND
        U[User Input]
        ST_IN[Streamlit Chat Input]
        ST_OUT1[st.markdown - answer]
        ST_OUT2["st.plotly_chart - chart_{i}"]
    end

    subgraph LANGGRAPH_WORKFLOW
        N1[inject_memory_node]
        N2[classify_intent_node]
        N3[retrieve_node]
        N4[rerank_node]
        N5[synthesize_node]
        N6{intent_detector_node}
        N7[data_extractor_node]
        N8[chart_generator_node]
        N9[response_builder_node]
    end

    subgraph RETRIEVAL_BACKENDS
        R1[pgvector - cosine distance]
        R2[Elasticsearch - BM25 Arabic]
        R3[PostgreSQL - ILIKE SQL]
        R4[Neo4j - DISABLED]
        RRF[RRF Fusion - top 15]
    end

    subgraph LLM_CHAIN
        L1[Groq - llama3-70b]
        L2[Gemini - 1.5-flash]
        L3[HuggingFace - mistral-7b]
        L4[NVIDIA - llama3-70b]
        L5[Ollama - local fallback]
    end

    subgraph VISUALIZATION_PIPELINE
        VP1[data_extractor_node]
        VP2[chart_generator_node]
        VP3["_make_grouped_bar / _make_bar / _make_line / _make_pie"]
        VP4[fig.to_json]
    end

    subgraph STORAGE
        S1[PostgreSQL Checkpointer]
        S2[pgvector Long-Term Memory]
        S3[st.session_state]
    end

    U --> ST_IN
    ST_IN -->|"POST /query QueryRequest"| API[FastAPI Router]
    API --> N1
    N1 -->|"inject long_term_context"| N2
    N2 -->|"sub_queries List[str]"| N3
    N3 --> R1 & R2 & R3 & R4
    R1 & R2 & R3 & R4 --> RRF
    RRF -->|fused_results| N4
    N4 -->|reranked chunks| N5
    N5 --> LLM_CHAIN
    L1 -->|"success"| N5_OUT[answer + confidence]
    L1 -->|"exception"| L2
    L2 -->|"exception"| L3
    L3 -->|"exception"| L4
    L4 -->|"exception"| L5
    N5_OUT --> N6
    N6 -->|"needs_visualization = True"| N7
    N6 -->|"needs_visualization = False"| N9
    N7 --> VP2
    VP2 --> VP3
    VP3 --> VP4
    VP4 --> N9
    N9 -->|"QueryResponse"| API
    API -->|"HTTP 200 JSON"| ST_OUT1 & ST_OUT2
    N1 <-->|"load checkpoint"| S1
    N9 -->|"save checkpoint"| S1
    N1 <-->|"similarity search"| S2
    ST_IN & ST_OUT1 -->|"append message"| S3

    class U,ST_IN,ST_OUT1,ST_OUT2 frontend
    class N1,N2,N3,N4,N5,N9 langgraph
    class N6 decision
    class N7,N8,VP1,VP2,VP3,VP4 viz
    class L1,L2,L3,L4,L5 llm
    class R1,R2,R3,R4,RRF retrieval
    class S1,S2,S3 storage
```

> Shows the complete request lifecycle from user input to rendered chart and text answer across all system layers.
> Subgraph nesting is intentionally flat to avoid Mermaid parser conflicts; use tabs in the HTML viewer to isolate layers.

---

## Diagram 2 — AgentState Data Flow

```mermaid
flowchart LR
    classDef node_style fill:#E1F5EE,stroke:#0F6E56,color:#04342C
    classDef field_style fill:#E6F1FB,stroke:#185FA5,color:#042C53

    IMN[inject_memory_node]
    CIN[classify_intent_node]
    RET[retrieve_node]
    RRK[rerank_node]
    SYN[synthesize_node]
    IDN[intent_detector_node]
    DEX[data_extractor_node]
    CGN[chart_generator_node]
    RBN[response_builder_node]

    IMN -->|"long_term_context: str"| SYN
    IMN -->|"session_id: str"| CIN

    CIN -->|"intent: str"| RET
    CIN -->|"sub_queries: List[str]"| RET
    CIN -->|"query: str"| SYN

    RET -->|"vector_results: List[dict]"| RRK
    RET -->|"keyword_results: List[dict]"| RRK
    RET -->|"sql_results: List[dict]"| RRK
    RET -->|"graph_results: List[dict]"| RRK
    RET -->|"retrieval_strategy: str"| RBN

    RRK -->|"fused_results: List[dict]"| SYN

    SYN -->|"answer: str"| IDN
    SYN -->|"confidence: float"| RBN
    SYN -->|"sources: List[dict]"| RBN

    IDN -->|"needs_visualization: bool"| DEX
    IDN -->|"needs_visualization: bool"| RBN

    DEX -->|"chart_spec: Optional[dict]"| CGN

    CGN -->|"chart_object: Optional[str]"| RBN

    SYN -->|"answer: str"| RBN

    RBN -->|"final_response: dict"| OUT[QueryResponse]

    class IMN,CIN,RET,RRK,SYN,IDN,DEX,CGN,RBN node_style
```

> Traces every AgentState field from the node that writes it to all nodes that consume it.
> Arrow labels encode `field_name: type` for immediate traceability across the pipeline.

---

## Diagram 3 — LLM Provider Fallback Chain

```mermaid
flowchart LR
    classDef provider fill:#FAEEDA,stroke:#854F0B,color:#412402
    classDef entry    fill:#EEEDFE,stroke:#534AB7,color:#26215C
    classDef success  fill:#E1F5EE,stroke:#0F6E56,color:#04342C
    classDef failure  fill:#FAECE7,stroke:#993C1D,color:#4A1B0C

    E1["Call 1 - synthesize\ntemp=0.1 max_tokens=1024"]
    E2["Call 2 - data_extractor\ntemp=0.0 max_tokens=600"]

    G[Groq\nllama3-70b-8192\navg ~1.2s]
    GM[Gemini\ngemini-1.5-flash\navg ~2.1s]
    HF[HuggingFace\nmistral-7b-instruct\navg ~3.8s]
    NV[NVIDIA\nmeta-llama3-70b\navg ~2.5s]
    OL[Ollama\nlocal llama3\navg ~8.0s]

    OK[Response returned to node]
    ERR[Arabic error message returned]

    E1 --> G
    E2 --> G

    G -->|"HTTP 429 / 503 / timeout"| GM
    G -->|success| OK

    GM -->|"HTTP 429 / quota exceeded"| HF
    GM -->|success| OK

    HF -->|"HTTP 500 / model loading"| NV
    HF -->|success| OK

    NV -->|"HTTP 401 / rate limit"| OL
    NV -->|success| OK

    OL -->|"connection refused"| ERR
    OL -->|success| OK

    class E1,E2 entry
    class G,GM,HF,NV,OL provider
    class OK success
    class ERR failure
```

> Both LLM call sites share the same ordered fallback chain; the only difference is temperature and max_tokens per entry point.
> Red paths trigger on any `Exception`; green paths exit the chain immediately on first success.

---

## Diagram 4 — Retrieval and Fusion Pipeline

```mermaid
flowchart TD
    classDef retrieval fill:#E6F1FB,stroke:#185FA5,color:#042C53
    classDef fusion    fill:#EEEDFE,stroke:#534AB7,color:#26215C
    classDef output    fill:#E1F5EE,stroke:#0F6E56,color:#04342C
    classDef disabled  fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A

    IN["sub_queries: List[str]\nfrom classify_intent_node"]

    IN -->|asyncio.gather| PGV & ES & SQL & NEO

    subgraph PGVECTOR_BRANCH
        PGV[pgvector backend]
        PGV_E["generate_embedding - nomic-embed-text:latest\n768-dim vector"]
        PGV_Q["cosine distance operator <=>\nscore = 1 - cosine_dist"]
        PGV_R["returns List[SourceChunk]"]
        PGV --> PGV_E --> PGV_Q --> PGV_R
    end

    subgraph ELASTICSEARCH_BRANCH
        ES[Elasticsearch backend]
        ES_F["financial_metrics index\nboost x10 exact match - x3 phrase"]
        ES_D["financial_documents index\narabic_analyzer boost x2"]
        ES_R["returns List[SourceChunk]\nsorted by _score"]
        ES --> ES_F & ES_D --> ES_R
    end

    subgraph SQL_BRANCH
        SQL[PostgreSQL SQL backend]
        SQL_Q["nbe_financial_records\nILIKE with Arabic stop-word removal"]
        SQL_S["score = min[0.95 - 0.5 + match_count x 0.15]"]
        SQL_R["returns List[SourceChunk]"]
        SQL --> SQL_Q --> SQL_S --> SQL_R
    end

    subgraph NEO4J_BRANCH
        NEO["Neo4j backend\nDISABLED"]
        NEO_R["returns empty list"]
        NEO --> NEO_R
    end

    PGV_R & ES_R & SQL_R & NEO_R --> MERGE

    subgraph RRF_FUSION
        MERGE[Merge all results]
        DEDUP["dedup by hash[text - first 200 chars]"]
        RRF["RRF score += 1 / [60 + rank + 1]"]
        SORT[sort descending by rrf_score]
        TOP["top 15 fused_results"]
        MERGE --> DEDUP --> RRF --> SORT --> TOP
    end

    TOP -->|"fused_results: List[dict]"| CTX["context string\nformatted for LLM prompt"]

    class PGV,PGV_E,PGV_Q,PGV_R retrieval
    class ES,ES_F,ES_D,ES_R retrieval
    class SQL,SQL_Q,SQL_S,SQL_R retrieval
    class NEO,NEO_R disabled
    class MERGE,DEDUP,RRF,SORT,TOP fusion
    class CTX output
```

> Shows the full async parallel retrieval across 3 active backends plus disabled Neo4j, then Reciprocal Rank Fusion.
> All four branches are launched with `asyncio.gather()`; failures in any branch return `[]` and do not block others.

---

## Diagram 5 — Visualization Pipeline Detail

```mermaid
flowchart TD
    classDef langgraph fill:#E1F5EE,stroke:#0F6E56,color:#04342C
    classDef viz       fill:#FAECE7,stroke:#993C1D,color:#4A1B0C
    classDef decision  fill:#FAC775,stroke:#BA7517,color:#412402
    classDef llm       fill:#FAEEDA,stroke:#854F0B,color:#412402
    classDef output    fill:#EEEDFE,stroke:#534AB7,color:#26215C

    SYN["synthesize_node\noutputs: answer with Markdown table"]

    SYN --> IDN

    IDN{"intent_detector_node\nkeyword set O[1] lookup\nTriggers: ارسم - مخطط - رسم بياني - قارن - وضح"}

    IDN -->|"needs_visualization = True"| DEX
    IDN -->|"needs_visualization = False"| RBN

    subgraph EXTRACTION
        DEX[data_extractor_node]
        PROMPT["_EXTRACTION_PROMPT_TEMPLATE\nbuilt from answer + chart hints"]
        LLM2["LLM Call 2\ntemp=0.0 max_tokens=600"]
        RAW["raw JSON response received"]
        PARSE["_parse_and_validate\nstrip markdown fences\njson.JSONDecoder.raw_decode\n_validate_spec type checking\n_to_floats numeric conversion"]
        SPEC["chart_spec dict\nOR chart_type = none"]
        DEX --> PROMPT --> LLM2 --> RAW --> PARSE --> SPEC
    end

    subgraph CHART_ROUTING
        CGN[chart_generator_node]
        CGB["chart_type = grouped_bar\n_make_grouped_bar\ngo.Bar x N - barmode=group"]
        CB["chart_type = bar\n_make_bar\nsingle go.Bar"]
        CL["chart_type = line\n_make_line\ngo.Scatter - mode=lines+markers+text"]
        CP["chart_type = pie\n_make_pie\ngo.Pie - hole=0.35"]
        CN["chart_type = none\nskip - chart_object = None"]
        SF["_safe_floats applied\nfig.to_json"]
        CGN --> CGB & CB & CL & CP & CN
        CGB & CB & CL & CP --> SF
    end

    SPEC --> CGN
    SF -->|"chart_object: str"| RBN
    CN -->|"chart_object = None"| RBN

    RBN[response_builder_node]
    RBN -->|"QueryResponse"| API[FastAPI]
    API -->|"HTTP 200"| STREAM[Streamlit]
    STREAM --> MD["st.markdown - answer"]
    STREAM --> PC["st.plotly_chart - key=chart_{i}"]

    class SYN,RBN langgraph
    class IDN decision
    class DEX,PROMPT,RAW,PARSE,SPEC,CGN,CGB,CB,CL,CP,CN,SF viz
    class LLM2 llm
    class API,STREAM,MD,PC output
```

> Covers the full visualization branch end-to-end: intent detection, two-stage LLM extraction, JSON parsing, chart routing, and Streamlit rendering.
> The `needs_visualization = False` path bypasses all extraction and chart generation entirely, going straight to `response_builder`.

---

## Diagram 6 — Error Handling Flow

```mermaid
flowchart TD
    classDef normal   fill:#E1F5EE,stroke:#0F6E56,color:#04342C
    classDef decision fill:#FAC775,stroke:#BA7517,color:#412402
    classDef errstate fill:#FAECE7,stroke:#993C1D,color:#4A1B0C
    classDef recovery fill:#EEEDFE,stroke:#534AB7,color:#26215C

    START[Pipeline starts] --> IMF

    IMF{"inject_memory\nfails?"}
    IMF -->|No| N2[classify_intent_node]
    IMF -->|Yes| IMR["long_term_context = empty string\npipeline continues"]
    IMR --> N2

    N2 --> N3[retrieve_node]

    N3 --> RF{"Individual\nretriever fails?"}
    RF -->|"_safe_pgvector"| RPG{"pgvector\nexception?"}
    RPG -->|Yes| RPG_R["returns empty list\nretrieval_strategy excludes pgvector"]
    RPG -->|No| RPG_OK[pgvector results]

    RF -->|"_safe_elastic"| RES{"Elasticsearch\nexception?"}
    RES -->|Yes| RES_R["returns empty list\nretrieval_strategy excludes elastic"]
    RES -->|No| RES_OK[elastic results]

    RF -->|"_safe_sql"| RSQL{"SQL\nexception?"}
    RSQL -->|Yes| RSQL_R["returns empty list\nretrieval_strategy excludes sql"]
    RSQL -->|No| RSQL_OK[sql results]

    RPG_R & RES_R & RSQL_R & RPG_OK & RES_OK & RSQL_OK --> ZEROF

    ZEROF{"fused_results\n== empty?"}
    ZEROF -->|Yes| NODATA["answer = Arabic no-data message\nconfidence = 0.0"]
    ZEROF -->|No| SYN[synthesize_node]

    SYN --> LLMF{"LLM provider\nfails?"}
    LLMF -->|"try next provider"| LLMF2{"All 5\nproviders failed?"}
    LLMF -->|success| IDN[intent_detector_node]
    LLMF2 -->|Yes| LLMERR["Arabic error message returned\nconfidence = 0.0"]
    LLMF2 -->|No| LLMF

    IDN --> JSONF{"JSON parse\nfails in data_extractor?"}
    JSONF -->|"JSONDecodeError"| JSONR["chart_spec = chart_type:none\nchart silently skipped"]
    JSONF -->|success| CHTF

    CHTF{"chart_type\n== none?"}
    CHTF -->|Yes| NOCHRT["chart_object = None\nresponse_builder skips chart_data"]
    CHTF -->|No| CGN[chart_generator_node]

    CGN --> PLOTF{"pio.from_json\nfails in Streamlit?"}
    PLOTF -->|Yes| PLOTR["st.warning - Arabic warn message\ntext answer still visible"]
    PLOTF -->|No| PLOTOK[st.plotly_chart rendered]

    PLOTF --> DUPKEY{"Duplicate\nstreamlit key?"}
    DUPKEY -->|Yes| KEYR["key=chart_history_{i} in loop\nkey=chart_new_{len} for latest"]
    DUPKEY -->|No| DONE[Response complete]

    NODATA --> DONE
    LLMERR --> DONE
    JSONR --> DONE
    NOCHRT --> DONE
    PLOTR --> DONE
    PLOTOK --> DONE
    KEYR --> DONE

    class START,N2,N3,SYN,IDN,CGN normal
    class IMF,RF,RPG,RES,RSQL,ZEROF,LLMF,LLMF2,JSONF,CHTF,PLOTF,DUPKEY decision
    class IMR,RPG_R,RES_R,RSQL_R,NODATA,LLMERR,JSONR,NOCHRT,PLOTR errstate
    class RPG_OK,RES_OK,RSQL_OK,PLOTOK,KEYR,DONE recovery
```

> Maps every failure point in the pipeline with its specific recovery strategy.
> All error paths converge to a `Response complete` terminal — the system never raises uncaught exceptions to the user.

---

## Diagram 7 — Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant User
    participant Streamlit
    participant FastAPI
    participant LangGraph
    participant Memory_DB
    participant Elasticsearch
    participant pgvector
    participant SQL_DB
    participant Groq_LLM
    participant Plotly

    User->>Streamlit: type Arabic query
    Streamlit->>FastAPI: POST /query QueryRequest JSON
    FastAPI->>LangGraph: invoke AgentState
    activate LangGraph

    LangGraph->>Memory_DB: pgvector similarity search - long_term_context
    Memory_DB-->>LangGraph: context string

    Note over LangGraph,SQL_DB: asyncio.gather - parallel retrieval
    LangGraph->>Elasticsearch: BM25 financial query
    LangGraph->>pgvector: cosine query - 768-dim embedding
    LangGraph->>SQL_DB: ILIKE nbe_financial_records

    Elasticsearch-->>LangGraph: List[SourceChunk] sorted by _score
    pgvector-->>LangGraph: List[SourceChunk] cosine scored
    SQL_DB-->>LangGraph: List[SourceChunk] ILIKE scored

    Note over LangGraph: RRF fusion top 15 results

    Note over LangGraph,Groq_LLM: LLM call 1 - synthesize temp=0.1
    LangGraph->>Groq_LLM: messages - system + context + query
    activate Groq_LLM
    Groq_LLM-->>LangGraph: Arabic answer with Markdown table
    deactivate Groq_LLM

    Note over LangGraph: needs_visualization=True - viz branch active

    Note over LangGraph,Groq_LLM: LLM call 2 - data extraction temp=0.0
    LangGraph->>Groq_LLM: extraction prompt - chart_spec request
    activate Groq_LLM
    Groq_LLM-->>LangGraph: JSON chart_spec
    deactivate Groq_LLM

    LangGraph->>Plotly: chart_spec dict to chart builder
    Plotly-->>LangGraph: fig.to_json string

    LangGraph-->>FastAPI: QueryResponse - answer + chart_data + sources
    deactivate LangGraph

    FastAPI-->>Streamlit: HTTP 200 JSON
    Streamlit->>User: st.markdown - answer
    Streamlit->>User: st.plotly_chart - interactive chart
```

> Full message exchange for a visualization query from keypress to rendered interactive chart.
> Parallel retrieval calls are shown sequentially for readability; they execute concurrently via `asyncio.gather()`.

---

## Diagram 8 — Class Diagram

```mermaid
classDiagram
    class QueryRequest {
        +query : str
        +user_id : Optional~str~
        +session_id : Optional~str~
        +top_k : int = 5
        +use_vector : bool = True
        +use_keyword : bool = True
        +use_graph : bool = False
    }

    class QueryResponse {
        +answer : str
        +chart_data : Optional~str~
        +confidence : float
        +sources : List~dict~
        +retrieval_strategy : str
    }

    class AgentState {
        +query : str
        +request : QueryRequest
        +user_id : Optional~str~
        +session_id : Optional~str~
        +intent : str
        +sub_queries : List~str~
        +vector_results : List~dict~
        +keyword_results : List~dict~
        +sql_results : List~dict~
        +graph_results : List~dict~
        +retrieval_strategy : str
        +fused_results : List~dict~
        +answer : str
        +confidence : float
        +sources : List~dict~
        +long_term_context : str
        +needs_visualization : bool
        +chart_spec : Optional~dict~
        +chart_object : Optional~str~
        +final_response : dict
    }

    class SourceChunk {
        +text : str
        +page_number : int
        +score : float
        +source_type : str
        +element_type : str
    }

    class ChartSpec {
        +chart_type : str
        +title : str
        +x_label : str
        +y_label : str
        +x : List~str~
        +series : Optional~dict~
        +labels : Optional~List~str~~
        +values : Optional~List~float~~
    }

    QueryRequest --> AgentState : initializes
    AgentState --> QueryResponse : _state_to_response
    SourceChunk --o AgentState : vector/keyword/sql_results
    ChartSpec --o AgentState : chart_spec field
    AgentState --> ChartSpec : data_extractor writes
    ChartSpec --> AgentState : chart_generator reads
```

> Covers all five key data models and their relationships through the pipeline.
> `AgentState` is the central TypedDict that all nodes read from and write to across the LangGraph workflow.

---
