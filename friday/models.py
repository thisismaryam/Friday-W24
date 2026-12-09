"""The two models FRIDAY can answer with, and the pretend one the tests and the practice incident use.

primary  the free cloud model. Its address and name come from .env, like week 23's server: FRIDAY_BASE_URL and
         FRIDAY_MODEL (Groq's free gpt-oss by default), the key from GROQ_API_KEY. Never committed.
backup   the model you switch to when the primary is down or out of quota. By default a local Ollama model
         (FRIDAY_BACKUP_BASE_URL / FRIDAY_BACKUP_MODEL), which needs no key and no quota.

FRIDAY_BACKEND=fake (the default) swaps both for PretendModel, so nothing touches the network and no key is needed.
"""
import json
import os
import random
import time


class ModelError(Exception):
    """The model call failed in a way the provider told us about. kind: down, quota, timeout or bad_reply."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


class PretendModel:
    """A model that answers instantly with a made-up reply. For the primary, data/fault.json can break it on
    purpose: {"primary": "down" | "slow" | "quota" | "garbage" | "ok"}. The backup is never affected."""

    def __init__(self, name, fault_path="", latency_ms=(15, 45), slow_s=None, rng=None, sleep=time.sleep):
        self.name = name
        self.fault_path = fault_path
        self.latency_ms = latency_ms
        self.slow_s = slow_s if slow_s is not None else float(os.environ.get("FRIDAY_SLOW_S", "5"))
        self.rng = rng or random.Random()
        self.sleep = sleep

    def fault(self):
        if self.name != "primary" or not self.fault_path:
            return "ok"
        try:
            with open(self.fault_path, encoding="utf-8") as f:
                return json.load(f).get("primary", "ok")
        except (OSError, ValueError, AttributeError):
            return "ok"

    def ask(self, question, timeout):
        fault = self.fault()
        if fault == "down":
            raise ModelError("down", "pretend primary model is down (HTTP 503)")
        if fault == "quota":
            raise ModelError("quota", "pretend primary model is out of quota (HTTP 429)")
        if "!!crash" in question:      # a made-up bug: any question holding this marker crashes the handler
            raise RuntimeError("pretend crash inside FRIDAY")
        delay = self.slow_s if fault == "slow" else self.rng.uniform(*self.latency_ms) / 1000
        self.sleep(delay)
        if fault == "garbage":
            return ""
        return f"({self.name} model) Here is a pretend answer."


class OpenAICompatModel:
    """Any OpenAI-compatible chat endpoint: Groq, Ollama, OpenRouter. Used only when FRIDAY_BACKEND=live."""

    def __init__(self, name, base_url, model, api_key=""):
        self.name, self.base_url, self.model, self.api_key = name, base_url.rstrip("/"), model, api_key

    def ask(self, question, timeout):
        import requests
        headers = {"Authorization": "Bearer " + self.api_key} if self.api_key else {}
        body = {"model": self.model, "messages": [{"role": "user", "content": question}], "stream": False}
        try:
            r = requests.post(self.base_url + "/chat/completions", json=body, headers=headers, timeout=timeout)
        except requests.Timeout as exc:
            raise ModelError("timeout", f"{self.name} model timed out") from exc
        except requests.RequestException as exc:
            raise ModelError("down", f"{self.name} model unreachable: {type(exc).__name__}") from exc
        if r.status_code == 429:
            raise ModelError("quota", f"{self.name} model says HTTP 429 (rate or daily limit)")
        if r.status_code >= 400:
            raise ModelError("down", f"{self.name} model answered HTTP {r.status_code}")
        try:
            return r.json()["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelError("bad_reply", f"{self.name} model sent a reply FRIDAY cannot read") from exc


def build_models(settings):
    """{"primary": ..., "backup": ...} for the configured backend."""
    if settings.backend == "live":
        return {
            "primary": OpenAICompatModel("primary", os.environ.get("FRIDAY_BASE_URL", "https://api.groq.com/openai/v1"),
                                         os.environ.get("FRIDAY_MODEL", "openai/gpt-oss-120b"),
                                         os.environ.get("GROQ_API_KEY", "")),
            "backup": OpenAICompatModel("backup", os.environ.get("FRIDAY_BACKUP_BASE_URL", "http://localhost:11434/v1"),
                                        os.environ.get("FRIDAY_BACKUP_MODEL", "qwen3:1.7b"),
                                        os.environ.get("FRIDAY_BACKUP_API_KEY", "")),
        }
    return {"primary": PretendModel("primary", settings.fault_path), "backup": PretendModel("backup")}
