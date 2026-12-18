from django.db import models

SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]


class Organization(models.Model):
    name = models.CharField(max_length=200, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Repository(models.Model):
    STATUS = [
        ("not_onboarded", "Not onboarded"),
        ("in_progress", "In progress"),
        ("live", "Scanning live"),
    ]
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="repositories")
    name = models.CharField(max_length=200)
    pipeline = models.CharField(max_length=200, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS, default="not_onboarded")
    last_scan = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("organization", "name")
        ordering = ["organization__name", "name"]

    def __str__(self):
        return f"{self.organization.name}/{self.name}"

    def branches(self):
        """Branches that actually have ingested scans, default/develop first."""
        from django.conf import settings
        found = set(
            Scan.objects.filter(service__repository=self)
            .values_list("branch", flat=True).distinct())
        pinned = [b for b in (settings.DEFAULT_BRANCH, "develop") if b in found]
        rest = sorted(b for b in found if b not in pinned)
        return pinned + rest


class Service(models.Model):
    repository = models.ForeignKey(
        Repository, on_delete=models.CASCADE, related_name="services")
    name = models.CharField(max_length=200)
    last_scan = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("repository", "name")
        ordering = ["name"]

    def __str__(self):
        return f"{self.repository}/{self.name}"


class Scan(models.Model):
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="scans")
    kind = models.CharField(max_length=20)  # "code" | "image"
    branch = models.CharField(max_length=200, default="master")
    run_id = models.CharField(max_length=120, blank=True, default="")
    gate_passed = models.BooleanField(null=True, blank=True)  # True=pass, False=blocked, None=unknown
    score = models.IntegerField(null=True, blank=True)  # 0-10 engine score for this scan
    score_pct = models.FloatField(null=True, blank=True)  # engine's precise percent (matches the gate)
    scanned_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("service", "kind", "branch")

    def __str__(self):
        return f"{self.service} [{self.kind}@{self.branch}]"


class ScanSnapshot(models.Model):
    """One point in a service's security history (per build), for trend lines.

    Upserted per (service, branch, build_id): the code and image POSTs of the
    same build update the same row, so secured% is derived from both scores.
    """
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="snapshots")
    branch = models.CharField(max_length=200, default="master")
    build_id = models.CharField(max_length=120, default="")
    code_score = models.IntegerField(null=True, blank=True)
    image_score = models.IntegerField(null=True, blank=True)
    critical = models.IntegerField(default=0)
    high = models.IntegerField(default=0)
    medium = models.IntegerField(default=0)
    low = models.IntegerField(default=0)
    total = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("service", "branch", "build_id")
        ordering = ["created_at"]
        indexes = [models.Index(fields=["service", "branch", "created_at"])]


class PolicyScan(models.Model):
    """Current Kyverno PolicyReport roll-up for one cluster (one row per cluster)."""
    cluster = models.CharField(max_length=120, default="unified-dev", unique=True)
    pass_count = models.IntegerField(default=0)
    fail_count = models.IntegerField(default=0)
    warn_count = models.IntegerField(default=0)
    error_count = models.IntegerField(default=0)
    reports = models.IntegerField(default=0)
    namespaces = models.IntegerField(default=0)
    scanned_at = models.DateTimeField(auto_now=True)


class PolicyFinding(models.Model):
    """One Kyverno policy violation on one workload (current cluster state)."""
    cluster = models.CharField(max_length=120, default="unified-dev")
    namespace = models.CharField(max_length=200, blank=True, default="")
    resource_kind = models.CharField(max_length=80, blank=True, default="")
    resource_name = models.CharField(max_length=300, blank=True, default="")
    policy = models.CharField(max_length=200, blank=True, default="")
    rule = models.CharField(max_length=200, blank=True, default="")
    category = models.CharField(max_length=200, blank=True, default="")
    severity = models.CharField(max_length=20, default="MEDIUM")
    result = models.CharField(max_length=20, default="fail")  # fail | warn | error
    source = models.CharField(max_length=120, blank=True, default="")
    message = models.TextField(blank=True, default="")
    scanned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["cluster", "namespace"]),
            models.Index(fields=["cluster", "policy"]),
            models.Index(fields=["severity"]),
        ]


