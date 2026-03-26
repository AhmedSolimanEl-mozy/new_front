import os
import json
from typing import List, Dict, Any, TypedDict
from pydantic import BaseModel, Field

from dotenv import load_dotenv
load_dotenv()

from langgraph.graph import StateGraph, END
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser

# 1. State Definition (AgentState)
# In LangGraph, the State object is the "memory" of the agent flow. 
# It gets passed into and out of EVERY node in the graph, letting nodes share information.
class AgentState(TypedDict):
    query: str                       # The original user request
    kpi_data: List[Dict[str, Any]]   # Raw dataset logic
    generated_blueprints: List[Dict[str, Any]] # Results from the Generator node
    best_blueprint: Dict[str, Any]             # Final chosen layout to export
    evaluation_score: int            # The grade given by the Critic node
    feedback: str                    # The text explanation of why points were lost (used for self-correction!)
    retry_count: int                 # Loop safety threshold counter

# --- Pydantic Schemas ---
# Define the precise structure the LLMs must adhere to when giving JSON responses.
class ChartDef(BaseModel):
    title: str = Field(description="Title of the chart")
    type: str = Field(description="Type of the chart, e.g., Line Chart, Scatter Plot, Heatmap, Network Graph")
    kpi: str = Field(description="The KPI that this chart visualizes")
    segmentation: str = Field(description="Detailed entity segmentation logic (e.g. 'by Region and Time')")

class BlueprintDef(BaseModel):
    dashboard_title: str = Field(description="Title of the dashboard blueprint")
    charts: List[ChartDef] = Field(description="List of charts in this dashboard")

class BlueprintGenerationResult(BaseModel):
    # Notice we explicitly force the generation of exactly 3 DISTINCT blueprints here.
    blueprints: List[BlueprintDef] = Field(description="List of EXACTLY 3 distinct dashboard blueprints")

class EvaluationResult(BaseModel):
    # The Critic must output the index of the absolute best blueprint it found.
    best_index: int = Field(description="Index (0, 1, or 2) of the best blueprint")
    score: int = Field(description="Score from 0 to 100 based on coverage, redundancy, readability, and complexity")
    feedback: str = Field(description="Detailed feedback explaining why points were deducted, including chart redundancy issues")

# 2. Generator Node
# This LangGraph Node is responsible for reading the state and proposing 3 unique layouts.
def generator_node(state: AgentState) -> AgentState:
    print(f"\n[GENERATOR NODE] Attempt: {state.get('retry_count', 0) + 1}")
    
    # Pull current state parameters out of the dictionary
    query = state.get("query", "")
    kpi_data = state.get("kpi_data", [])
    feedback = state.get("feedback", "")
    retry_count = state.get("retry_count", 0)
    
    # Using JsonOutputParser for generation as it proved more stable with NIM Qwen responses
    parser = JsonOutputParser(pydantic_object=BlueprintGenerationResult)
    
    llm = ChatNVIDIA(
        model="qwen/qwen3.5-397b-a17b",
        temperature=0.05
    )
    
    base_instructions = """You are a Lead Financial Dashboard Architect.
    Generate EXACTLY 3 distinct dashboard blueprints for the provided financial KPIs.
    
    STRICT SYSTEM RULES:
    1. You MUST enforce high chart diversity. Mandate the use of Scatter plots, Heatmaps, or Network Graphs across blueprints.
    2. FORBID redundant Line/Bar charts. Do not use more than one of each across a single blueprint.
    3. Focus on deep multi-hop entity segmentation (e.g., segmenting by region, product, AND time simultaneously).
    """
    
    # --- REFLEXION LOOP INJECTION ---
    # This is where the magic happens. If this is a retry (retry_count > 0), we forcefully 
    # append the criticism from the Evaluator node directly into the Prompt. 
    # The LLM knows it failed, reads why, and fixes its logic.
    if feedback and retry_count > 0:
        base_instructions += f"\n\nCRITIC FEEDBACK FROM PREVIOUS ATTEMPT (You MUST fix these issues):\n{feedback}\n"
        
    prompt = PromptTemplate(
        template=base_instructions + """
        KPI Data:
        {kpi_data}
        
        User Query:
        {query}
        
        Output valid JSON.
        {format_instructions}
        """,
        input_variables=["kpi_data", "query"],
        partial_variables={"format_instructions": parser.get_format_instructions()}
    )
    
    chain = prompt | llm | parser
    
    try:
        result = chain.invoke({
            "kpi_data": json.dumps(kpi_data, ensure_ascii=False),
            "query": query
        })
        # The parser returns a dict matching BlueprintGenerationResult schema
        blueprints = result.get("blueprints", [])
        print(f"-> Generated {len(blueprints)} blueprints.")
        # Return the new blueprints back into the global graph state, and increment the counter.
        return {"generated_blueprints": blueprints, "retry_count": retry_count + 1}
    except Exception as e:
        print(f"-> Generator Error: {e}")
        # Return empty list on failure, incrementing the counter so we don't infinitely lock.
        return {"generated_blueprints": [], "retry_count": retry_count + 1}

