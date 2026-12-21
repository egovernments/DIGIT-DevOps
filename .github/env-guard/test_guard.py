"""Unit tests for env-guard. Run: python3 -m pytest .github/env-guard -q"""
import copy
import os
import subprocess
import textwrap

import pytest
import yaml

from guard import Guard, Repo, expand, mem_bytes, cpu_milli

HERE = os.path.dirname(os.path.abspath(__file__))
POLICY = yaml.safe_load(open(os.path.join(HERE, "policy.yaml")))

ENV = "deploy-as-code/helm/environments/digit-3.0/core-3.0.yaml"
KARGO = "deploy-as-code/helm/charts/kargo/config/projects/core-3-0.yaml"
APPSET = "deploy-as-code/helm/charts/argo-cd/unified-dev/egov/egov-app-set-core.yaml"
DEV = "deploy-as-code/helm/environments/unified-dev.yaml"
BASE_DEV = "account:\n  image:\n    tag: master-aaaaaaa\nbilling:\n  image:\n    tag: master-bbbbbbb\n"

BASE_ENV = """
global:
  namespace: core-3-0
  domain: unified-dev.digit.org
cluster-configs:
  configmaps:
    egov-service-host:
      data:
        account: http://account.core-3-0:8080/
account:
  replicas: 1
  memory_limits: 512Mi
  memory_requests: 256Mi
  cpu_limits: 300m
  cpu_requests: 50m
  ingress:
    enabled: true
    zuul: true
  initContainers:
    dbMigration:
      enabled: true
  extraEnv:
    app: |
      - name: EGOV_MDMS_HOST
        valueFrom:
          configMapKeyRef: {name: egov-service-host, key: mdms}
      - name: FEATURE_X
        value: "false"
  hosts: [a, b]
billing:
  replicas: 1
  ingress:
    enabled: true
    gateway: true
"""

BASE_KARGO = """
kargo:
  project: core-3-0
  argocd: {project: core-3-0-project, namespace: core-3-0, layout: common}
  stages:
    - {name: dev, branch: unified-dev, envFile: deploy-as-code/helm/environments/unified-dev.yaml}
  services:
    - name: account
      chart: account
      dbMigration: true
      freightCreationPolicy: Manual
      interval: 5m0s
"""

BASE_APPSET = """
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata: {name: core}
spec:
  generators:
    - list:
        elements:
          - name: account
          - name: billing
  template:
    spec: {project: egov-project}
"""


def sh(cwd, *args):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    sh(tmp_path, "git", "init", "-q", "-b", "unified-dev")
    sh(tmp_path, "git", "config", "user.email", "t@example.org")
    sh(tmp_path, "git", "config", "user.name", "t")

    def write(files):
        for path, text in files.items():
            full = tmp_path / path
            if text is None:
                full.unlink()
                continue
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(textwrap.dedent(text))
        sh(tmp_path, "git", "add", "-A")
        sh(tmp_path, "git", "commit", "-q", "-m", "c", "--allow-empty")
        return sh(tmp_path, "git", "rev-parse", "HEAD")

    base = write({ENV: BASE_ENV, KARGO: BASE_KARGO, APPSET: BASE_APPSET, DEV: BASE_DEV})

    def judge(files, branch="unified-dev", policy=None):
        sh(tmp_path, "git", "checkout", "-q", base)
        sh(tmp_path, "git", "checkout", "-q", "-B", "pr")
        head = write(files)
        return Guard(Repo(str(tmp_path)), policy or POLICY, branch, base, head).run()

    return judge


def edit(text, **replace):
    d = yaml.safe_load(BASE_ENV)
    for dotted, value in replace.items():
        keys = dotted.split("__")
        cur = d
        for k in keys[:-1]:
            cur = cur.setdefault(k, {})
        if value is None:
            cur.pop(keys[-1], None)
        else:
            cur[keys[-1]] = value
    return yaml.safe_dump(d, sort_keys=False)


def rules(res, level=None):
    return {f.rule for f in res.findings if level is None or f.level == level}


# ---- quantities -------------------------------------------------------------------

def test_quantities():
    assert mem_bytes("512Mi") == 512 * 1024**2
    assert mem_bytes("1Gi") == 1024**3
    assert cpu_milli("200m") == 200 and cpu_milli("1") == 1000 and cpu_milli("0.5") == 500


