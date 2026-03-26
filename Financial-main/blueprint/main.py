import os
from dotenv import load_dotenv

# Ensure we have our keys loaded from the .env file in the root directory.
load_dotenv()

from generate import generate_blueprints_llm
from rank import rank_blueprints
from export import export

# --- Simulation Helpers ---
# In a real production app, these lists would be dynamically pulled from 
# a database or another upstream LLM agent analyzing tables.
def suggest_kpis():
    """Simulate teammate's Suggest KPIs node"""
    print("Running: Suggest KPIs (Teammate Simulation)...")
    return [
        {"name": "Total Revenue", "description": "Total revenue generated", "category": "Financial"},
        {"name": "Net Profit Margin", "description": "Profit margin percentage", "category": "Financial"},
        {"name": "Customer Acquisition Cost", "description": "Cost to acquire a new customer", "category": "Marketing"},
        {"name": "Churn Rate", "description": "Percentage of lost customers", "category": "Retention"}
    ]

def suggest_charts(kpis):
    """Simulate teammate's Suggest Charts node"""
    print("Running: Suggest Charts (Teammate Simulation)...")
    charts = []
    
    # Generate some mock charts automatically assigned to the mocked KPIs
    for kpi in kpis:
        charts.append({
            "title": f'{kpi["name"]} Trend over Time',
            "type": "Line Chart",
            "kpi": kpi["name"],
            "category": "Trend"
        })
        
    charts.append({
        "title": "Revenue by Region",
        "type": "Bar Chart",
        "kpi": "Total Revenue",
        "category": "Distribution"
    })
    
    charts.append({
        "title": "Customer Segments",
        "type": "Pie Chart",
        "kpi": "Customer Acquisition Cost",
        "category": "Composition"
    })
    
    return charts

# --- Core Linear Workflow Executable ---
def main():
    print("--- Starting AI-Driven LangGraph Agent Workflow Simulation ---\n")
    
    # Securely retrieve the NVIDIA API key from environment variables.
    api_key = os.getenv("NVIDIA_API_KEY")
    if not api_key:
        print("WARNING: No NVIDIA_API_KEY found in environment variables. Ensure it is set before running the LLM tools.")
        return
        
    # 1. Suggest KPIs & Charts
    # Collect the available raw datasets that need to be grouped together.
    kpis = suggest_kpis()
    charts = suggest_charts(kpis)
    print(f"-> Acquired {len(charts)} charts for {len(kpis)} KPIs.\n")
    
    # 2. Generate Blueprints
    print("Running: Generate Blueprints (LLM)...")
    # Feed the raw datasets into the generation prompt. Let the AI group them into max 2 pages.
    blueprint_draft = generate_blueprints_llm(
        charts=charts, 
        kpis=kpis, 
        max_dashboards=2, 
        max_visuals_per_dashboard=3, 
        api_key=api_key,
        model="qwen/qwen3.5-397b-a17b"
    )
    
    num_dashboards = len(blueprint_draft.get("dashboards", []))
    print(f"-> Generated {num_dashboards} dashboards in the blueprint draft.\n")
    
    # 3. Rank Blueprints
    print("Running: Rank Blueprints (LLM)...")
    # Feed the draft layout into the evaluation LLM to score its UX/UI characteristics.
    ranked_blueprint = rank_blueprints(
        blueprint=blueprint_draft,
        api_key=api_key,
        model="qwen/qwen3.5-397b-a17b"
    )
    # The dictionary now contains a "score" field appended to it by the ranker.
    print(f"-> Agent Scored the Blueprint: {ranked_blueprint.get('score', 0)}/100\n")
        
    # 4. Export Blueprint
    print("Running: Export Blueprint (JSON & MD)...")
    # Define a clean output folder relative to this current Python script.
    out_dir = os.path.join(os.path.dirname(__file__), "output")
    
    # Serialize the layout payload and its Markdown interpretation to the hard drive.
    final_blueprint_ranked, summary_md, blueprint_path, summary_path = export(
        blue_print=blueprint_draft, 
        ranked=ranked_blueprint, 
        output_dir=out_dir
    )
    
    print("\nWorkflow completed successfully!")
    print(f"JSON saved to: {blueprint_path}")
    print(f"Summary MD saved to: {summary_path}")
    
    # Output the final Markdown for fast terminal readouts.
    print(f"\n--- Blueprint Markdown Summary ---")
    print(summary_md)
            
if __name__ == "__main__":
    main()