from django.contrib import admin

from .models import Finding, Organization, Repository, Scan, Service

admin.site.site_header = "Security Dashboard admin"


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    search_fields = ["name"]


@admin.register(Repository)
class RepositoryAdmin(admin.ModelAdmin):
    list_display = ["name", "organization", "status", "pipeline", "last_scan"]
    list_filter = ["status", "organization"]
    search_fields = ["name"]


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ["name", "repository", "last_scan"]
    search_fields = ["name"]


@admin.register(Scan)
class ScanAdmin(admin.ModelAdmin):
    list_display = ["service", "kind", "branch", "scanned_at"]
    list_filter = ["kind"]


@admin.register(Finding)
class FindingAdmin(admin.ModelAdmin):
    list_display = ["vuln_id", "pkg", "severity", "scan"]
    list_filter = ["severity"]
    search_fields = ["vuln_id", "pkg"]
