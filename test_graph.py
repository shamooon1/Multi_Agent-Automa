import os
from pathlib import Path
from dotenv import load_dotenv

env_path = Path(__file__).resolve().parent / 'backend' / '.env'
# actually they are in .env.local
env_path = Path(__file__).resolve().parent / '.env.local'
load_dotenv(dotenv_path=env_path)

import sys
sys.path.append(str(Path(__file__).resolve().parent / 'backend'))
from orchestrator import app
from langchain_core.messages import HumanMessage

initial_state = {
    "messages": [HumanMessage(content="Hello")],
    "plan": [],
    "next_agent": ""
}

print("Running graph...")
result = app.invoke(initial_state)

print("Messages:")
for m in result.get("messages", []):
    print(f"[{m.type}]: {m.content}")

print("\nFinal response logic:")
final_response = "Task execution finished."
for m in reversed(result.get("messages", [])):
    if m.type == "ai" and m.content:
        final_response = m.content
        break
print(f"final_response: {final_response}")