# 3. Critic / Evaluator Node
# Analyzes the 3 blueprints created by the Generator, picks the winner, and writes improvement feedback.
def critic_node(state: AgentState) -> AgentState:
    print("\n[CRITIC NODE]")
    
    blueprints = state.get("generated_blueprints", [])
    if len(blueprints) == 0:
        return {"evaluation_score": 0, "feedback": "No blueprints were generated.", "best_blueprint": {}}
        
    # As requested: Uses with_structured_output via Pydantic
    llm = ChatNVIDIA(
        model="qwen/qwen3.5-397b-a17b",
        temperature=0.05
    )
    
    # Directly wrap the LLM with the Pydantic constraints. This is a LangChain 
    # optimization feature instead of using a JsonOutputParser string template.
    structured_llm = llm.with_structured_output(EvaluationResult)
    
    prompt = f"""You are a strict QA Evaluator for financial dashboards.
    Evaluate the following {len(blueprints)} blueprints based on: Coverage, Redundancy, Readability, and Complexity.
    
    STRICT RULES:
    - Deduct points heavily if there are redundant Line/Bar charts within a blueprint.
    - Deduct points if complex visuals like Scatter plots, Heatmaps, or Network Graphs are missing.
    - Focus heavily on deep entity segmentation logic.
    - Identify the BEST blueprint out of the {len(blueprints)} by index (starting at 0).
    
    Blueprints to evaluate:
    {json.dumps(blueprints, indent=2, ensure_ascii=False)}
    """
    
    try:
        # Evaluate via strict Pydantic parsing
        eval_result: EvaluationResult = structured_llm.invoke(prompt)
        
        best_index = eval_result.best_index
        # Validate that the AI didn't hallucinate an array index out of bounds
        if best_index < 0 or best_index >= len(blueprints):
            best_index = 0
            
        score = eval_result.score
        feedback = eval_result.feedback
        
        print(f"-> Critic Score: {score}/100. Best Blueprint Index: {best_index}.")
        print(f"-> Feedback: {feedback}")
        
        # Package the criticism back into the global state for the Router to see.
        return {
            "evaluation_score": score,
            "feedback": feedback,
            "best_blueprint": blueprints[best_index]
        }
    except Exception as e:
        print(f"-> Critic Error: {e}")
        return {"evaluation_score": 0, "feedback": f"Evaluation Failed: {str(e)}", "best_blueprint": blueprints[0] if blueprints else {}}

# 4. Conditional Router
# A fast logic function that decides which node the LangGraph should trigger next based on current State.
def router(state: AgentState) -> str:
    score = state.get("evaluation_score", 0)
    retry_count = state.get("retry_count", 0)
    
    print(f"\n[ROUTER] Score: {score}, Retry Count: {retry_count}")
    
    # Success Condition: The layout passed the threshold. Proceed to Export.
    if score >= 90:
        print("-> Decision: Approved (Score >= 90). Routing to 'export_node'.")
        return "export_node"
    # Try Again Condition: The score failed, loop back to the generator.
    elif retry_count < 3:
        print("-> Decision: Rejected (Score < 90). Routing back to 'generator_node' for self-correction.")
        return "generator_node"
    # Kill-Switch Condition: The AI couldn't reach 90 points within 3 tries. Force an exit to never infinite loop.
    else:
        print("-> Decision: Max retries exhausted. Bypassing threshold and routing to 'export_node'.")
        return "export_node"

