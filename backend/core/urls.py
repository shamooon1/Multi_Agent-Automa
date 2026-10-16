# pyrefly: ignore [missing-import]
from django.contrib import admin
from django.urls import path, include
from core.views import run_orchestrator

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('authentication.urls')),
    path('api/orchestrate/', run_orchestrator),
]
