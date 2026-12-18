"""Pluggable inference backends.

1. demo  - rule-based, zero dependencies, always works (labelled demo mode)
2. api   - any OpenAI-compatible chat endpoint, configured by env vars
3. local - transformers + PEFT loading the published LoRA adapter (optional deps)
"""

from __future__ import annotations

import json
import os
import urllib.request

from .core import PROMPT_TEMPLATE, Diagnosis, parse_model_output
from .rules import diagnose_demo

DEFAULT_ADAPTER = "audience024/adaption_logmedic_incident_diagnosis"
DEFAULT_BASE_MODEL = "Qwen/Qwen3.5-2B"


class DemoBackend:
    name = "demo"

    def diagnose(self, log_text: str) -> Diagnosis:
        return diagnose_demo(log_text)


class OpenAICompatBackend:
    """POST {base}/chat/completions. Configure via environment:

    LOGMEDIC_API_BASE   e.g. https://api.prod.adaptionlabs.ai/api/v1
    LOGMEDIC_API_KEY    bearer token
    LOGMEDIC_API_MODEL  model name served by the endpoint
    """

    name = "api"

    def __init__(self, base: str | None = None, api_key: str | None = None,
                 model: str | None = None, timeout: float = 60.0):
        self.base = (base or os.environ.get("LOGMEDIC_API_BASE", "")).rstrip("/")
        self.api_key = api_key or os.environ.get("LOGMEDIC_API_KEY", "")
        self.model = model or os.environ.get("LOGMEDIC_API_MODEL", "")
        self.timeout = timeout
        if not self.base or not self.model:
            raise RuntimeError(
                "API backend needs LOGMEDIC_API_BASE and LOGMEDIC_API_MODEL "
                "(and usually LOGMEDIC_API_KEY) environment variables."
            )

    def diagnose(self, log_text: str) -> Diagnosis:
        payload = json.dumps({
            "model": self.model,
            "messages": [{"role": "user",
                          "content": PROMPT_TEMPLATE.format(log=log_text)}],
            "temperature": 0.2,
        }).encode()
        request = urllib.request.Request(
            f"{self.base}/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.api_key}"}
                        if self.api_key else {})},
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as resp:
            data = json.load(resp)
        text = data["choices"][0]["message"]["content"]
        return parse_model_output(text, mode="api")


class LocalHFBackend:
    """Load base model + LoRA adapter with transformers/PEFT (lazy imports).

    Env overrides: LOGMEDIC_BASE_MODEL, LOGMEDIC_ADAPTER (HF id or local path).
    Install extras first: pip install 'logmedic[local]'
    """

    name = "local"

    def __init__(self, base_model: str | None = None,
                 adapter: str | None = None, max_new_tokens: int = 512):
        self.base_model = base_model or os.environ.get(
            "LOGMEDIC_BASE_MODEL", DEFAULT_BASE_MODEL)
        self.adapter = adapter or os.environ.get(
            "LOGMEDIC_ADAPTER", DEFAULT_ADAPTER)
        self.max_new_tokens = max_new_tokens
        self._pipe = None

    def _load(self):
        if self._pipe is not None:
            return self._pipe
        try:
            import torch
            from peft import PeftModel
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:
            raise RuntimeError(
                "Local backend needs optional deps: pip install 'logmedic[local]'"
            ) from exc
        tokenizer = AutoTokenizer.from_pretrained(self.adapter)
        model = AutoModelForCausalLM.from_pretrained(
            self.base_model,
            torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
            device_map="auto" if torch.cuda.is_available() else None,
        )
        model = PeftModel.from_pretrained(model, self.adapter)
        model.eval()
        self._pipe = (tokenizer, model, torch)
        return self._pipe

    def diagnose(self, log_text: str) -> Diagnosis:
        tokenizer, model, torch = self._load()
        prompt = PROMPT_TEMPLATE.format(log=log_text)
        messages = [{"role": "user", "content": prompt}]
        if getattr(tokenizer, "chat_template", None):
            text = tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True)
        else:
            text = prompt
        inputs = tokenizer(text, return_tensors="pt").to(model.device)
        with torch.no_grad():
            output = model.generate(
                **inputs, max_new_tokens=self.max_new_tokens,
                do_sample=False, pad_token_id=tokenizer.eos_token_id)
        generated = tokenizer.decode(
            output[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)
        return parse_model_output(generated, mode="local")


def get_backend(name: str = "auto"):
    if name == "demo":
        return DemoBackend()
    if name == "api":
        return OpenAICompatBackend()
    if name == "local":
        return LocalHFBackend()
    if name == "auto":
        if os.environ.get("LOGMEDIC_API_BASE") and os.environ.get("LOGMEDIC_API_MODEL"):
            return OpenAICompatBackend()
        return DemoBackend()
    raise ValueError(f"Unknown backend: {name!r} (use demo, api, local, auto)")
