import pytest

from jobspy.indeed.model import Job


def payload(**overrides):
    data = {
        "key": "1",
        "title": "AI Engineer",
        "sourceEmployerName": "Acme",
        "dateOnIndeed": 0,
        "description": {"html": "<p>x</p>"},
        "employer": None,
        "location": {},
        "recruit": {"viewJobUrl": "https://acme.example/jobs/1"},
        "attributes": [],
        "compensation": {"baseSalary": None, "currencyCode": None, "estimated": None},
    }
    return data | overrides


@pytest.mark.parametrize("recruit", [None, {}, {"viewJobUrl": None}])
def test_job_without_apply_url_is_kept(recruit):
    assert Job.model_validate(payload(recruit=recruit)).viewJobUrl is None


@pytest.mark.parametrize("description", [None, {}, {"html": None}])
def test_job_without_description_is_kept(description):
    assert Job.model_validate(payload(description=description)).html is None


def test_present_values_are_read():
    job = Job.model_validate(payload())
    assert job.viewJobUrl == "https://acme.example/jobs/1"
    assert job.html == "<p>x</p>"
