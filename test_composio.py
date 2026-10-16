import os
from pathlib import Path
from dotenv import load_dotenv
from composio import Composio

# Load keys
env_path = Path(__file__).resolve().parent / '.env.local'
load_dotenv(dotenv_path=env_path)

client = Composio()
print(dir(client.connected_accounts))
