#!/usr/bin/env python3
"""Regression tests: Spinnaker service accounts must not hold project-wide impersonation roles."""
import glob
import os
import unittest

import hcl2

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SA_MODULE_SOURCE = "./modules/gcp-service-account"
IMPERSONATION_ROLES = {
    "roles/iam.serviceAccountTokenCreator",
    "roles/iam.serviceAccountKeyAdmin",
    "roles/iam.serviceAccountUser",
    "roles/iam.serviceAccountAdmin",
    "roles/iam.workloadIdentityUser",
}


def load(path):
    with open(os.path.join(REPO_ROOT, path)) as f:
        return hcl2.load(f)


def blocks(doc, kind):
    for entry in doc.get(kind, []):
        for name, body in entry.items():
            yield name, body


def resources(doc, resource_type):
    for entry in doc.get("resource", []):
        for name, body in entry.get(resource_type, {}).items():
            yield name, body


def sa_modules():
    for path in glob.glob(os.path.join(REPO_ROOT, "**", "*.tf"), recursive=True):
        with open(path) as f:
            doc = hcl2.load(f)
        for name, body in blocks(doc, "module"):
            if body.get("source") == SA_MODULE_SOURCE:
                yield os.path.relpath(path, REPO_ROOT), name, body


MAIN = load("spinnaker/main.tf")
MODULES = dict(blocks(MAIN, "module"))
LOCALS = {k: v for entry in MAIN.get("locals", []) for k, v in entry.items()}
HALYARD_CLUSTER_SA_ROLES = {"roles/iam.serviceAccountUser", "roles/iam.serviceAccountTokenCreator"}


class ProjectLevelImpersonationTest(unittest.TestCase):
    def test_onboarding_sa_has_no_project_level_impersonation_roles(self):
        roles = set(MODULES["spinnaker_onboarding_service_account"]["roles"])
        self.assertFalse(roles & IMPERSONATION_ROLES)

    def test_onboarding_token_creator_is_scoped_to_itself(self):
        self_roles = MODULES["spinnaker_onboarding_service_account"].get("self_roles", [])
        self.assertIn("roles/iam.serviceAccountTokenCreator", self_roles)

    def test_halyard_sa_has_no_project_level_impersonation_roles(self):
        roles = set(MODULES["halyard_service_account"]["roles"])
        self.assertFalse(roles & IMPERSONATION_ROLES)

    def test_halyard_sa_has_no_key_admin(self):
        halyard = MODULES["halyard_service_account"]
        granted = set(halyard["roles"]) | set(halyard.get("self_roles", []))
        for _, body in resources(MAIN, "google_service_account_iam_member"):
            if "module.halyard_service_account" in str(body.get("member")):
                granted.add(str(body.get("role")))
        granted |= set(LOCALS.get("halyard_cluster_sa_roles", []))
        self.assertNotIn("roles/iam.serviceAccountKeyAdmin", granted)
        self.assertFalse(any("serviceAccountKeyAdmin" in r for r in granted))

    def test_halyard_impersonation_is_scoped_to_cluster_service_accounts(self):
        grants = [
            body
            for _, body in resources(MAIN, "google_service_account_iam_member")
            if "module.halyard_service_account" in str(body.get("member"))
        ]
        self.assertTrue(grants)
        for body in grants:
            self.assertIn("module.k8s.service_account_name_map", body["service_account_id"])
            self.assertEqual(body["for_each"], "${local.halyard_cluster_sa_grants}")
            self.assertEqual(body["role"], "${each.value.role}")
        self.assertEqual(set(LOCALS["halyard_cluster_sa_roles"]), HALYARD_CLUSTER_SA_ROLES)
        grants_expr = LOCALS["halyard_cluster_sa_grants"]
        self.assertIn("keys(module.k8s.service_account_name_map)", grants_expr)
        self.assertIn("local.halyard_cluster_sa_roles", grants_expr)

    def test_no_sa_module_passes_impersonation_roles_at_project_level(self):
        for path, name, body in sa_modules():
            with self.subTest(module=f"{path}:{name}"):
                self.assertFalse(set(body.get("roles", [])) & IMPERSONATION_ROLES)

    def test_cluster_service_accounts_get_no_project_level_impersonation_roles(self):
        # module.k8s grants each of these on the project via google_project_iam_member.iam (role = each.value.role).
        self.assertFalse(set(MODULES["k8s"]["service_account_iam_roles"]) & IMPERSONATION_ROLES)

    def test_no_project_iam_member_grants_impersonation_roles(self):
        for path in glob.glob(os.path.join(REPO_ROOT, "**", "*.tf"), recursive=True):
            with open(path) as f:
                doc = hcl2.load(f)
            for name, body in resources(doc, "google_project_iam_member"):
                with self.subTest(resource=f"{os.path.relpath(path, REPO_ROOT)}:{name}"):
                    self.assertNotIn(body.get("role"), IMPERSONATION_ROLES)


class ServiceAccountModuleTest(unittest.TestCase):
    def test_self_roles_are_bound_on_the_service_account_not_the_project(self):
        doc = load("spinnaker/modules/gcp-service-account/gcp-service-account.tf")
        self_roles = dict(resources(doc, "google_service_account_iam_member"))["self_roles"]
        self.assertEqual(self_roles["service_account_id"], "${google_service_account.service_account.name}")
        self.assertEqual(self_roles["member"], "serviceAccount:${google_service_account.service_account.email}")
        self.assertEqual(self_roles["for_each"], "${{for r in var.self_roles : r => r}}")
        self.assertEqual(self_roles["role"], "${each.key}")
        for _, body in resources(doc, "google_project_iam_member"):
            self.assertNotIn("self_roles", str(body.get("for_each")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