# 5. Export Node
# The final node. Outputs the chosen/winning layout payload for frontend consumptions.
def export_node(state: AgentState) -> AgentState:
    print("\n[EXPORT NODE]")
    
    best_bp = state.get("best_blueprint", {})
    score = state.get("evaluation_score", 0)
    
    if not best_bp:
        print("-> No valid blueprint to export.")
        return state
        
    title = best_bp.get("dashboard_title", "Untitled Corporate Dashboard")
    charts = best_bp.get("charts", [])
    
    # Format the entire payload straight into Markdown for the console instead of a physical file.
    md_lines = [
        f"# {title}",
        "---",
        f"**Approval Score:** {score}/100",
        ""
    ]
    
    for idx, chart in enumerate(charts):
        c_title = chart.get("title", f"Widget {idx+1}")
        c_type = chart.get("type", "Unknown Format")
        c_kpi = chart.get("kpi", "N/A KPI")
        c_seg = chart.get("segmentation", "Global View")
        
        md_lines.append(f"### {c_title}")
        md_lines.append(f"- **Visualization:** {c_type}")
        md_lines.append(f"- **Primary KPI:** {c_kpi}")
        md_lines.append(f"- **Segmentation Logic:** {c_seg}")
        md_lines.append("")
        md_lines.append("![Placeholder]([CHART_GOES_HERE])")
        md_lines.append("")
        
    markdown_output = "\n".join(md_lines)
    
    print("\n" + "="*50)
    print("FINAL STREAMLIT MARKDOWN BLUEPRINT")
    print("="*50)
    print(markdown_output)
    print("="*50 + "\n")
    
    # We always return the state back, even at the end of the line.
    return state

# --- Compilation ---
print("Compiling LangGraph Workflow...")

# We instantiate a State Graph using our TypedDict.
workflow = StateGraph(AgentState)

# Add Nodes to graph memory bank under physical names
workflow.add_node("generator_node", generator_node)
workflow.add_node("critic_node", critic_node)
workflow.add_node("export_node", export_node)

# Set the hard Starting Point when the graph executes.
workflow.set_entry_point("generator_node")
# Set a hard edge: After Generator runs, it MUST always run the Critic node next.
workflow.add_edge("generator_node", "critic_node")

# Conditional Router (Gatekeeper)
# After the Critic runs, route it programmatically instead of a hard-code line.
workflow.add_conditional_edges(
    "critic_node", # Source Node
    router,        # The router logic function above
    {
        # Dictionary mapping the returned string from `router` to actual node paths
        "generator_node": "generator_node",
        "export_node": "export_node"
    }
)

# Export goes to the LangGraph special END token signaling execution has fully completed.
workflow.add_edge("export_node", END)

# Lock down the pipeline structure into an executable object
app = workflow.compile()

# --- Mock Execution Block ---
if __name__ == "__main__":
    # Hydrate the State dictionary to start the simulation
    test_state = {
        "query": "Develop an advanced entity segmentation dashboard resolving NBE corporate client performance.",
        "kpi_data": [
            {"name": "Total Revenue", "category": "Financial"},
            {"name": "Net Profit Margin", "category": "Financial"},
            {"name": "Non-Performing Loans (NPL)", "category": "Risk/Compliance"}
        ],
        "generated_blueprints": [],
        "best_blueprint": {},
        "evaluation_score": 0,
        "feedback": "",
        "retry_count": 0
    }
    
    print("Starting Workflow Execution...")
    try:
        # Run it! 
        final_state = app.invoke(test_state)
        print("Workflow execution finished.")
    except Exception as e:
        print(f"Workflow crashed: {e}")