def test_expand_embedded_yaml():
    out = expand({"extraEnv": {"app": "- name: A\n  value: '1'\n"}})
    assert out["extraEnv"]["app"] == [{"name": "A", "value": "1"}]


# ---- resources ----------------------------------------------------------------------

def test_memory_increase_within_limit_is_auto(repo):
    res = repo({ENV: edit(BASE_ENV, account__memory_limits="1Gi")})  # +512Mi
    assert res.verdict == "auto", res.findings


def test_memory_increase_over_limit_needs_devops(repo):
    res = repo({ENV: edit(BASE_ENV, account__memory_limits="1100Mi")})
    assert res.verdict == "devops" and "resource-increase" in rules(res, "devops")


def test_cpu_increase_over_200m_needs_devops(repo):
    res = repo({ENV: edit(BASE_ENV, account__cpu_limits="600m")})
    assert "resource-increase" in rules(res, "devops")


def test_replicas_multiply_the_increase(repo):
    res = repo({ENV: edit(BASE_ENV, account__replicas=2)})  # CPU limit 300m -> 2 x 300m = +300m
    assert "resource-increase" in rules(res, "devops")
    res = repo({ENV: edit(BASE_ENV, account__replicas=2, account__cpu_limits="150m")})  # +512Mi, +0 CPU
    assert res.verdict == "auto", res.findings
    res = repo({ENV: edit(BASE_ENV, account__replicas=2, account__memory_limits="768Mi")})  # +1Gi
    assert "resource-increase" in rules(res, "devops")


def test_request_above_limit_fails(repo):
    res = repo({ENV: edit(BASE_ENV, account__memory_requests="768Mi")})
    assert res.verdict == "fail"


def test_heap_at_memory_limit_fails(repo):
    res = repo({ENV: edit(BASE_ENV, account__heap="-Xmx512m -Xms512m")})
    assert res.verdict == "fail"


def test_large_decrease_needs_devops(repo):
    res = repo({ENV: edit(BASE_ENV, account__memory_limits="200Mi", account__memory_requests="128Mi")})
    assert "resource-decrease" in rules(res, "devops")


def test_ceiling_needs_devops(repo):
    res = repo({ENV: edit(BASE_ENV, billing__memory_limits="3Gi", billing__memory_requests="256Mi")})
    assert "ceiling" in rules(res, "devops")


# ---- config ---------------------------------------------------------------------------

def test_plain_env_var_change_is_auto_on_dev(repo):
    text = BASE_ENV.replace('value: "false"', 'value: "true"')
    assert repo({ENV: text}).verdict == "auto"


def test_plain_env_var_change_needs_devops_on_strict_branch(repo):
    text = BASE_ENV.replace('value: "false"', 'value: "true"')
    pol = yaml.safe_load(yaml.safe_dump(POLICY))
    pol["branches"]["unified-dev"]["config_changes"] = "devops"
    assert repo({ENV: text}, policy=pol).verdict == "devops"


def test_auth_env_var_needs_devops(repo):
    text = BASE_ENV.replace("FEATURE_X", "KEYCLOAK_ENABLED")
    res = repo({ENV: text})
    assert "sensitive" in rules(res, "devops")


def test_ingress_annotation_needs_devops(repo):
    res = repo({ENV: edit(BASE_ENV, account__ingress__additionalAnnotations="nginx.ingress.kubernetes.io/whitelist-source-range: 0.0.0.0/0")})
    assert res.verdict == "devops"


def test_list_shrink_needs_devops(repo):
    res = repo({ENV: edit(BASE_ENV, account__hosts=["a"])})
    assert "list-shrink" in rules(res, "devops")


def test_global_needs_devops(repo):
    res = repo({ENV: edit(BASE_ENV, global__domain="evil.example.org")})
    assert "global" in rules(res, "devops")


def test_new_structural_key_needs_devops(repo):
    res = repo({ENV: edit(BASE_ENV, account__extraContainers=[{"name": "sidecar", "image": "x"}])})
    assert res.verdict == "devops"


