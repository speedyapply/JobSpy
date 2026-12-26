"""Offline matching and duplicate-safety checks for the scheduled job pipeline."""

import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import daily_job_search as daily  # noqa: E402


class DailySearchTests(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads(
            (ROOT / "tests/fixtures/daily-search-profile.json").read_text()
        )
        self.profile["seed_issue_index"] = "/nonexistent/seed.md"
        self.job = {
            "title": "Research Scientist, LLM Post-Training",
            "company": "Example Lab",
            "location": "Paris, France",
            "job_url": "https://example.com/careers/123",
            "description": (
                "Research on large language models, supervised fine-tuning, GRPO, "
                "reinforcement learning, tool use and multi-step agent reasoning. "
                "Build rigorous evaluation and model-training pipelines."
            ),
            "job_type": "fulltime",
            "date_posted": "2026-12-24",
        }

    def assess(self, **updates):
        return daily.assess(self.job | updates, self.profile, date(2026, 12, 24))

    def test_keep_complete_duplicate_and_accept_substantive_updates(self):
        for description in (None, "short", self.job["description"] + " Updated"):
            later = dict(self.job, description=description)
            records = list(
                daily.best_records([{"job": self.job}, {"job": later}], self.profile)
            )
            self.assertEqual(len(records), 1)
            self.assertEqual(
                records[0]["job"],
                later if description and "Updated" in description else self.job,
            )

    def test_strong_post_training_match_and_europe_priority(self):
        result = self.assess()
        self.assertTrue(result["eligible"])
        self.assertTrue(result["preferred_region"])
        self.assertIn("reinforcement learning", result["topics"])

    def test_applied_roles_without_post_training_or_llm_wording(self):
        description = (
            "Build generative AI solutions with retrieval-augmented generation, "
            "RAG and LangGraph. Integrate tool calling into customer workflows. "
            "Use Python and PyTorch, maintain data pipelines and measure model "
            "evaluation results with product teams."
        )
        for title in [
            "AI Engineer",
            "Applied AI Scientist",
            "Forward Deployed Engineer",
            "Forward Deployment Engineer",
            "Agent Engineer",
            "Agent Scientist",
            "Generative AI Engineer",
            "AI Engineering Intern",
        ]:
            with self.subTest(title=title):
                result = self.assess(title=title, description=description)
                self.assertTrue(result["eligible"], result)
                self.assertNotIn("post-training", result["topics"])
                self.assertNotIn("reinforcement learning", result["topics"])

    def test_general_ml_research_with_transferable_skills_is_eligible(self):
        result = self.assess(
            title="AI Scientist",
            description=(
                "Research machine learning methods for healthcare using PyTorch "
                "and JAX. Build data pipelines and evaluation frameworks with "
                "careful ablations, reproducible experiments and documented "
                "model evaluation results."
            ),
        )
        self.assertTrue(result["eligible"], result)

    def test_ai_public_cloud_platforms_are_weak_matches(self):
        for platform in ["AWS", "Amazon Web Services", "Azure", "Google Cloud", "GCP"]:
            with self.subTest(platform=platform):
                result = self.assess(
                    title="Cloud Engineer",
                    description=(
                        f"Operate AI workloads on {platform}. Maintain cloud accounts "
                        "and production infrastructure, troubleshoot capacity limits, "
                        "automate deployments and collaborate with application teams "
                        "to improve service reliability."
                    ),
                )
                self.assertTrue(result["eligible"], result)
                self.assertEqual(result["match_tier"], "weak")
                self.assertGreaterEqual(result["score"], 2)
                self.assertLessEqual(result["score"], 5)

    def test_generic_cloud_and_container_tools_are_not_enough(self):
        for description in [
            "Operate AWS cloud accounts and Docker containers for enterprise web "
            "hosting. Use Terraform and Kubernetes to automate network deployments "
            "and coordinate with customer support teams on service reliability.",
            "Maintain Linux servers and Docker images. Update Bash scripts and "
            "monitor network configuration. Coordinate production web deployments "
            "and document procedures for the support team and new employees.",
            "Operate AWS accounts and Terraform infrastructure for distributed computing "
            "and web hosting. Take responsibility for AI-assisted coding and check "
            "generated code. Maintain support documentation and deployment scripts.",
        ]:
            with self.subTest(description=description):
                self.assertFalse(
                    self.assess(title="Cloud Engineer", description=description)[
                        "eligible"
                    ]
                )

    def test_compute_cluster_roles_can_match_without_llm_words(self):
        result = self.assess(
            title="HPC Cluster Administrator",
            description=(
                "Operate large-scale compute clusters using SLURM. Schedule GPU "
                "training jobs and maintain Linux images, monitor queue utilization, "
                "investigate node failures and help research teams run experiments "
                "across multiple compute nodes."
            ),
        )
        self.assertTrue(result["eligible"], result)
        self.assertEqual(result["match_tier"], "weak")
        self.assertIn("large-scale compute clusters", result["topics"])

    def test_infrastructure_role_stays_weak_despite_many_core_keywords(self):
        result = self.assess(
            title="AI Infrastructure Engineer",
            description=self.job["description"]
            + " Operate AWS GPU clusters with SLURM.",
        )
        self.assertTrue(result["eligible"], result)
        self.assertEqual(result["match_tier"], "weak")
        self.assertLessEqual(result["score"], 5)
        self.assertGreater(result["core_score"], result["score"])
        research = self.assess(
            description=self.job["description"] + " Run experiments on AWS."
        )
        self.assertEqual(research["match_tier"], "strong")

    def test_weak_infrastructure_respects_employment_and_detail_filters(self):
        description = (
            "Support AI cloud workloads on AWS and Azure. Operate GPU clusters "
            "with SLURM and Docker, schedule training jobs and help researchers "
            "improve utilization. Investigate service failures and automate "
            "operational processes using Bash."
        )
        self.assertFalse(
            self.assess(
                title="Cloud Engineer", description=description, job_type="contract"
            )["eligible"]
        )
        intern = self.assess(
            title="AI Cloud Intern", description=description, job_type="contract"
        )
        self.assertTrue(intern["eligible"], intern)
        self.assertEqual(intern["match_tier"], "weak")
        self.assertFalse(
            self.assess(title="Cloud Engineer", description="AWS AI workloads")[
                "eligible"
            ]
        )

    def test_strong_tier_ranks_ahead_of_weak_preferred_region(self):
        strong = {
            "assessment": {
                "score": 6,
                "match_tier": "strong",
                "preferred_region": False,
            }
        }
        weak = {
            "assessment": {"score": 5, "match_tier": "weak", "preferred_region": True}
        }
        self.assertEqual(
            sorted([weak, strong], key=daily.candidate_rank, reverse=True)[0], strong
        )

    def test_forward_deployed_conventional_software_is_not_enough(self):
        result = self.assess(
            title="Forward Deployed Engineer",
            description=(
                "Deploy customer networking software and maintain dashboards. "
                "Investigate production incidents, database failures and shell "
                "scripts. Work with customers to improve uptime and monitor "
                "network configuration changes."
            ),
        )
        self.assertFalse(result["eligible"])
        # An AI label alone, without matching technical topics, also falls short.
        result = self.assess(
            title="AI Engineer",
            description="Manage AI vendor contracts and slide presentations. " * 5,
        )
        self.assertFalse(result["eligible"])

    def test_ai_intern_title_and_nonintern_type_review_are_preserved(self):
        result = self.assess(title="AI Intern", job_type="contract")
        self.assertTrue(result["eligible"], result)
        self.assertEqual(result["track"], "Internship")
        self.assertFalse(self.assess(title="AI Engineer", job_type="")["eligible"])

    def test_role_matrix_covers_each_market_without_type_restrictions(self):
        searches = daily.configured_searches(self.profile)
        matrix = self.profile["role_searches"]
        self.assertEqual(
            len(searches),
            len(self.profile["searches"])
            + len(matrix["roles"]) * len(matrix["markets"]),
        )
        for market in matrix["markets"]:
            terms = {
                spec["settings"]["search_term"]
                for spec in searches
                if spec["id"].startswith(f"role-{market['id']}-")
            }
            self.assertTrue(
                {
                    "AI scientist",
                    "AI engineer",
                    "forward deployed engineer",
                    "agent engineer",
                    "agent scientist",
                }.issubset(terms)
            )
        self.assertTrue(all("job_type" not in spec["settings"] for spec in searches))

    def test_duplicate_search_ids_fail_before_collecting(self):
        duplicate = self.profile["searches"][0]
        self.profile["searches"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "Search IDs must be unique"):
            daily.configured_searches(self.profile)

    def test_search_ids_cannot_write_outside_run_directory(self):
        self.profile["searches"][0]["id"] = "../outside"
        with self.assertRaisesRegex(ValueError, "safe file names"):
            daily.configured_searches(self.profile)

    def test_optional_candidate_and_linear_fields_can_be_omitted(self):
        for field in ["resume_path", "candidate_availability", "seed_issue_index"]:
            self.profile.pop(field, None)
        for field in ["project_id", "assignee_id", "template_id"]:
            self.profile["linear"][field] = ""
        body = daily.payload(
            self.job, self.assess(), self.profile, "id", "marker", "2026-12-24"
        )
        self.assertNotIn("projectId", body)
        self.assertNotIn("assigneeId", body)
        self.assertNotIn("templateId", body)
        self.assertIn("Prepare an application", body["description"])
        self.assertEqual(daily.seed_keys(self.profile), set())

    def test_unconfigured_example_never_reaches_linear(self):
        example = json.loads((ROOT / "config/daily-search.example.json").read_text())

        class Fake:
            def existing(self, team_id):
                raise AssertionError(
                    "Destination must be validated before any API call"
                )

        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with self.assertRaisesRegex(ValueError, "Set linear.team_id"):
                daily.publish([], example, state, Fake())
            self.assertFalse(state.exists())

    def test_environment_key_needs_no_credentials_file(self):
        self.profile.pop("credentials_file", None)
        with patch.dict(
            "os.environ", {"LINEAR_API_KEY": "synthetic-test-value"}, clear=True
        ):
            self.assertEqual(daily.read_key(self.profile), "synthetic-test-value")

    def test_partial_publication_keeps_queue_and_recovers_on_next_run(self):
        attempts = []
        committed = []

        class Fake:
            fail = True

            def existing(self, team_id):
                return [
                    {"id": i["id"], "title": "Example", "description": ""}
                    for i in committed
                ]

            def create(self, payload):
                attempts.append(payload["id"])
                if len(committed) == 1 and self.fail:
                    raise TimeoutError("Simulated publication failure")
                issue = {"id": payload["id"], "identifier": "JOB-TEST"}
                committed.append(issue)
                return issue

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.profile["output_directory"] = str(root / "output")
            config = root / "profile.json"
            config.write_text(json.dumps(self.profile))
            input_path = root / "jobs.json"
            strong = self.job | {"date_posted": date.today().isoformat()}
            weak = strong | {
                "company": "Other Lab",
                "title": "AI Cloud Engineer",
                "job_url": "https://example.com/weak",
                "description": strong["description"] + " AWS GPU clusters.",
            }
            input_path.write_text(json.dumps([strong, weak]))
            args = argparse.Namespace(
                config=config, input=input_path, collect=False, run=True
            )
            client = Fake()
            with (
                patch.object(daily, "Linear", return_value=client),
                patch.dict("os.environ", {"LINEAR_API_KEY": "synthetic-test-value"}),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(daily.run(args), 1)
                output = root / "output"
                first = json.loads((output / "latest-summary.json").read_text())
                self.assertEqual(len(first["created"]), 1)
                self.assertEqual(
                    len(json.loads((output / "pending-candidates.json").read_text())), 1
                )
                client.fail = False
                input_path.write_text("[]")
                self.assertEqual(daily.run(args), 0)
            self.assertEqual(len(committed), 2)
            self.assertEqual(attempts[1], attempts[2])
            self.assertEqual(
                json.loads((output / "pending-candidates.json").read_text()), []
            )

    def test_law_abbreviation_and_sales_false_positives(self):
        self.assertFalse(self.assess(title="Graduate Paralegal LLM")["eligible"])
        self.assertFalse(self.assess(title="Sales Engineer LLM")["eligible"])

    def test_missing_description_and_unknown_employment_need_review(self):
        self.assertFalse(self.assess(description="")["eligible"])
        self.assertFalse(self.assess(job_type="")["eligible"])

    def test_contract_not_treated_as_permanent_but_intern_is_allowed(self):
        self.assertFalse(self.assess(job_type="contract")["eligible"])
        self.assertTrue(
            self.assess(title="LLM Research Intern", job_type="contract")["eligible"]
        )

    def test_old_postings_and_unmatched_specializations(self):
        self.assertFalse(self.assess(date_posted="2026-01-01")["eligible"])
        self.assertFalse(
            self.assess(title="Principal LLM Research Scientist")["eligible"]
        )
        self.assertFalse(
            self.assess(title="AI4Engineering Research Intern")["eligible"]
        )

    def test_tracking_query_removed_but_job_identifiers_preserved(self):
        self.assertEqual(
            daily.canonical_url("https://uk.indeed.com/viewjob?jk=abc&from=search"),
            "https://www.indeed.com/viewjob?jk=abc",
        )
        self.assertNotEqual(
            daily.canonical_url("https://www.indeed.com/viewjob?jk=abc"),
            daily.canonical_url("https://www.indeed.com/viewjob?jk=def"),
        )
        self.assertEqual(
            daily.canonical_url(
                "https://www.linkedin.com/jobs/view/research-123?trk=a"
            ),
            "https://www.linkedin.com/jobs/view/123",
        )

    def test_existing_template_body_matches_cross_board_copy(self):
        issue = {
            "title": "[Example Lab] Research Scientist, LLM Post-Training",
            "description": "**Role:** Research Scientist, LLM Post-Training\n"
            "**Location:** Paris, A8, France\nhttps://other.example/job/456",
        }
        self.assertTrue(daily.existing_keys(issue) & daily.job_keys(self.job))

    def test_token_never_in_issue_payload(self):
        body = daily.payload(
            self.job, self.assess(), self.profile, "id", "marker", "2026-12-24"
        )
        self.assertEqual(body["templateId"], self.profile["linear"]["template_id"])
        self.assertIn("Not submitted", body["description"])
        self.assertNotIn("LINEAR_API_KEY", json.dumps(body))
        self.assertTrue(body["description"].startswith("#### Matching Score\n"))
        self.assertIn("Strong match", body["description"].split("#### Company")[0])

    def test_weak_ticket_score_is_first_and_mentions_skill_gaps(self):
        job = self.job | {
            "title": "AI Cloud Engineer",
            "description": self.job["description"]
            + " AWS GPU clusters and Kubernetes.",
        }
        assessment = daily.assess(job, self.profile, date(2026, 12, 24))
        result = daily.payload(
            job, assessment, self.profile, "id", "marker", "2026-12-24"
        )
        top = result["description"].split("#### Company")[0]
        self.assertIn(f"{assessment['score']} points — Weak match", top)
        self.assertIn("not a percentage", top)
        self.assertIn(
            "Kubernetes and Terraform experience is not established",
            result["description"],
        )

    def test_reserved_weak_slots_do_not_displace_all_strong_matches(self):
        class Fake:
            def existing(self, team_id):
                return []

            def create(self, payload):
                return {"id": payload["id"], "identifier": "JOB-TEST"}

        self.profile["max_new_issues"] = 3
        strong = [
            self.job
            | {"company": f"Strong {i}", "job_url": f"https://example.com/strong/{i}"}
            for i in range(3)
        ]
        weak = [
            self.job
            | {
                "company": f"Weak {i}",
                "job_url": f"https://example.com/weak/{i}",
                "title": "AI Cloud Engineer",
                "description": self.job["description"] + " AWS GPU clusters.",
            }
            for i in range(3)
        ]
        items = [
            {
                "job": job,
                "assessment": daily.assess(job, self.profile, date(2026, 12, 24)),
            }
            for job in weak + strong
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = daily.publish(
                items, self.profile, Path(directory) / "state.json", Fake()
            )
        self.assertEqual(len(result), 3)
        created = [item for item in items if item.get("publication") == "created"]
        self.assertEqual(
            sum(i["assessment"]["match_tier"] == "weak" for i in created), 2
        )
        self.assertEqual(created[0]["assessment"]["match_tier"], "strong")

    def test_remote_duplicates_including_canceled_are_not_created(self):
        class Fake:
            def existing(self, team_id):
                return [{"id": "old", "title": "old", "description": self_url}]

            def create(self, payload):
                raise AssertionError("Duplicate should never be created")

        self_url = self.job["job_url"]
        with tempfile.TemporaryDirectory() as directory:
            results = daily.publish(
                [{"job": self.job, "assessment": self.assess()}],
                self.profile,
                Path(directory) / "state.json",
                Fake(),
            )
        self.assertEqual(results, [])

    def test_mutation_timeout_reuses_same_uuid_on_next_run(self):
        attempts = []

        class Fake:
            def existing(self, team_id):
                return []

            def create(self, payload):
                attempts.append(payload["id"])
                raise TimeoutError("Simulated timeout")

        item = {"job": self.job, "assessment": self.assess()}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            for _ in range(2):
                with self.assertRaises(TimeoutError):
                    daily.publish([item], self.profile, state, Fake())
            self.assertEqual(len(json.loads(state.read_text())), 1)
        self.assertEqual(attempts[0], attempts[1])

    def test_committed_timeout_is_reconciled_without_another_mutation(self):
        created_id = []

        class Fake:
            def existing(self, team_id):
                if created_id:
                    return [
                        {"id": created_id[0], "title": "Example", "description": ""}
                    ]
                return []

            def create(self, payload):
                if created_id:
                    raise AssertionError("Must reconcile earlier committed mutation")
                created_id.append(payload["id"])
                raise TimeoutError("Response lost after commit")

        item = {"job": self.job, "assessment": self.assess()}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with self.assertRaises(TimeoutError):
                daily.publish([item], self.profile, state, Fake())
            self.assertEqual(daily.publish([item], self.profile, state, Fake()), [])

    def test_daily_cap_preserves_unpublished_candidates(self):
        class Fake:
            def existing(self, team_id):
                return []

            def create(self, payload):
                return {"id": payload["id"], "identifier": "JOB-TEST"}

        self.profile["max_new_issues"] = 1
        other = self.job | {"job_url": "https://example.com/999", "company": "Other"}
        items = [
            {
                "job": job,
                "assessment": daily.assess(job, self.profile, date(2026, 12, 24)),
            }
            for job in [self.job, other]
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = daily.publish(
                items, self.profile, Path(directory) / "state.json", Fake()
            )
        self.assertEqual(len(result), 1)
        self.assertIn("daily creation cap", items[1]["publication"])

    def test_missing_credentials_fail_without_exposing_other_config(self):
        self.profile["credentials_file"] = "/nonexistent/credentials.env"
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "LINEAR_API_KEY is missing"):
                daily.read_key(self.profile)


if __name__ == "__main__":
    unittest.main()
