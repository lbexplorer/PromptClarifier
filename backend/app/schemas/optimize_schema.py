from pydantic import BaseModel, Field


class OptimizeRequest(BaseModel):
    raw_prompt: str = Field(..., description="用户输入的原始需求")
    mode: str = Field("auto", description="优化模式，默认 auto")


class Clarification(BaseModel):
    confirmed: list[str]
    missing: list[str]


class OptimizeResponse(BaseModel):
    task_type: str
    optimized_prompt: str
    clarification: Clarification
    full_text: str