class ClusterPosture(models.Model):
    """Kubescape posture roll-up for one cluster (one row per cluster).

    compliance_score is the CIS workload (section 5) framework score, control-
    weighted over covered controls -- the headline number. all_controls_mean is
    the plain mean across every collected control, kept only as context. Both
    are computed with the upstream Kubescape formula; nothing here is estimated.
    """
    cluster = models.CharField(max_length=120, unique=True)
    reachable = models.BooleanField(default=True)
    reason = models.TextField(blank=True, default="")

    framework_id = models.CharField(max_length=60, blank=True, default="")
    compliance_score = models.FloatField(null=True, blank=True)   # CIS workload headline
    all_controls_mean = models.FloatField(null=True, blank=True)  # fallback/context
    workload_total = models.IntegerField(default=0)
    workload_covered = models.IntegerField(default=0)
    infra_score = models.FloatField(null=True, blank=True)
    infra_total = models.IntegerField(default=0)
    infra_covered = models.IntegerField(default=0)

    controls_evaluated = models.IntegerField(default=0)
    controls_failing = models.IntegerField(default=0)   # Configuration tab count
    workloads_scanned = models.IntegerField(default=0)
    fail_critical = models.IntegerField(default=0)
    fail_high = models.IntegerField(default=0)
    fail_medium = models.IntegerField(default=0)
    fail_low = models.IntegerField(default=0)

    # Image CVEs: exposure = per running container; unique = per distinct image.
    cve_critical = models.IntegerField(default=0)
    cve_high = models.IntegerField(default=0)
    cve_medium = models.IntegerField(default=0)
    cve_low = models.IntegerField(default=0)
    cve_critical_unique = models.IntegerField(default=0)
    cve_high_unique = models.IntegerField(default=0)
    cve_images = models.IntegerField(default=0)
    cve_workloads = models.IntegerField(default=0)

    scanned_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["cluster"]


class ConfigControl(models.Model):
    """One Kubescape configuration control evaluated on a cluster (CIS check)."""
    cluster = models.CharField(max_length=120, default="unified-dev")
    control_id = models.CharField(max_length=20, default="")   # e.g. C-0255
    name = models.CharField(max_length=300, blank=True, default="")
    section = models.CharField(max_length=10, blank=True, default="")  # CIS top section
    severity = models.CharField(max_length=20, default="medium")
    passed = models.IntegerField(default=0)
    failed = models.IntegerField(default=0)
    skipped = models.IntegerField(default=0)
    total = models.IntegerField(default=0)
    score = models.FloatField(default=0.0)      # 0..100 per-control compliance
    namespaces = models.IntegerField(default=0)
    description = models.TextField(blank=True, default="")
    remediation = models.TextField(blank=True, default="")

    class Meta:
        indexes = [
            models.Index(fields=["cluster", "failed"]),
            models.Index(fields=["cluster", "section"]),
        ]


class ImageVuln(models.Model):
    """CVE counts for one image running on a cluster (Kubescape/Grype summary)."""
    cluster = models.CharField(max_length=120, default="unified-dev")
    image = models.CharField(max_length=500, default="")
    workloads = models.IntegerField(default=0)
    namespaces = models.IntegerField(default=0)
    critical = models.IntegerField(default=0)
    high = models.IntegerField(default=0)
    medium = models.IntegerField(default=0)
    low = models.IntegerField(default=0)

    class Meta:
        indexes = [models.Index(fields=["cluster", "critical"])]


class Finding(models.Model):
    scan = models.ForeignKey(Scan, on_delete=models.CASCADE, related_name="findings")
    vuln_id = models.CharField(max_length=120)
    pkg = models.CharField(max_length=300, blank=True, default="")
    installed = models.CharField(max_length=160, blank=True, default="")
    fixed = models.CharField(max_length=160, blank=True, default="")
    severity = models.CharField(max_length=20, default="UNKNOWN")
    title = models.TextField(blank=True, default="")
    url = models.CharField(max_length=600, blank=True, default="")
    target = models.CharField(max_length=400, blank=True, default="")

    class Meta:
        indexes = [models.Index(fields=["severity"])]


class Suppression(models.Model):
    """A risk-acceptance for a CVE: it stays visible but is flagged as accepted."""
    vuln_id = models.CharField(max_length=120, unique=True)
    reason = models.TextField()
    accepted_by = models.CharField(max_length=160, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["vuln_id"]
        indexes = [models.Index(fields=["vuln_id"])]

    def is_active(self, now=None):
        from django.utils import timezone
        now = now or timezone.now()
        return self.expires_at is None or self.expires_at > now

    def __str__(self):
        return f"suppress {self.vuln_id}"
