"""Typed public Jobylon JobPosting fields; extra schema.org fields are ignored."""

from __future__ import annotations

from pydantic import BaseModel, field_validator


class CountryName(BaseModel):
    name: str | None = None
    identifier: str | None = None


class Address(BaseModel):
    addressLocality: str | None = None
    addressRegion: str | None = None
    streetAddress: str | None = None
    addressCountry: str | CountryName | None = None


class Place(BaseModel):
    address: Address


class Organization(BaseModel):
    name: str | None = None
    sameAs: str | None = None
    logo: str | None = None


class Posting(BaseModel):
    title: str
    description: str | None = None
    datePosted: str | None = None
    validThrough: str | None = None
    hiringOrganization: Organization | None = None
    jobLocation: list[Place] = []
    jobLocationType: str | None = None
    employmentType: list[str] = []

    @field_validator("jobLocation", "employmentType", mode="before")
    @classmethod
    def one_or_many(cls, value: object) -> object:
        if value is None:
            return []
        return value if isinstance(value, list) else [value]
