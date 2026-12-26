from django.urls import include, path, re_path
from django.views.generic import TemplateView

urlpatterns = [
    path("api/", include("routing.urls")),
    # Single-page app: every other path serves the built React index.html.
    re_path(r"^(?!api/|static/).*$", TemplateView.as_view(template_name="index.html"), name="spa"),
]
