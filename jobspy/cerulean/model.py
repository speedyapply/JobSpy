from html import escape
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field


class Brand(BaseModel):
    name: str
    url: str
    logoUrl: str | None = None


class Job(BaseModel):
    slug: str = Field(min_length=1)
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    brand: Brand
    city: str
    region: str
    country: str
    employmentType: str
    seniorityLevel: str
    department: str
    industry: str
    datePosted: AwareDatetime | None = None
    description: str | None = None
    summary: str | None = None


class ApiWarning(BaseModel):
    message: str
    suggestions: list[str] = []


class JobSearch(BaseModel):
    results: list[dict[str, object]]
    hasMore: bool
    offset: int
    indexBuiltAt: AwareDatetime | None = None
    warnings: list[ApiWarning] = []


class Pay(BaseModel):
    min: float | None = None
    max: float | None = None
    currency: str | None = None
    period: str | None = None
    text: str | None = None


class JobDetails(BaseModel):
    status: Literal["open", "closed"]
    description: str | None = None
    responsibilities: list[str] = []
    qualifications: list[str] = []
    education: str | None = None
    experience: str | None = None
    skills: list[str] = []
    languages: list[str] = []
    benefits: str | None = None
    employerOverview: str | None = None
    culture: str | None = None
    address: str | None = None
    compensation: Pay | None = None
    warnings: list[ApiWarning] = []

    def description_html(self, excerpt: str | None) -> str | None:
        # The API supplies plain text. Escape it before passing it to JobSpy's
        # shared HTML, Markdown and plain-text converters.
        text = self.description or excerpt
        paragraphs = [f"<p>{escape(text)}</p>"] if text else []
        for label, content in (
            ("Responsibilities", self.responsibilities),
            ("Qualifications", self.qualifications),
            ("Education", self.education),
            ("Experience", self.experience),
            ("Skills", self.skills),
            ("Languages", self.languages),
            ("Benefits", self.benefits),
            ("Compensation", self.compensation.text if self.compensation else None),
            ("Culture", self.culture),
            ("Workplace address", self.address),
        ):
            if not content:
                continue
            paragraphs.append(f"<h3>{label}</h3>")
            if isinstance(content, str):
                paragraphs.append(f"<p>{escape(content)}</p>")
            else:
                items = "".join(f"<li>{escape(item)}</li>" for item in content)
                paragraphs.append(f"<ul>{items}</ul>")
        return "".join(paragraphs) or None
