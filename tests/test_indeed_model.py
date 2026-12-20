from jobspy.indeed.model import Job

def payload(**overrides):
    data = {
        "key": "1", "title": "AI Engineer", "sourceEmployerName": "Acme",
        "dateOnIndeed": 0, "description": {"html": "<p>x</p>"},
        "employer": None, "location": {}, "recruit": {"viewJobUrl": None},
        "attributes": [],
        "compensation": {"baseSalary": None, "currencyCode": None, "estimated": None},
    }
    data.update(overrides)
    return data

def test_empty_recruit_does_not_drop_job():
    assert Job.model_validate(payload(recruit={})).viewJobUrl is None

def test_missing_recruit_does_not_drop_job():
    data = payload(); del data["recruit"]
    assert Job.model_validate(data).viewJobUrl is None

def test_empty_description_does_not_drop_job():
    assert Job.model_validate(payload(description={})).html is None
