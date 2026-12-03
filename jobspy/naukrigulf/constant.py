from jobspy.model import JobType

jobs_per_page = 30

headers = {
    "appid": "205",
    "systemid": "2323",
    "clientid": "desktop",
    "client-type": "desktop",
    "device-type": "desktop",
    "accept": "application/json",
    "accept-format": "strict",
    "accept-language": "ENGLISH",
    "version": "v1",
}

place_levels = {"country": 0, "state": 1, "city": 2}
place_params: dict[str, str | int] = {
    "category": "ngLocation",
    "application": "jobseeker",
    "appId": 2051,
    "algo": "default",
    "resultField": "name,type,id",
    "filter": '{"tagTwo":"2"}',
    "limit": 10,
    "ngCategoryMerge": "false",
    "version": "2.0.0",
    "edge": 1,
}

job_type_labels = {
    "FULL_TIME": JobType.FULL_TIME,
    "PART_TIME": JobType.PART_TIME,
    "CONTRACT": JobType.CONTRACT,
    "TEMPORARY": JobType.TEMPORARY,
    "INTERNSHIP": JobType.INTERNSHIP,
    "VOLUNTEER": JobType.VOLUNTEER,
}
