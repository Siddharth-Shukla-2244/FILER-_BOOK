from django.contrib import admin
from django.urls import include, path
from .views import index

urlpatterns = [
    path("", index, name="home"),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("books.urls")),
    path("admin/", admin.site.urls),
]
