import os
import json
import traceback
import logging
from typing import List, Dict, Any, TypedDict, Annotated

from dotenv import load_dotenv
load_dotenv()

from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, END
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from langchain_ollama import OllamaEmbeddings
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser
from langchain_community.tools.tavily_search import TavilySearchResults
from langchain_experimental.utilities import PythonREPL
from langchain_core.tools import tool

# Import local tools/drivers (assuming they are accessible)
from agent.app.tools.graph_search import _get_driver
from agent.app.tools.vector_search import _get_connection, _return_connection

logger = logging.getLogger(__name__)

# ==========================================
# 1. State Definition (AgentState)
# ==========================================
class AgentState(TypedDict):
    original_query: str
    sub_queries: List[str]
    retrieved_raw_data: List[Dict[str, Any]]
    final_answer: str
    errors: List[str]

# Pydantic Schemas for Structured JSON generation
class DecomposedQueries(BaseModel):
    is_analytical: bool = Field(description="True if the query involves math, ratios, or temporal comparison")
    sub_queries: List[str] = Field(description="Atomic sub-queries to fetch necessary numeric facts")

class CypherQuery(BaseModel):
    cypher: str = Field(description="The executable Neo4j Cypher query to retrieve the data")

class SynthesizedAnswer(BaseModel):
    calculations: str = Field(description="Step-by-step mathematical calculations")
    final_answer: str = Field(description="The finalized human-readable financial answer")

# ==========================================
# 2. Query Decomposer Node
# ==========================================
def decomposer_node(state: AgentState) -> AgentState:
    """Intercepts the query and breaks it down into atomic sub-questions."""
    print("\n[NODE: DECOMPOSER]")
    original_query = state.get("original_query", "")
    
    # Using NVIDIA Hosted Qwen 3.5 397B for high intelligence
    llm = ChatNVIDIA(model="qwen/qwen3.5-397b-a17b", temperature=0.0)
    parser = JsonOutputParser(pydantic_object=DecomposedQueries)
    
    prompt = PromptTemplate(
        template="""You are a Senior Financial Systems Architect.
Your task is to analyze a financial query and determine if it requires analytical reasoning (YoY growth, ratios, multi-year comparisons).
If it does, decompose it into independent, atomic sub-queries that focus on retrieving specific numeric values.

Example:
Query: "How did the net profit growth in 2024 compare to 2023?"
Decomposition:
1. "Find the net profit for the fiscal year 2024"
2. "Find the net profit for the fiscal year 2023"

Original Query: {query}
{format_instructions}""",
        input_variables=["query"],
        partial_variables={"format_instructions": parser.get_format_instructions()}
    )
    
    chain = prompt | llm | parser
    try:
        result = chain.invoke({"query": original_query})
        sub_queries = result.get("sub_queries", [original_query])
        state["sub_queries"] = sub_queries
        print(f"Decomposition successful: {sub_queries}")
    except Exception as e:
        logger.error(f"Decomposer Error: {e}")
        state["sub_queries"] = [original_query]
        state["errors"] = state.get("errors", []) + [f"Decomposer failed: {str(e)}"]
        
    return state

# ==========================================
# 3. Enhanced Text-to-Cypher & Hybrid Retrieval Node
# ==========================================
def execute_neo4j(cypher: str) -> List[Dict[str, Any]]:
    """Executes a Cypher query against the Neo4j database."""
    try:
        driver = _get_driver()
        with driver.session() as session:
            result = session.run(cypher)
            return [record.data() for record in result]
    except Exception as e:
        logger.warning(f"Neo4j Execution Error: {e}")
        return []

def execute_pgvector(query: str) -> List[Dict[str, Any]]:
    """Fallback semantic search using pgvector and bge-m3."""
    embeddings = OllamaEmbeddings(model="bge-m3") # Dimension 1024
    try:
        query_embedding = embeddings.embed_query(query)
        conn = _get_connection()
        results = []
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT text, page_number, element_type, 1 - (embedding <=> %s::vector) AS similarity
                FROM document_chunks
                ORDER BY embedding <=> %s::vector
                LIMIT 3
                """,
                (query_embedding, query_embedding),
            )
            rows = cur.fetchall()
            for row in rows:
                results.append({"text": row[0], "page": row[1], "type": row[2], "similarity": float(row[3])})
        _return_connection(conn)
        return results
    except Exception as e:
        logger.error(f"PgVector Fallback Error: {e}")
        return []

def retrieval_node(state: AgentState) -> AgentState:
    """Text-to-Cypher with Hybrid pgvector Fallback."""
    print("\n[NODE: RETRIEVAL]")
    sub_queries = state.get("sub_queries", [])
    retrieved_data = []
    
    llm = ChatNVIDIA(model="qwen/qwen3.5-397b-a17b", temperature=0.0)
    parser = JsonOutputParser(pydantic_object=CypherQuery)
    
    # Schema obtained from research
    graph_schema = """
    Nodes: 
      - LineItem {name: str, unit: str, page_number: int}
      - Number {value: str, year: str}
    Edges:
      - (LineItem)-[:HAS_NUMBER]->(Number)
    
    Instructions:
    - ALWAYS filter by Number.year if a year is mentioned.
    - Use 'CONTAINS' for name matches to be robust.
    - Example: MATCH (li:LineItem)-[:HAS_NUMBER]->(n:Number) WHERE li.name CONTAINS 'صافي الربح' AND n.year = '2024' RETURN li.name, n.value, n.year
    """
    
    cypher_prompt = PromptTemplate(
        template="""You are a Neo4j Cypher Expert for Financial Graphs.
