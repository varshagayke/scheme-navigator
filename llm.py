"""OPTIMIZED GENERATION part of RAG + speech-to-text, using Google Gemini."""
import os
import time

import streamlit as st
from dotenv import load_dotenv
from google import genai
from google.genai import types

from i18n import LANG_NAMES

load_dotenv()

# Prioritize faster models for speed
MODELS = [m for m in [os.getenv("GEMINI_MODEL"), "gemini-2.0-flash", "gemini-1.5-flash-latest", "gemini-flash-latest"] if m]

def default_api_key():
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass
    return os.getenv("GEMINI_API_KEY", "")

@st.cache_resource
def get_client(api_key):
    return genai.Client(api_key=api_key)

def _generate(client, contents, system=None, temperature=0.2):
    last_error = None
    for model in MODELS:
        for attempt in range(2):
            try:
                # ⚡ SPEED FIX 1: Disable "thinking" for instant responses
                config_args = {
                    "system_instruction": system,
                    "temperature": temperature,
                }
                
                # Only add thinking_config if the model supports it (Flash models)
                if "1.5" not in model: 
                    config_args["thinking_config"] = types.ThinkingConfig(thinking_level="low")

                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(**config_args),
                )
                if response.text:
                    return response.text.strip()
                break
            except Exception as e:
                last_error = e
                # Log the error to Streamlit console so you can see rate limits
                print(f"Model {model} error: {e}") 
                busy = any(code in str(e) for code in ("503", "429", "UNAVAILABLE"))
                if busy and attempt == 0:
                    time.sleep(1) # Reduced from 2 to 1
                    continue
                break
    raise RuntimeError(f"Gemini failed: {last_error}")

# 🗑️ Delete `to_english_query` entirely. We don't need it anymore.
# Let rag.py search using the original query (TF-IDF can handle a bit of noise).

def answer(client, question, context, lang_code):
    language = LANG_NAMES[lang_code]
    
    # ⚡ SPEED FIX 2: Combine translation and answering into one prompt
    system = (
        "You are a helpful assistant that explains Indian government schemes to citizens.\n"
        "The user might ask questions in English, Hindi, or Marathi.\n"
        "Rules:\n"
        "- Use ONLY the schemes in CONTEXT. Never invent schemes, amounts, dates or rules.\n"
        "- If CONTEXT has no suitable scheme, say so politely.\n"
        f"- You MUST reply fully in {language}. Use very simple, short sentences.\n"
        "- Recommend at most 3 schemes. For each one: the name, the benefit, who can get it, and the official website link.\n"
        "- Tell the user to confirm on the official website.\n"
        "- No tables. Short bullet points are fine."
    )
    contents = f"CONTEXT:\n{context}\n\nUSER QUESTION: {question}"
    return _generate(client, contents, system=system)

def transcribe(client, audio_bytes, lang_code):
    hint = LANG_NAMES[lang_code]
    prompt = (
        f"Transcribe this audio exactly. The speaker most likely speaks {hint}, "
        "but it may be Hindi, Marathi or English. Write Hindi and Marathi in Devanagari script. "
        "Output only the transcript, nothing else."
    )
    part = types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav")
    return _generate(client, [prompt, part], temperature=0)