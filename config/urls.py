"""URL routes for the BRFD SOG Module."""
from django.http import HttpResponse
from django.urls import include, path

from sop import views


def healthz(request):
    """Plain "ok" for the host's health check. Touches no database and shows no data."""
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("", include("hubconnect.urls")),
    path("", views.home, name="home"),
    path("search/", views.search, name="search"),
    path("sections/", views.sections, name="sections"),
    path("sections/<int:number>/", views.section_detail, name="section_detail"),
    path("sop/<str:number>/", views.sop_detail, name="sop_detail"),
    path("sop/<str:number>/pdf/", views.sop_pdf, name="sop_pdf"),
    path("sop/<str:number>/v/<int:vnum>/pdf/", views.sop_pdf, name="sop_version_pdf"),
    path("sop/<str:number>/v/<int:vnum>/", views.sop_version, name="sop_version"),
    path("sop/<str:number>/compare/", views.sop_compare, name="sop_compare"),
    path("sop/<str:number>/sign/", views.sign, name="sign"),
    path("signed/<int:version_id>/", views.signed, name="signed"),
    path("my-signoffs/", views.my_signoffs, name="my_signoffs"),
    path("package/<int:pk>/", views.package_detail, name="package_detail"),
    path("package/<int:pk>/sign/", views.package_sign, name="package_sign"),
    path("manage/", views.admin_sops, name="admin_sops"),
    path("manage/new/", views.admin_new, name="admin_new"),
    path("manage/import/", views.admin_import, name="admin_import"),
    path("manage/<int:sop_id>/", views.admin_edit, name="admin_edit"),
    path("manage/<int:sop_id>/retire/", views.admin_retire, name="admin_retire"),
    path("manage/report/", views.admin_report_pick, name="admin_report_pick"),
    path("manage/report/<int:version_id>/", views.admin_report, name="admin_report"),
    path("manage/sections/", views.admin_sections, name="admin_sections"),
    path("manage/packages/", views.admin_packages, name="admin_packages"),
    path("manage/packages/<int:pk>/", views.admin_package, name="admin_package"),
    path("manage/synonyms/", views.admin_synonyms, name="admin_synonyms"),
    path("manage/activity/", views.admin_activity, name="admin_activity"),
]
