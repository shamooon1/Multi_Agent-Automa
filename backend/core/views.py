from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from langchain_core.messages import HumanMessage, AIMessage
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

try:
    from orchestrator import app, extract_final_response
    ORCHESTRATOR_LOADED = True
except Exception as import_error:
    app = None
    extract_final_response = None
    ORCHESTRATOR_LOADED = False
    ORCHESTRATOR_ERROR = str(import_error)


@api_view(['POST'])
@permission_classes([AllowAny])
def run_orchestrator(request):
    if not ORCHESTRATOR_LOADED or not app:
        error_msg = ORCHESTRATOR_ERROR if not ORCHESTRATOR_LOADED else 'Orchestrator not available.'
        return Response({'error': error_msg}, status=500)

    prompt = request.data.get('prompt')
    history = request.data.get('messages', [])

    conversation_messages = []
    if history and isinstance(history, list):
        for msg in history:
            role = msg.get("role")
            content = msg.get("content", "")
            if not content:
                continue
            if role == "user":
                conversation_messages.append(HumanMessage(content=content))
            elif role == "assistant":
                conversation_messages.append(AIMessage(content=content))

    if not conversation_messages:
        if not prompt:
            return Response({'error': 'Prompt is required.'}, status=400)
        conversation_messages = [HumanMessage(content=prompt)]
    elif prompt and (not conversation_messages or conversation_messages[-1].content != prompt):
        conversation_messages.append(HumanMessage(content=prompt))

    initial_state = {
        "messages": conversation_messages,
        "plan": [],
        "next_agent": "",
        "current_task_index": 0,
        "tasks": [],
        "retry_count": 0,
        "last_evaluation": "",
        "trace": [],
    }

    try:
        result = app.invoke(initial_state, config={"recursion_limit": 50})

        final_response = extract_final_response(result) if extract_final_response else "Task completed."

        # Build a cleaned trace for the frontend
        trace = result.get("trace", [])
        serializable_trace = []
        for entry in trace:
            serializable_trace.append({
                "node": entry.get("node", ""),
                "action": entry.get("action", ""),
                "verdict": entry.get("verdict", ""),
                "reasoning": entry.get("reasoning", "")[:300] if entry.get("reasoning") else "",
                "task": entry.get("task", "")[:200] if entry.get("task") else "",
                "agent_name": entry.get("agent_name", ""),
                "tools_called": [
                    {"tool": t.get("tool", ""), "result": t.get("result", "")[:200]}
                    for t in entry.get("tools_called", [])
                ],
            })

        return Response({
            'status': 'success',
            'response': final_response,
            'plan': result.get('plan', []),
            'tasks': result.get('tasks', []),
            'trace': serializable_trace,
            'agents_used': list({e.get("node") for e in trace if e.get("node") not in ("supervisor", "clarification", "")}),
        })

    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([AllowAny])
def get_tool_registry(request):
    """
    Return all registered tools in the Model Context Protocol (MCP) registry,
    incorporating Composio toolkits (Slack, Gmail, WhatsApp, Google Sheets, HubSpot,
    Google Drive, Microsoft 365, Canva, Notion, Google Docs, LinkedIn, GitHub).
    """
    from core.tool_registry import get_registered_tools, sync_composio_live_status, TOOL_CATALOG

    toolkit_filter = request.GET.get('toolkit', 'all')
    agent_filter = request.GET.get('agent', 'all')

    filtered_tools = get_registered_tools(toolkit_filter, agent_filter)
    sync_status = sync_composio_live_status()

    # Calculate summary metrics
    toolkits = {}
    for t in TOOL_CATALOG:
        tk = t['toolkit']
        if tk not in toolkits:
            toolkits[tk] = {
                "id": tk,
                "name": t["toolkit_name"],
                "count": 0,
                "auth_type": t.get("auth_type", "OAuth 2.0"),
            }
        toolkits[tk]["count"] += 1

    agents = {
        "it_agent": {"id": "it_agent", "name": "IT & Engineering", "count": 0},
        "crm_agent": {"id": "crm_agent", "name": "CRM & Pipeline", "count": 0},
        "sales_agent": {"id": "sales_agent", "name": "Sales & Marketing", "count": 0},
        "hr_agent": {"id": "hr_agent", "name": "HR & Administrative", "count": 0},
    }
    for t in TOOL_CATALOG:
        ad = t.get("agent_domain")
        if ad in agents:
            agents[ad]["count"] += 1

    return Response({
        "status": "success",
        "total_count": len(TOOL_CATALOG),
        "filtered_count": len(filtered_tools),
        "tools": filtered_tools,
        "toolkits": list(toolkits.values()),
        "agents": list(agents.values()),
        "sync_status": sync_status,
    })


@api_view(['POST'])
@permission_classes([AllowAny])
def test_tool_execution(request):
    """
    Dry-run / test execution of any registered tool via Composio or the
    deterministic MCP Sandbox Gateway. Returns JSON-RPC 2.0 compliant payload.
    """
    from core.tool_registry import execute_tool_dry_run

    tool_slug = request.data.get('tool_slug')
    params = request.data.get('params', {})

    if not tool_slug:
        return Response({'error': 'tool_slug parameter is required.'}, status=400)

    res = execute_tool_dry_run(tool_slug, params)
    return Response(res)


@api_view(['POST'])
@permission_classes([AllowAny])
def sync_composio_tools(request):
    """
    Trigger dynamic synchronization with Composio Cloud API.
    """
    from core.tool_registry import sync_composio_live_status
    status_info = sync_composio_live_status()
    return Response({
        "status": "success",
        "sync": status_info
    })
