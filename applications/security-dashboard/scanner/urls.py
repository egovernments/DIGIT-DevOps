from django.urls import path

from .ingestion import api
from .views import build, runs
from .views import pages as views

urlpatterns = [
    path("", views.overview, name="overview"),
    path("api/v1/ingest/", api.ingest, name="ingest"),
    path("api/v1/onboard/", api.onboard, name="onboard"),
    path("build/", views.build_home, name="build_home"),
    path("build/access/", build.build_access_api, name="build_access"),
    path("metrics/", views.metrics_home, name="metrics_home"),
    path("digest/", views.exec_digest, name="exec_digest"),
    path("findings/", views.findings_view, name="findings"),
    path("findings/cves/", views.cve_groups, name="cve_groups"),
    path("findings/cves/suppress/", views.suppress_cve, name="suppress_cve"),
    path("api/v1/search/", views.search_api, name="search_api"),
    path("sla/", views.sla_view, name="sla"),
    path("policies/", views.policies_view, name="policies"),
    path("security/", views.security_home, name="security_home"),
    path("security/<str:cluster>/", views.cluster_view, name="cluster_view"),
    path("security/<str:cluster>/config/", views.cluster_config, name="cluster_config"),
    path("security/<str:cluster>/policies/", views.cluster_policies, name="cluster_policies"),
    path("security/<str:cluster>/images/", views.cluster_images, name="cluster_images"),
    path("onboarding/", views.onboarding_view, name="onboarding"),
    path("metrics/<str:org>/<str:repo>/", views.repo_metrics_view, name="repo_metrics"),
    path("org/<str:org>/", views.org_view, name="org"),
    path("repo/<str:org>/<str:repo>/", views.repo_view, name="repo"),
    path("repo/<str:org>/<str:repo>/security/", views.repo_security, name="repo_security"),
    path("repo/<str:org>/<str:repo>/build/", build.build_page, name="build"),
    path("repo/<str:org>/<str:repo>/build/refs/", build.build_refs_api, name="build_refs"),
    path("repo/<str:org>/<str:repo>/build/runs/", build.build_runs_api, name="build_runs"),
    path("repo/<str:org>/<str:repo>/build/config/", build.build_config_api, name="build_config"),
    path("repo/<str:org>/<str:repo>/build/dispatch/", build.build_dispatch, name="build_dispatch"),
    path("repo/<str:org>/<str:repo>/runs/<str:run_id>/", runs.repo_run, name="repo_run"),
    path("service/<str:org>/<str:repo>/<str:service>/runs/", runs.service_runs, name="service_runs"),
    path("service/<str:org>/<str:repo>/<str:service>/diff/", runs.service_diff, name="service_diff"),
    path("service/<str:org>/<str:repo>/<str:service>/runs/<str:run_id>/", runs.service_run, name="service_run"),
    path("service/<str:org>/<str:repo>/<str:service>/", views.service_view, name="service"),
]