def test_moving_tag_fails(repo):
    res = repo({ENV: edit(BASE_ENV, billing__image={"tag": "latest"})})
    assert res.verdict == "fail"


def test_plain_secret_in_values_fails(repo):
    res = repo({ENV: edit(BASE_ENV, account__clientSecret="Zr8q2LxP0vN4tW7yB1kD9mF3")})
    assert res.verdict == "fail"


def test_secret_name_reference_is_not_a_secret(repo):
    res = repo({ENV: edit(BASE_ENV, account__tokenSecret="dashboard-collector-unified-qa")})
    assert "secret" not in rules(res, "fail")


# ---- onboarding ---------------------------------------------------------------------

NEW_SVC = BASE_ENV + """
vc:
  replicas: 1
  ingress:
    enabled: true
    zuul: true
  initContainers:
    dbMigration:
      enabled: true
  vault-transit-server: http://vault.backbone-3-0:8200/v1/transit
"""

NEW_KARGO = BASE_KARGO + """
    - name: vc
      chart: vc
      dbMigration: true
      freightCreationPolicy: Manual
      interval: 5m0s
"""


def test_onboarding_following_pattern_is_auto(repo):
    host = NEW_SVC.replace("account: http://account.core-3-0:8080/",
                           "account: http://account.core-3-0:8080/\n        vc: http://vc.core-3-0:8080/")
    res = repo({ENV: host, KARGO: NEW_KARGO})
    assert res.verdict == "auto", [f for f in res.findings if f.level != "auto"]
    assert "vc" in res.onboarded


def test_onboarding_backbone_service_needs_devops(repo):
    res = repo({ENV: NEW_SVC.replace("\nvc:", "\nredis:")})
    assert "protected" in rules(res, "devops")


def test_onboarding_with_new_structure_needs_devops(repo):
    res = repo({ENV: NEW_SVC + "  persistence:\n    enabled: true\n"})
    assert res.verdict == "devops"


def test_onboarding_too_big_needs_devops(repo):
    res = repo({ENV: NEW_SVC + "  memory_limits: 2Gi\n  memory_requests: 1Gi\n"})
    assert "new-service-size" in rules(res, "devops")


def test_kargo_service_cluster_layout_needs_devops(repo):
    res = repo({KARGO: NEW_KARGO + "      deploy: {layout: cluster}\n"})
    assert res.verdict == "devops"


def test_kargo_project_settings_need_devops(repo):
    res = repo({KARGO: BASE_KARGO.replace("project: core-3-0\n", "project: core-3-0\n  envFileWrite: merge\n")})
    assert "kargo-project" in rules(res, "devops")


def test_appset_list_element_is_auto(repo):
    res = repo({APPSET: BASE_APPSET.replace("- name: billing", "- name: billing\n          - name: vc")})
    assert res.verdict == "auto"


def test_appset_template_change_needs_devops(repo):
    res = repo({APPSET: BASE_APPSET.replace("egov-project", "default")})
    assert res.verdict == "devops"


def test_host_entry_to_protected_namespace_needs_devops(repo):
    host = BASE_ENV.replace("account: http://account.core-3-0:8080/",
                            "account: http://account.core-3-0:8080/\n        vc: http://vc.backbone-3-0:8080/")
    assert repo({ENV: host}).verdict == "devops"


# ---- files ----------------------------------------------------------------------------

def test_plaintext_secrets_file_fails(repo):
    res = repo({"deploy-as-code/helm/environments/digit-3.0/core-3.0-secrets.yaml": "db:\n  password: hunter2\n"})
    assert res.verdict == "fail"


def test_encrypted_secrets_file_needs_devops(repo):
    res = repo({"deploy-as-code/helm/environments/digit-3.0/core-3.0-secrets.yaml":
                "db:\n  password: ENC[AES256_GCM,data:abc,type:str]\nsops:\n  version: 3.9.0\n"})
    assert res.verdict == "devops"


def test_workflow_change_needs_devops(repo):
    assert repo({".github/workflows/x.yml": "on: push\n"}).verdict == "devops"


def test_file_delete_needs_devops(repo):
    assert repo({APPSET: None}).verdict == "devops"


def test_broken_yaml_fails(repo):
    assert repo({ENV: BASE_ENV + "\n  bad: [\n"}).verdict == "fail"


