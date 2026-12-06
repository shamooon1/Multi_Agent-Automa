from django.contrib import admin
from django.urls import path, include
from core.views import (
    run_orchestrator,
    get_tool_registry,
    test_tool_execution,
    sync_composio_tools
)
from engine.api.browser import urlpatterns as engine_browser_urls
from engine.api.connections import urlpatterns as engine_connection_urls
from engine.api.planning import urlpatterns as engine_planning_urls
from engine.api.plan_runs import urlpatterns as engine_plan_run_urls
from engine.api.runs import urlpatterns as engine_run_urls
from engine.api.toolkits import urlpatterns as engine_toolkit_urls

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('authentication.urls')),
    path('api/engine/', include(engine_browser_urls)),
    path('api/engine/', include(engine_connection_urls)),
    path('api/engine/', include(engine_toolkit_urls)),
    path('api/engine/', include(engine_planning_urls)),
    path('api/engine/runs/', include(engine_run_urls)),
    path('api/engine/plan-runs/', include(engine_plan_run_urls)),
    path('api/orchestrate/', run_orchestrator),
    path('api/tools/', get_tool_registry),
    path('api/tools/test/', test_tool_execution),
    path('api/tools/sync/', sync_composio_tools),
]