Schema: {schema}

Generate a Cypher query to answer the sub-query. Return ONLY valid JSON matching the schema.
Sub-Query: {query}
{format_instructions}""",
        input_variables=["schema", "query"],
        partial_variables={"format_instructions": parser.get_format_instructions()}
    )
    
    chain = cypher_prompt | llm | parser

    for sq in sub_queries:
        print(f"Processing: {sq}")
        try:
            # Step 1: Text-to-Cypher
            res = chain.invoke({"schema": graph_schema, "query": sq})
            cypher = res.get("cypher", "")
            print(f"Generated Cypher: {cypher}")
            
            # Step 2: Execute Graph
            graph_results = execute_neo4j(cypher)
            
            if graph_results:
                print(f"Graph Hit: {len(graph_results)} records found.")
                retrieved_data.extend(graph_results)
            else:
                # Step 3: Vector Fallback
                print("Graph Miss. Falling back to pgvector...")
                vector_results = execute_pgvector(sq)
                retrieved_data.extend(vector_results)
                
        except Exception as e:
            logger.warning(f"Retrieval error for '{sq}': {e}")
            # Ensure we still try vector fallback on generation error
            vector_results = execute_pgvector(sq)
            retrieved_data.extend(vector_results)

    state["retrieved_raw_data"] = retrieved_data
    return state

# ==========================================
# 4. Financial Calculator & Synthesizer Node
# ==========================================
def synthesizer_node(state: AgentState) -> AgentState:
    """Calculates results using Python REPL and formulates final answer."""
    print("\n[NODE: SYNTHESIZER]")
    original_query = state.get("original_query", "")
    raw_data = state.get("retrieved_raw_data", [])
    
    if not raw_data:
        state["final_answer"] = "I apologize, but I couldn't find the specific financial metrics in the NBE reports to perform that calculation."
        return state
        
    repl = PythonREPL()
    llm = ChatNVIDIA(model="qwen/qwen3.5-397b-a17b", temperature=0.0)
    
    synthesizer_prompt = PromptTemplate(
        template="""You are a Lead Financial Analyst. 
Based on the raw data retrieved from our systems, answer the user's analytical query.

RAW DATA RETRIEVED:
{raw_data}

USER QUERY: {query}

INSTRUCTIONS:
1. If math is required (growth, ratios, sums), write a small Python snippet to calculate it precisely.
2. Format your response with:
   - **Retrieved Values**: List the numbers found.
   - **Calculation Steps**: Show the math.
   - **Final Answer**: The human-readable result.

Provide your response in clear, professional Arabic or English (matching the user's query).
""",
        input_variables=["raw_data", "query"]
    )
    
    # We use a tool-calling pattern if needed, but for now we'll prompt the LLM to provide the snippet 
    # and then we execute it in a second pass or just let it think step-step.
    # To be "production ready" and "highly deterministic", we'll use a specialized chain.
    
    formatted_prompt = synthesizer_prompt.format(
        raw_data=json.dumps(raw_data, ensure_ascii=False, indent=2),
        query=original_query
    )
    
    try:
        # Pass 1: Get calculation logic and values
        response = llm.invoke(formatted_prompt).content
        
        # Simple heuristic to extract and run python code if present
        if "```python" in response:
            code_block = response.split("```python")[1].split("```")[0]
            calc_result = repl.run(code_block)
            response += f"\n\n[System Verification: Python REPL calculated Result: {calc_result}]"
            
        state["final_answer"] = response
        print("Synthesis Complete.")
    except Exception as e:
        logger.error(f"Synthesis failed: {e}")
        state["final_answer"] = f"Calculation error. Raw data found: {raw_data}"
        
    return state

# ==========================================
# 5. Graph Compilation
# ==========================================
def create_analytical_graph():
    workflow = StateGraph(AgentState)

    workflow.add_node("decomposer", decomposer_node)
    workflow.add_node("retrieval", retrieval_node)
    workflow.add_node("synthesizer", synthesizer_node)

    workflow.set_entry_point("decomposer")
    workflow.add_edge("decomposer", "retrieval")
    workflow.add_edge("retrieval", "synthesizer")
    workflow.add_edge("synthesizer", END)

    return workflow.compile()

if __name__ == "__main__":
    app = create_analytical_graph()
    test_query = "What is the YoY growth in Net Interest Income between 2023 and 2024?"
    
    print(f"Executing workflow for: {test_query}")
    initial_state = {
        "original_query": test_query,
        "sub_queries": [],
        "retrieved_raw_data": [],
        "final_answer": "",
        "errors": []
    }
    
    final_output = app.invoke(initial_state)
    print("\n--- FINAL ANSWER ---")
    print(final_output["final_answer"])