def test_kargo_promoted_tag_is_redirected(repo):
    # unified-dev.yaml is the dev-stage envFile of core-3-0, which promotes `account`
    res = repo({DEV: BASE_DEV.replace("master-aaaaaaa", "master-ccccccc")})
    assert res.verdict == "fail" and "use-kargo" in rules(res, "fail")


def test_tag_of_service_kargo_does_not_promote_is_auto(repo):
    res = repo({DEV: BASE_DEV.replace("master-bbbbbbb", "master-ddddddd")})
    assert res.verdict == "auto", res.findings


# ---- Secrets a service reads (env-specific names and namespaces) ----------------------

CC_VALUES = "deploy-as-code/helm/charts/cluster-configs/values.yaml"
SECRETS_FILE = ENV[:-len(".yaml")] + "-secrets.yaml"
SOPS_VALUES = "cluster-configs:\n  secrets:\n    vault-approle:\n      role-id: ENC[AES256_GCM,data:x]\nsops:\n  version: 3.12.2\n"
CC_DEFAULTS = """
cluster-configs:
  secrets:
    db: {name: db, namespace: [egov]}
    vault-approle: {name: vault-approle, namespace: [egov]}
"""


def _with_secret_ref(secret, ns="core-3-0", secrets_block=None):
    d = yaml.safe_load(BASE_ENV)
    d["global"]["namespace"] = ns
    if secrets_block is not None:
        d["cluster-configs"]["secrets"] = secrets_block
    d["account"]["extraEnv"]["app"] += (
        "- name: VAULT_ROLE_ID\n  valueFrom:\n    secretKeyRef: {name: %s, key: role-id, optional: true}\n" % secret)
    return yaml.safe_dump(d, sort_keys=False)


def test_secret_ref_turned_off_in_this_env_needs_devops(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, ENV: _with_secret_ref("vault-approle", secrets_block={"vault-approle": None})})
    assert "secret-ref" in rules(res, "devops"), res.findings
    assert any("turned off" in f.msg for f in res.findings if f.rule == "secret-ref")


def test_secret_ref_created_in_other_namespace_needs_devops(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, ENV: _with_secret_ref("vault-approle")})
    msg = [f.msg for f in res.findings if f.rule == "secret-ref"]
    assert msg and "only in `egov`" in msg[0], res.findings


def test_secret_ref_replicated_into_own_namespace_is_fine(repo):
    block = {"vault-approle": {"name": "vault-approle", "namespace": ["core-3-0"]}}
    res = repo({CC_VALUES: CC_DEFAULTS, SECRETS_FILE: SOPS_VALUES, ENV: _with_secret_ref("vault-approle", secrets_block=block)})
    assert "secret-ref" not in rules(res), res.findings


def test_secret_ref_unknown_secret_needs_devops(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, ENV: _with_secret_ref("made-by-hand")})
    assert "secret-ref" in rules(res, "devops")


def test_secret_ref_to_own_service_secret_is_fine(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, ENV: _with_secret_ref("account")})
    assert "secret-ref" not in rules(res), res.findings


# ---- duplicates: the same service from a second file ------------------------------------

def test_new_service_already_in_another_env_file_needs_devops(repo):
    # `billing` runs from core-3.0.yaml on the base branch; a product file adds a second copy.
    lpms = "deploy-as-code/helm/environments/lpms-dev.yaml"
    res = repo({lpms: "global:\n  namespace: lpms\nbilling:\n  replicas: 1\n  ingress:\n    enabled: true\n    gateway: true\n"})
    dup = [f for f in res.findings if f.rule == "duplicate"]
    assert dup and dup[0].level == "devops" and "core-3.0.yaml" in dup[0].msg, res.findings


def test_new_service_with_a_unique_name_is_not_a_duplicate(repo):
    lpms = "deploy-as-code/helm/environments/lpms-dev.yaml"
    res = repo({lpms: "global:\n  namespace: lpms\nlpms-agent:\n  replicas: 1\n"})
    assert "duplicate" not in rules(res), res.findings


