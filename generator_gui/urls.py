from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("generate", views.generate, name="generate"),
    path("api/projects/", views.list_projects, name="list_projects"),
    path("api/projects/<int:project_id>/", views.project_detail, name="project_detail"),
    path("api/projects/<int:project_id>/export/", views.export_project_zip, name="export_project_zip"),
    path("api/projects/<int:project_id>/citations/", views.search_citations, name="search_citations"),
]
