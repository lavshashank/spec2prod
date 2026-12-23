"""AI providers other than Claude. They all speak the OpenAI chat completions format, so one client covers them."""
import json
import re
import time
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError

from . import config, store
from .pdf import SpecError

# id: name, base URL, where to create a key
PROVIDERS = {
    "claude": ("Claude", "", "https://platform.claude.com/settings/keys"),
    "gemini": ("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "https://aistudio.google.com/apikey"),
    "openai": ("OpenAI", "https://api.openai.com/v1", "https://platform.openai.com/api-keys"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "https://openrouter.ai/settings/keys"),
    "groq": ("Groq", "https://api.groq.com/openai/v1", "https://console.groq.com/keys"),
    "custom": ("Other", "", ""),
}
NOT_CHAT = re.compile(r"embed|tts|audio|image|imagen|veo|whisper|speech|transcribe|moderation|realtime|live|dall-e|sora|aqa|guard|rerank|lyria|robotics|computer-use", re.I)


def available():
    """A link of the user's own would let cloud users reach the server's private network, so it is for local use only."""
    return [p for p in PROVIDERS if p != "custom" or not config.CLOUD]


def choice(owner):
    return {"active": "", "models": {}, **(store.get("ai", owner, owner) or {})}


def _choose(owner, provider, model=None):
    c = choice(owner)
    c["active"] = provider
    if model:
        c["models"][provider] = model
    store.put("ai", owner, c, owner)


def forget(owner, provider):
    c = choice(owner)
    c["models"].pop(provider, None)
    if c["active"] == provider:
        c["active"] = ""
    store.put("ai", owner, c, owner)


def client(owner, provider=None, model=None):
    """The client for the chosen provider, or None when that is Claude or nothing is ready."""
    c = choice(owner)
    provider = provider or c["active"]
    secret = store.connection(owner, provider) if provider in available() and provider != "claude" else None
    model = model or c["models"].get(provider)
    return Client(owner, provider, secret, model) if secret and model else None


def connect(owner, provider, key, url=""):
    base = PROVIDERS[provider][1]
    if provider == "custom":
        base = url.strip().rstrip("/").removesuffix("/chat/completions")
        u = urlparse(base)
        if not u.hostname or not (u.scheme == "https" or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1"))):
            raise SpecError("Enter a link that starts with https://, or http://localhost for a model on this computer.")
    elif not key:
        raise SpecError("Enter the API key.")
    c = Client(owner, provider, {"key": key, "url": base}, "")
    c.models()
    if provider == "openrouter":  # its model list is public, so it says nothing about the key
        c._http("GET", "/key")
    forget(owner, provider)
    label = urlparse(base).netloc if provider == "custom" else f"Key ending {key[-4:]}"
    store.save_connection(owner, provider, label, {"key": key, "url": base})


def use(owner, provider, model):
    """Switch to a provider. The model must answer and call a tool first, because the agent works through tools."""
    if provider == "claude":
        return _choose(owner, "claude")
    c = client(owner, provider, model)
    if not c:
        raise SpecError("Connect this provider and choose a model first.")
    ping = [{"type": "function", "function": {"name": "ready", "description": "Say that you are ready.", "parameters": {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]}}}]
    reply = c._ask("check", [{"role": "user", "content": "Call the ready tool with the word ok."}], ping)
    if not reply.get("tool_calls"):
        raise SpecError(f"{model} did not call a tool when asked, and the agent needs that. Choose another model.")
    _choose(owner, provider, model)


class Client:
    def __init__(self, owner, provider, secret, model):
        self.owner, self.provider, self.model = owner, provider, model
        self.name = PROVIDERS[provider][0] if provider != "custom" else "Your model"
        self._key, self._url = secret["key"], secret["url"]

    def _http(self, method, path, body=None):
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        for wait in (2, 8, None):
            try:
                r = httpx.request(method, self._url + path, headers=headers, json=body, timeout=httpx.Timeout(600 if body else 20, connect=15))
            except httpx.TimeoutException:
                raise SpecError(f"{self.name} took too long to answer. Retry, or choose a faster model.") from None
            except httpx.HTTPError:
                raise SpecError(f"Could not reach {self.name}. Check your connection and retry.") from None
            if wait is None or not (r.status_code == 429 or r.status_code >= 500) or not body:
                break
            time.sleep(wait)
        if r.status_code >= 400:
            raise SpecError(self._problem(r))
        try:
            return r.json()
        except ValueError:
            raise SpecError(f"{self.name} sent a reply that is not in the OpenAI format. Check the link.") from None

    def _problem(self, r):
        try:
            data = r.json()
            data = data[0] if isinstance(data, list) else data
            said = data["error"]["message"] if isinstance(data["error"], dict) else str(data["error"])
        except (ValueError, KeyError, IndexError, TypeError):
            said = ""
        said = " ".join(said.replace(self._key, "[key]").split() if self._key else said.split())[:300]
        if r.status_code in (401, 403) or "api key" in said.lower():
            return f"{self.name} did not accept that key."
        if r.status_code == 429:
            return f"{self.name} says this key is over its limit. " + (said or "Wait a minute and retry.")
        return f"{self.name} could not complete the request ({r.status_code}). {said}".strip()

    def models(self):
        """Chat models this key can use, by id."""
        data = self._http("GET", "/models")
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise SpecError(f"{self.name} did not list any models. Check the link.")
        ids = [str(m["id"]).removeprefix("models/") for m in rows if isinstance(m, dict) and m.get("id") and "tools" in (m.get("supported_parameters") or ["tools"])]
        return sorted({i for i in ids if not NOT_CHAT.search(i)})

    def _ask(self, task, messages, tools=None):
        body = {"model": self.model, "messages": messages} | ({"tools": tools} if tools else {})
        data = self._http("POST", "/chat/completions", body)
        u = data.get("usage") or {}
        store.record_usage(self.owner, self.provider, self.model, task, u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0)
        try:
            pick = data["choices"][0]
            message = pick["message"]
        except (KeyError, IndexError, TypeError):
            raise SpecError(f"{self.name} sent an empty reply. Retry this step.") from None
        if pick.get("finish_reason") == "content_filter":
            raise SpecError(f"{self.name} declined this request.")
        if pick.get("finish_reason") == "length":
            raise SpecError(f"{self.name} ran out of room before finishing. Choose a model with a longer output limit.")
        return message

    def read(self, system, pages, shape):
        """Turn the spec's text into `shape`. Checked here rather than by the provider, since support for schemas varies."""
        spec = "\n\n".join(f"--- Page {i} ---\n{p}" for i, p in enumerate(pages, 1))
        ask = f"{spec}\n\nBuild the API model for this specification. Reply with one JSON object and nothing else. It must match this JSON schema:\n{json.dumps(shape.model_json_schema())}"
        messages = [{"role": "system", "content": system}, {"role": "user", "content": ask}]
        for _ in range(3):
            text = self._ask("read", messages).get("content") or ""
            try:
                m = shape.model_validate_json(text[text.find("{"):text.rfind("}") + 1])
                problems = m.problems()
            except ValidationError as error:
                problems = [f"{'.'.join(map(str, e['loc'])) or 'reply'}: {e['msg']}" for e in error.errors()[:15]]
            if not problems:
                return m
            messages = [*messages[:2], {"role": "assistant", "content": text or "{}"}, {"role": "user", "content": "Fix these problems and send the whole JSON object again: " + "; ".join(problems)}]
        raise SpecError(f"{self.name} could not turn this document into a usable API model. Try a stronger model, and check that the PDF is an API specification.")

    def loop(self, task, system, messages, tools, turns):
        """Run tools until the model answers. Returns the final text."""
        by_name = {t.name: t for t in tools}
        offered = []
        for t in tools:
            d = t.to_dict()
            s = d["input_schema"]
            props = {k: {x: v[x] for x in ("type", "description") if x in v} for k, v in s.get("properties", {}).items()}
            offered.append({"type": "function", "function": {"name": d["name"], "description": d["description"], "parameters": {"type": "object", "properties": props, "required": s.get("required", [])}}})
        messages = [{"role": "system", "content": system}, *messages]
        for _ in range(turns):
            reply = self._ask(task, messages, offered)
            calls = reply.get("tool_calls")
            if not calls:
                return (reply.get("content") or "").strip()
            messages.append(reply)  # unchanged: Gemini rejects the next turn if its signature is missing
            for call in calls:
                try:
                    out = by_name[call["function"]["name"]].call(json.loads(call["function"]["arguments"] or "{}"))
                except (KeyError, ValueError, SpecError) as error:
                    out = f"Error: {error}"
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": str(out)})
        return ""
