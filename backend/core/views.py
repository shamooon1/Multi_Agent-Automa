from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from langchain_core.messages import HumanMessage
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
    if not prompt:
        return Response({'error': 'Prompt is required.'}, status=400)

    initial_state = {
        "messages": [HumanMessage(content=prompt)],
        "plan": [],
        "next_agent": "",
        "current_task_index": 0,
        "tasks": [],
        "retry_count": 0,
        "last_evaluation": "",
        "trace": [],
    }

    try:
        result = app.invoke(initial_state, config={"recursion_limit": 30})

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
