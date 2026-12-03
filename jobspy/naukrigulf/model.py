from pydantic import AliasPath, BaseModel, Field, field_validator


class Company(BaseModel):
    name: str | None = None
    url: str | None = None
    profile: str | None = None


class Experience(BaseModel):
    min: str | None = None
    max: str | None = None


class Job(BaseModel):
    jobId: str
    designation: str
    jdURL: str
    location: str | None = None
    company: Company = Field(default_factory=Company)
    experience: Experience | None = None
    latestPostedDate: int | None = None
    description: str | None = None
    vacancies: int | None = None
    keywords: str | None = None
    logoUrl: str | None = None
    tELogoUrl: str | None = None
    email: str | None = None
    isEasyApply: bool | None = None
    isConfidentialCompany: bool | None = None

    @field_validator("latestPostedDate", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if value == "" else value


class JobSearch(BaseModel):
    totalJobsCount: int = 0
    jobs: list[dict[str, object]] | None = None


class PostedSalary(BaseModel):
    currency: str | None = None
    minValue: float | None = None
    maxValue: float | None = None


class CompensationDetail(BaseModel):
    isCtcHidden: bool | None = None
    vacancies: int | None = None
    postedSalary: PostedSalary | None = None


class Contact(BaseModel):
    streetAddress: str | None = None
    email: str | None = None
    isEmailHidden: bool | None = None
    website: str | None = None


class OtherDetail(BaseModel):
    isWebJob: bool | None = None
    applyUrl: str | None = None


class JobDetails(BaseModel):
    description: str | None = None
    industryType: str | None = None
    functionalArea: str | None = None
    employmentTypeKey: str | None = None
    locationType: str | None = None
    locationTypeKey: str | None = None
    company: Company = Field(default_factory=Company)
    compensation: CompensationDetail = Field(default_factory=CompensationDetail)
    contact: Contact = Field(default_factory=Contact)
    other: OtherDetail = Field(default_factory=OtherDetail)


class Place(BaseModel):
    name: list[str]
    type: str


class Places(BaseModel):
    title: list[Place] = Field(
        default_factory=list, validation_alias=AliasPath("resultList", "title")
    )
