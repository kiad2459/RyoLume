"""Offline planning estimates. Only provider usage belongs in billing counters."""
from __future__ import annotations

import json
import re
import sys

_WORD = re.compile(r"[A-Za-z]{16,}")
_ASCII = re.compile(r"[\x00-\x7f]")
_SPECIAL = re.compile(r"[^a-zA-Z0-9 \t\x00-\x08\x0b-\x1f\x7f-\U0010ffff]")
_WIDE = re.compile(r"[\U00010000-\U0010ffff]")


def estimate_tokens(value):
    """Mixed-script approximation, biased high for code, IDs and non-Latin text.

    Counts code points, not serialized bytes. A run of identifiers/encoded text
    does not receive the same discount as continuous English prose.
    """
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if not text:
        return 0
    ascii_count = len(text) if text.isascii() else len(_ASCII.findall(text))
    dense = sum(m.end()-m.start() for m in _WORD.finditer(text))
    # tenths of a token: 3.3 Latin letters, ~1.4 symbols, ~1.3 per Han
    # character, >2 per astral symbol. Not a vendor vocabulary or a bill.
    return (ascii_count*3 + dense*3 + len(_SPECIAL.findall(text))*4
            + (len(text)-ascii_count)*13 + len(_WIDE.findall(text))*14 + 9)//10


def _loaded_encoder(model):
    # tiktoken.get_encoding can download a vocabulary. Never call it here.
    # Accept only an already registered local tokenizer for the actual model.
    reg = sys.modules.get("tiktoken.registry")
    api = sys.modules.get("tiktoken")
    if not reg or not api or not model:
        return None
    try:
        return reg.ENCODINGS.get(api.encoding_name_for_model(model))
    except (KeyError, ValueError, AttributeError):
        return None


def estimate_request(payload, model=""):
    """Return input, method. Do not tokenize inline PNG/base64 as chat prose."""
    messages = payload.get("messages", [])
    images = 0
    clean = []
    for message in messages if isinstance(messages, list) else ():
        if isinstance(message, dict) and isinstance(message.get("content"), list):
            parts = []
            for part in message["content"]:
                if isinstance(part, dict) and part.get("type") in ("image_url", "input_image"):
                    # Scheduling allowance only. No official image pricing is inferred.
                    images += 1
                else:
                    parts.append(part)
            message = {**message, "content":parts}
        clean.append(message)
    trimmed = {k:v for k,v in payload.items() if k in ("tools","functions","input","instructions","response_format")}
    if clean:
        trimmed["messages"] = clean
    text = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":"))
    encoder = _loaded_encoder(model)
    if encoder:
        try:
            size = len(encoder.encode_ordinary(text))
            method = "local_tokenizer"
        except Exception:
            encoder = None
    if not encoder:
        size,method = estimate_tokens(text),"mixed_script_v1"
    return size+4*len(clean)+4+images*2048, method+("+image_estimate" if images else "")


def estimate_response(payload):
    if not isinstance(payload, dict):
        return 0
    data = payload.get("choices", [])
    replies = [c["message"] for c in data if isinstance(c,dict) and isinstance(c.get("message"),dict)] if isinstance(data,list) else []
    if replies:
        return sum(estimate_tokens({k:v for k,v in r.items() if k != "role" and v}) for r in replies)
    return estimate_tokens(payload.get("output", "")) if payload.get("output") else 0
