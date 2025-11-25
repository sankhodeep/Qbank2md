import os
import time
import io
from dotenv import load_dotenv
from PIL import Image
from google import genai
from google.genai import types

# Load environment variables from .env file
load_dotenv()

# --- Configuration ---
API_KEYS = [key.strip() for key in os.getenv("GOOGLE_API_KEYS", "").split(',') if key.strip()]
if not API_KEYS:
    gemini_api_key = os.getenv("gemini_api_key")
    if gemini_api_key:
        API_KEYS = [gemini_api_key]
MODEL_NAME = "gemini-2.5-flash"  # Corrected model name as per your instruction

class AIProcessingError(Exception):
    """Custom exception raised when AI processing fails after trying all keys."""
    pass

def get_image_description_from_ai(image_path, question_text, options, purpose):
    """
    Generates a description for an image using the Gemini AI model.
    Uses the new client-based API call and rotates through keys on failure.
    Raises AIProcessingError if all keys fail.
    """
    if not API_KEYS:
        raise AIProcessingError("[ERROR: No API keys found. Please check your .env file.]")

    print(f"      -> AI HELPER: Processing image '{os.path.basename(image_path)}' with model {MODEL_NAME}")

    try:
        # --- 1. Read and format the prompt ---
        try:
            with open("prompt.txt", "r", encoding="utf-8") as f:
                prompt_template = f.read()
        except FileNotFoundError:
             raise AIProcessingError("[ERROR: prompt.txt not found.]")

        option_texts = [f"- {opt.get('text', '')}" for opt in options]
        final_prompt = prompt_template.format(
            question_text=question_text,
            options_text="\n".join(option_texts),
            purpose=purpose
        )

        # --- 2. Prepare the image data ---
        with Image.open(image_path) as img:
            if img.mode != 'RGB':
                img = img.convert('RGB')
            img_byte_arr = io.BytesIO()
            img.save(img_byte_arr, format='JPEG')
            image_data = img_byte_arr.getvalue()

        # --- 3. Call the AI using the modern method ---
        for i in range(len(API_KEYS)):
            api_key = API_KEYS[i]
            print(f"      -> Attempt {i+1}/{len(API_KEYS)} using API key ending in '...{api_key[-4:]}'")
            
            try:
                # Step 1: Create the secure client
                client = genai.Client(api_key=api_key)
                
                # Step 2: Wrap the text and image in 'Parts'
                text_part = types.Part.from_text(text=final_prompt)
                image_part = types.Part(inline_data=types.Blob(mime_type="image/jpeg", data=image_data))
                
                # Step 3: Put the parts in a 'Content' box
                contents = [types.Content(role="user", parts=[text_part, image_part])]
                
                # Step 4: Send the box and get the response as a stream
                response_chunks = client.models.generate_content_stream(
                    model=MODEL_NAME, 
                    contents=contents
                )
                
                response_text = "".join(chunk.text for chunk in response_chunks if chunk.text).strip()
                
                if response_text:
                    print("      -> SUCCESS: Received description from AI.")
                    # Print the AI's response for real-time interpretability
                    print(f"      -> AI RESPONSE: {response_text[:200]}...") # Print first 200 chars
                    return response_text
                else:
                    print("      -> WARNING: AI returned an empty response. Trying next key.")
                    
            except Exception as e:
                print(f"      -> ERROR with API key: {str(e)[:150]}...")
                if i < len(API_KEYS) - 1:
                    print("      -> Retrying with the next key...")
                    time.sleep(1)
                else:
                    print("      -> All API keys failed.")
                    # Raising exception here to be caught by the worker
                    raise AIProcessingError(f"AI call failed for {os.path.basename(image_path)} after trying all keys. Last error: {e}")

    except Exception as e:
        # If it's already our custom error, re-raise it
        if isinstance(e, AIProcessingError):
            raise e
        # Otherwise wrap it
        raise AIProcessingError(f"[ERROR: An unexpected error occurred in the AI helper: {e}]")

    raise AIProcessingError(f"AI call failed for {os.path.basename(image_path)} after trying all keys.")

import json

def get_table_data_from_ai(image_path):
    """
    Extracts table data from an image using the Gemini AI model.
    Raises AIProcessingError if all keys fail.
    """
    if not API_KEYS:
        raise AIProcessingError("[ERROR: No API keys found. Please check your .env file.]")

    print(f"      -> AI HELPER: Extracting table from '{os.path.basename(image_path)}' with model {MODEL_NAME}")

    try:
        # --- 1. Read and format the prompt ---
        try:
            with open("prompt_table.txt", "r", encoding="utf-8") as f:
                prompt_text = f.read()
        except FileNotFoundError:
             raise AIProcessingError("[ERROR: prompt_table.txt not found.]")

        # --- 2. Prepare the image data ---
        with Image.open(image_path) as img:
            if img.mode != 'RGB':
                img = img.convert('RGB')
            img_byte_arr = io.BytesIO()
            img.save(img_byte_arr, format='JPEG')
            image_data = img_byte_arr.getvalue()

        # --- 3. Call the AI ---
        for i in range(len(API_KEYS)):
            api_key = API_KEYS[i]
            print(f"      -> Attempt {i+1}/{len(API_KEYS)} using API key ending in '...{api_key[-4:]}'")
            
            try:
                client = genai.Client(api_key=api_key)
                text_part = types.Part.from_text(text=prompt_text)
                image_part = types.Part(inline_data=types.Blob(mime_type="image/jpeg", data=image_data))
                contents = [types.Content(role="user", parts=[text_part, image_part])]
                
                response_chunks = client.models.generate_content_stream(model=MODEL_NAME, contents=contents)
                response_text = "".join(chunk.text for chunk in response_chunks if chunk.text).strip()
                
                if response_text:
                    print("      -> SUCCESS: Received table data from AI.")
                    # Attempt to parse the JSON
                    try:
                        # Clean the response to ensure it's valid JSON
                        # The AI might sometimes include ```json markers
                        clean_response = response_text.strip().replace('```json', '').replace('```', '').strip()
                        table_data = json.loads(clean_response)
                        if isinstance(table_data, list) and len(table_data) > 0:
                             print(f"      -> AI RESPONSE (Table): Found {len(table_data)} rows.")
                             return table_data
                        else:
                             print("      -> WARNING: AI returned valid but empty or non-list JSON. Treating as failure.")
                             return None # Or handle as a specific case of "no table found"
                    except json.JSONDecodeError:
                        print("      -> WARNING: AI returned a non-JSON response. Trying next key.")
                else:
                    print("      -> WARNING: AI returned an empty response. Trying next key.")
                    
            except Exception as e:
                print(f"      -> ERROR with API key: {str(e)[:150]}...")
                if i < len(API_KEYS) - 1:
                    print("      -> Retrying with the next key...")
                    time.sleep(1)
                else:
                    print("      -> All API keys failed.")
                    raise AIProcessingError(f"AI call failed for {os.path.basename(image_path)} after trying all keys. Last error: {e}")

    except Exception as e:
        if isinstance(e, AIProcessingError):
            raise e
        raise AIProcessingError(f"[ERROR: An unexpected error occurred in the AI helper: {e}]")

    return None # Return None if all keys fail and no valid data is returned
