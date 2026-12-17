"""Unit tests for env-guard. Run: python3 -m pytest .github/env-guard -q"""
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