def test_new_appset_element_already_in_another_appset_needs_devops(repo):
    health = "deploy-as-code/helm/charts/argo-cd/unified-dev/health/health-app-set-core.yaml"
    res = repo({health: BASE_APPSET.replace("name: core}", "name: health}")})
    assert res.verdict == "devops"  # a whole new ApplicationSet is DevOps-reviewed anyway
    added = BASE_APPSET.replace("- name: billing", "- name: billing\n          - name: account-v2")
    assert "duplicate" not in rules(repo({APPSET: added}))


# ---- cluster-configs.secrets: namespace/name only is self-service ---------------------

SECRETS = ENV[:-len(".yaml")] + "-secrets.yaml"
SOPS_WITH = "cluster-configs:\n  secrets:\n    vault-approle:\n      role-id: ENC[AES256_GCM,data:x]\n      secret-id: ENC[AES256_GCM,data:y]\nsops:\n  version: 3.12.2\n"


def _env_with_secret(block, ns="core-3-0"):
    d = yaml.safe_load(BASE_ENV)
    d["global"]["namespace"] = ns
    d["cluster-configs"]["secrets"] = {"vault-approle": block}
    return yaml.safe_dump(d, sort_keys=False)


def test_recreate_secret_in_own_namespace_is_auto(repo):
    # base: turned off; PR: on for the env's own namespace, values already in the -secrets.yaml
    res = repo({CC_VALUES: CC_DEFAULTS, SECRETS: SOPS_WITH,
                ENV: _env_with_secret({"name": "vault-approle", "namespace": ["core-3-0"]})})
    assert "cluster-secret" in rules(res, "auto"), res.findings
    assert not {"secret-ref", "cluster-configs"} & rules(res, "devops"), res.findings


def test_recreate_secret_without_values_needs_devops(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, ENV: _env_with_secret({"name": "vault-approle", "namespace": ["core-3-0"]})})
    msg = [f.msg for f in res.findings if f.rule == "secret-ref"]
    assert msg and "renders no Secret" in msg[0], res.findings


def test_secret_into_a_namespace_this_env_does_not_use_needs_devops(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, SECRETS: SOPS_WITH,
                ENV: _env_with_secret({"name": "vault-approle", "namespace": ["keycloak"]})})
    assert "secret-ref" in rules(res, "devops"), res.findings


def test_renamed_secret_needs_devops(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, SECRETS: SOPS_WITH,
                ENV: _env_with_secret({"name": "my-approle", "namespace": ["core-3-0"]})})
    assert "secret-ref" in rules(res, "devops"), res.findings


def test_secret_values_in_env_file_need_devops(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, SECRETS: SOPS_WITH,
                ENV: _env_with_secret({"name": "vault-approle", "namespace": ["core-3-0"], "role-id": "x"})})
    assert "cluster-configs" in rules(res, "devops"), res.findings


def test_turning_off_a_secret_a_service_reads_needs_devops(repo):
    d = yaml.safe_load(_with_secret_ref("vault-approle", secrets_block={"vault-approle": None}))
    res = repo({CC_VALUES: CC_DEFAULTS, ENV: yaml.safe_dump(d, sort_keys=False)})
    assert any(f.rule == "secret-ref" and "still read" in f.msg for f in res.findings), res.findings


def test_turning_off_an_unused_secret_is_auto(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, ENV: _env_with_secret(None)})
    assert "cluster-secret" in rules(res, "auto"), res.findings
    assert not {"secret-ref", "cluster-configs"} & rules(res, "devops"), res.findings


def test_secret_namespace_shape_must_match_chart_default(repo):
    defaults = CC_DEFAULTS.replace("vault-approle: {name: vault-approle, namespace: [egov]}", "vault-approle: {name: vault-approle, namespace: egov}")
    res = repo({CC_VALUES: defaults, SECRETS_FILE: SOPS_VALUES,
                ENV: _env_with_secret({"name": "vault-approle", "namespace": ["core-3-0"]})})
    assert any(f.rule == "secret-ref" and "expects a single value" in f.msg for f in res.findings), res.findings


ARGO_APP = "deploy-as-code/helm/charts/argo-cd/unified-dev/sdip/sdip-app.yaml"
ARGO_SDIP = """
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata: {name: sdip, namespace: argocd}
spec:
  destination: {server: https://kubernetes.default.svc, namespace: sdip}
"""


