import json
from pydantic import BaseModel, Field

# Attempt to load ChatNVIDIA, which connects to the NVIDIA NIM endpoint to run LLMs.
try:
    from langchain_nvidia_ai_endpoints import ChatNVIDIA
except ImportError:
    pass

from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser

# --- Pydantic Schemas for Structured JSON Output ---

# Define the exact evaluation format the Critic/Ranking LLM must use.
class RankingScore(BaseModel):
    # Enforces the LLM to provide a specific sub-score for chart coverage.
    coverage: int = Field(description="Score from 0 to 25 based on how well the KPIs are covered.")
    # Enforces the LLM to deduct points if charts are repetitive.
    redundancy: int = Field(description="Score from 0 to 25 based on lack of redundant charts (25 is no redundancy).")
    # Enforces the LLM to score based on visual balance.
    readability: int = Field(description="Score from 0 to 25 based on how readable and well grouped the charts are.")
    # Enforces the LLM to score based on cognitive load.
    complexity: int = Field(description="Score from 0 to 25 based on how well the complexity is managed (25 is perfect balance).")
    # The sum of all above fields.
    total_score: int = Field(description="Sum of all four scores (max 100).")
    # A brief explanation of why the LLM assigned these specific numbers.
    justification: str = Field(description="Short sentence justifying the score.")

# The root object expectation: A RankedBlueprint contains "blueprint_evaluation" shaped like RankingScore.
class RankedBlueprint(BaseModel):
    blueprint_evaluation: RankingScore = Field(description="The evaluation scores for the blueprint")


# --- Main Evaluator Function ---
def rank_blueprints(
    blueprint: dict,
    api_key: str,
    model: str | None = None,
) -> dict:
    """
    Rank dashboards in blueprint using LLM.
    Scoring: Coverage (25) + Redundancy (25) + Readability (25) + Complexity (25) = 100 max
    """
    # Fail fast if no API key is provided, as the LLM call will inevitably fail.
    if not api_key:
        raise ValueError("api_key is required for LLM ranking.")
        
    model_name = model or "qwen/qwen3.5-397b-a17b"
    
    # Initialize the LLM client.
    # Note: Temperature is set exceptionally low (0.1) for ranking because we want highly 
    # objective analytical reasoning without any creative variations in the JSON output wrapper.
    llm = ChatNVIDIA(
        model=model_name,
        api_key=api_key,
        temperature=0.1
    )
    
    # Force the LLM output to conform to the RankedBlueprint Pydantic model.
    parser = JsonOutputParser(pydantic_object=RankedBlueprint)
    
    # Provide the grading rubric via a prompt template.
    prompt = PromptTemplate(
        template="""You are an expert UX/UI Data Dashboard Evaluator.
Evaluate the following dashboard blueprint layout. Output exactly valid JSON without any markdown or code block wrapping.

Blueprint to evaluate:
{blueprint}

Score the blueprint out of 100 based on the following criteria exactly:
- Coverage (max 25): Are there enough charts to provide value?
- Redundancy (max 25): Are there duplicate or overly similar charts? 25 means no redundancy.
- Readability (max 25): Is the number of charts per dashboard appropriate?
- Complexity (max 25): Is the cognitive load balanced?

Format Instructions:
{format_instructions}
""",
        # Inject the generated blueprint dictionary payload as context.
        input_variables=["blueprint"],
        partial_variables={"format_instructions": parser.get_format_instructions()},
    )
    
    # Chain the grading step: Format Prompt -> LLM -> Parse Output Dict.
    chain = prompt | llm | parser
    
    try:
        # Run the evaluator over the provided JSON structure.
        result = chain.invoke({"blueprint": json.dumps(blueprint, ensure_ascii=False)})
        
        # We don't want to lose the original blueprint configuration!
        # So we create a copy of it here...
        ranked_bp = blueprint.copy()
        # ...and attach the newly computed evaluation payload directly inside that copy.
        ranked_bp["evaluation"] = result["blueprint_evaluation"]
        ranked_bp["score"] = ranked_bp["evaluation"]["total_score"]
        
        # Return the annotated dictionary payload.
        return ranked_bp
    except Exception as e:
        print(f"Error during LLM ranking: {e}")
        # Fallback mechanism if the LLM crashes or syntax error occurs to prevent application crash.
        blueprint["score"] = 0
        blueprint["evaluation"] = {"error": str(e)}
        return blueprint
