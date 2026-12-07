"""Rohantwort eines NIM-Modells mit den echten 26 Tool-Schemas und dem System-Prompt ansehen."""
import asyncio
import json
import os
import sys

from openai import OpenAI

from sw_mcp.server import build
from sw_mcp.web.app import SYSTEM_PROMPT

model = sys.argv[1]
prompt = sys.argv[2] if len(sys.argv) > 2 else "Welche Kanaltypen gibt es und welche Standardmaße haben sie? Nutze dafür das passende Tool."
listing = asyncio.run(build().list_tools())
tools = [{"type": "function", "function": {"name": t.name, "description": t.description or "", "parameters": t.inputSchema}}
         for t in listing]
client = OpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=os.environ["NVIDIA_API_KEY"], timeout=120, max_retries=0)
r = client.chat.completions.create(
    model=model, tools=tools, tool_choice="auto", temperature=0.2, max_tokens=2048,
    messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}])
m = r.choices[0].message
print(f"{model:44s} finish={r.choices[0].finish_reason} tokens={r.usage.completion_tokens} "
      f"tools={[(t.function.name, t.function.arguments[:60]) for t in (m.tool_calls or [])]} "
      f"text={(m.content or '')[:80]!r}")
