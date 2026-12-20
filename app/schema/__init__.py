from typing import Optional

from pydantic import BaseModel, Field


class JobStatusResponse(BaseModel):
    """Current state of an uploaded document job."""

    job_id: str = Field(description="Unique identifier for the job.")
    status: str = Field(description="Job status: Processing, Success, or Failed.")
    message: str = Field(description="Human-readable status description.")
    progress: int = Field(ge=0, le=100, description="Processing progress percentage.")
    succeeded: int = Field(ge=0, description="Number of successfully processed files.")
    total_files: int = Field(ge=0, description="Total number of files in the job.")
    failed_files: Optional[list[dict]] = Field(default=None, description="Failure details for every failed file.")
    detail: Optional[str] = Field(default=None, description="Detailed failure message when applicable.")


class QueryRequest(BaseModel):
    """Class for request body of qna endpoint"""

    query: str = Field(description="Query to be answered.")
    job_id: str = Field(description="Job ID for the query.")
