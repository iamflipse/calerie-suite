"""The local language model. It runs on this machine (Ollama by default); health data is never sent anywhere else.
It only words findings that code has already computed, and `check_numbers` rejects any figure it makes up."""
import os, re, json, urllib.request

URL = os.environ.get("PLSI_LLM_URL", "http://127.0.0.1:11434")
MODEL = os.environ.get("PLSI_MODEL", "qwen2.5:7b")
KIND = os.environ.get("PLSI_LLM_KIND", "ollama")          # "ollama" or "openai" (any OpenAI-compatible local server)


def _post(path, body, timeout):
    req = urllib.request.Request(URL.rstrip("/") + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def available():
    try:
        urllib.request.urlopen(URL.rstrip("/") + ("/api/tags" if KIND == "ollama" else "/v1/models"), timeout=3); return True
    except Exception:
        return False


def chat(system, user, max_tokens=700, timeout=240, temperature=0.2):
    """-> text, or None when no local model is running."""
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    try:
        if KIND == "ollama":
            r = _post("/api/chat", {"model": MODEL, "messages": msgs, "stream": False, "keep_alive": "2m",
                                    "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 8192}}, timeout)
            return (r.get("message") or {}).get("content", "").strip() or None
        r = _post("/v1/chat/completions", {"model": MODEL, "messages": msgs, "max_tokens": max_tokens, "temperature": temperature}, timeout)
        return r["choices"][0]["message"]["content"].strip() or None
    except Exception:
        return None


_NUM = re.compile(r"(?<![A-Za-z])-?\d+(?:[.,]\d+)?")


def check_numbers(text, facts):
    """Every number in the model's text must also appear in the facts it was given (allowing rounding).
    Returns the numbers that do not: an empty list means the text invented nothing."""
    def nums(s): return [float(x.replace(",", "")) for x in _NUM.findall(s.replace(",", ""))]
    known = nums(facts); bad = []
    for n in nums(text):
        if abs(n) <= 3 and float(n).is_integer(): continue           # list numbering and "one or two"
        if not any(abs(n - k) <= max(0.051, abs(k) * 0.011) or abs(n - round(k)) < 1e-9 or abs(abs(n) - abs(k)) <= max(0.051, abs(k) * 0.011) for k in known):
            bad.append(n)
    return bad