def test_secret_into_a_namespace_an_argo_app_deploys_to_is_auto(repo):
    # the env file has no namespace of its own; Argo CD deploys it into sdip (unified-sdip-dev, studio)
    res = repo({CC_VALUES: CC_DEFAULTS, SECRETS: SOPS_WITH, ARGO_APP: ARGO_SDIP,
                ENV: _env_with_secret({"name": "vault-approle", "namespace": ["core-3-0", "sdip"]})})
    assert "cluster-secret" in rules(res, "auto"), res.findings
    assert not {"secret-ref", "cluster-configs"} & rules(res, "devops"), res.findings


def test_secret_into_a_protected_namespace_needs_devops(repo):
    res = repo({CC_VALUES: CC_DEFAULTS, SECRETS: SOPS_WITH,
                ENV: _env_with_secret({"name": "vault-approle", "namespace": ["core-3-0", "monitoring"]})})
    assert any(f.rule == "secret-ref" and "platform namespace" in f.msg for f in res.findings), res.findings


def test_secret_values_merged_on_the_branch_since_the_pr_branched_count(repo, tmp_path):
    # values landed on unified-dev in another PR after this PR branched (#6400 / #6348)
    sh(tmp_path, "git", "checkout", "-q", "unified-dev")
    (tmp_path / SECRETS).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / SECRETS).write_text(SOPS_WITH)
    sh(tmp_path, "git", "add", "-A"); sh(tmp_path, "git", "commit", "-q", "-m", "values")
    tip = sh(tmp_path, "git", "rev-parse", "HEAD")
    sh(tmp_path, "git", "checkout", "-q", "HEAD~1")
    sh(tmp_path, "git", "checkout", "-q", "-B", "pr")
    for path, text in {CC_VALUES: CC_DEFAULTS, ENV: _env_with_secret({"name": "vault-approle", "namespace": ["core-3-0"]})}.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    sh(tmp_path, "git", "add", "-A"); sh(tmp_path, "git", "commit", "-q", "-m", "pr")
    head = sh(tmp_path, "git", "rev-parse", "HEAD")
    res = Guard(Repo(str(tmp_path)), POLICY, "unified-dev", tip, head).run()
    assert "cluster-secret" in rules(res, "auto"), res.findings
    assert not any(f.rule == "secret-ref" for f in res.findings), res.findings


# ---- product env files: extraEnv and the product's own egov-config / egov-service-host --------

def test_product_extraenv_removal_and_host_change_is_auto(repo):
    # #6444: drop an env var and repoint a host to another product's in-cluster service
    head = BASE_ENV.replace("account: http://account.core-3-0:8080/", "account: http://accounts.core-3-0:8080/") \
                   .replace("      - name: FEATURE_X\n        value: \"false\"\n", "")
    res = repo({ENV: head})
    assert res.verdict == "auto", res.findings
    assert {"config", "service-host"} <= rules(res, "auto"), res.findings


def test_product_host_removal_still_read_needs_devops(repo):
    head = BASE_ENV.replace("key: mdms}", "key: account}").replace("        account: http://account.core-3-0:8080/\n", "        other: http://other.core-3-0:8080/\n")
    res = repo({ENV: head})
    assert any(f.rule == "config-ref" and "still read" in f.msg for f in res.findings), res.findings


def test_product_extraenv_reading_a_missing_key_needs_devops(repo):
    head = BASE_ENV.replace("key: mdms}", "key: nosuchhost}")
    res = repo({ENV: head})
    assert any(f.rule == "config-ref" and "does not define" in f.msg for f in res.findings), res.findings


def test_product_host_outside_the_cluster_needs_devops(repo):
    head = BASE_ENV.replace("account: http://account.core-3-0:8080/", "account: https://example.org/")
    res = repo({ENV: head})
    assert any(f.rule == "service-host" and f.level == "devops" for f in res.findings), res.findings


def test_extraenv_removal_outside_product_files_still_needs_devops(repo):
    pol = copy.deepcopy(POLICY); pol["defaults"]["product_env_files"] = []
    head = BASE_ENV.replace("      - name: FEATURE_X\n        value: \"false\"\n", "")
    res = repo({ENV: head}, policy=pol)
    assert "delete-key" in rules(res, "devops"), res.findings
