import os
import sys
import time
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

# Get API key from environment or fallback
api_key = os.getenv("GEMINI_API_KEY", "AQ.Ab8RN6IMYYYa4HUlmvr1VuZcvGllJ0JSfCjLVjBIZXhhfTjrMw").strip()

# Allow model name override from command-line argument, default to gemini-3.8-flash
model_name = sys.argv[1] if len(sys.argv) > 1 else "gemini-3.8-flash"

if not api_key:
    print("[ERROR] GEMINI_API_KEY is not set. Please set it in your .env file or environment.")
    sys.exit(1)

print(f"Testing model: {model_name}...")

try:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)

    max_retries = 3
    response = None
    elapsed = 0.0

    for attempt in range(1, max_retries + 1):
        try:
            start_time = time.perf_counter()
            response = client.models.generate_content(
                model=model_name,
                contents="Say 'Hello, I am working!' and give a 1-sentence tip for database design.",
                config=types.GenerateContentConfig(
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)
                ),
            )
            elapsed = time.perf_counter() - start_time
            break
        except Exception as exc:
            err_str = str(exc)
            # If temporary 503 (high demand) or 429 (rate limit), retry with brief delay
            if any(code in err_str for code in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED")):
                if attempt < max_retries:
                    wait_sec = attempt * 2
                    print(f"[*] High demand (503/429) on attempt {attempt}/{max_retries}. Retrying in {wait_sec}s...")
                    time.sleep(wait_sec)
                    continue
            raise

    if response is None:
        print("[FAILED] No response received from model.")
        sys.exit(1)

    print("\n[SUCCESS] Model is working properly!")
    print(f"Response Time : {elapsed:.2f} seconds")
    if response.usage_metadata:
        print(f"Input Tokens  : {response.usage_metadata.prompt_token_count}")
        print(f"Output Tokens : {response.usage_metadata.candidates_token_count}")
    print("\nModel Output:")
    print("-" * 50)
    print(response.text.strip())
    print("-" * 50)

except Exception as err:
    print(f"\n[FAILED] Error testing {model_name}:")
    print(f"Details: {err}")
    sys.exit(1)
