"""Pydantic candidate schema: every value carries evidence, confidence and source type."""
from typing import Any, Optional
from pydantic import BaseModel, Field


class FieldValue(BaseModel):
    value: Any = None
    source_type: str = "explicit"  # explicit | inferred
    confidence: float = 0.0
    evidence: dict = Field(default_factory=dict)
    conflicts: list = Field(default_factory=list)
    corrected_by_human: bool = False


class EducationItem(BaseModel):
    degree: Optional[str] = None
    specialization: Optional[str] = None
    institution: Optional[str] = None
    start_year: Optional[int] = None
    graduation_year: Optional[int] = None
    cgpa: Optional[float] = None
    percentage: Optional[float] = None
    level: Optional[str] = None
    confidence: float = 0.5
    evidence: str = ""


class ExperienceItem(BaseModel):
    company: Optional[str] = None
    designation: Optional[str] = None
    start_date: Optional[str] = None  # ISO
    end_date: Optional[str] = None
    precision: str = "month"
    is_current: bool = False
    is_internship: bool = False
    responsibilities: str = ""
    confidence: float = 0.5
    evidence: str = ""


class SkillItem(BaseModel):
    name: str
    canonical: str
    category: Optional[str] = None
    source_type: str = "explicit"
    confidence: float = 0.9
    evidence: str = ""


class CandidateRecord(BaseModel):
    meta: dict = Field(default_factory=dict)
    personal: dict[str, FieldValue] = Field(default_factory=dict)
    education: list[EducationItem] = Field(default_factory=list)
    experience: list[ExperienceItem] = Field(default_factory=list)
    experience_summary: dict = Field(default_factory=dict)
    skills: list[SkillItem] = Field(default_factory=list)
    projects: list[dict] = Field(default_factory=list)
    certifications: list[dict] = Field(default_factory=list)
    quality_flags: dict = Field(default_factory=dict)
    conflicts: list[dict] = Field(default_factory=list)
