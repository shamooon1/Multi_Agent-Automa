import os
from pathlib import Path
from dotenv import load_dotenv
from langchain_groq import ChatGroq

env_path = Path(__file__).resolve().parent.parent / '.env.local'
load_dotenv(dotenv_path=env_path)

key = os.getenv("GROQ_API_KEY")
print(f"GROQ_API_KEY from env: {key[:10] if key else 'None'}")

try:
    llm = ChatGroq(
        api_key=key,
        model="llama3-70b-8192"
    )
    print("ChatGroq loaded successfully!")
    print(llm.invoke("Hi").content)
except Exception as e:
    print(f"Error: {e}")
