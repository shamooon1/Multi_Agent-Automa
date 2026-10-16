import os
from pathlib import Path
from dotenv import load_dotenv
from composio import Composio

# Load keys
env_path = Path(__file__).resolve().parent / '.env.local'
load_dotenv(dotenv_path=env_path)

api_key = os.getenv("COMPOSIO_API_KEY")
if not api_key:
    print("Error: COMPOSIO_API_KEY not found in .env.local")
    exit(1)

client = Composio(api_key=api_key)

print("Requesting GitHub connection link...")
try:
    entity = client.get_entity("default")
    connection = entity.initiate_connection(app_name="github")
    print("\n" + "="*50)
    print("Action Required: Please click the link below to authenticate GitHub:")
    print(connection.redirectUrl)
    print("="*50 + "\n")
except Exception as e:
    print(f"Failed to initiate connection: {e}")
