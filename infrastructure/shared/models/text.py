"""Small JSON-generating text model client."""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError
from infrastructure.utils.presentation.model_io import http_client, invoke, record_event


JSON_OUTPUT_RULE = "Return exactly one JSON object without Markdown."
REASONING_MODES = {"auto", "provider", "none", "low", "high", "max"}


class TruncatedOutput(ValueError):
    """finish_reason=length; content keeps the partial text so callers can recover complete records."""
    def __init__(self, content: str, message: str):
        super().__init__(message)
        self.content = content


def read_json_object(content: str) -> dict:
    """Read one JSON object, tolerating content appended after the answer."""
    text = content.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        # Providers occasionally append a second object or prose after the answer.
        if not text.startswith("{") or "Extra data" not in error.msg:
            raise
        value, _ = json.JSONDecoder().raw_decode(text)
        return value


def reasoning_rejected(error):
    """Only retry controls when the endpoint explicitly rejects those fields."""
    message = str(error).lower()
    return getattr(error, "status_code", None) in {400, 422} and any(
        word in message for word in ("unsupported", "unknown", "unrecognized", "not supported", "not allowed", "unexpected")) and any(
        word in message for word in ("thinking", "reasoning_effort"))


def reasoning_arguments(name, mode):
    """Translate configured reasoning to the provider's documented request fields."""
    if mode == "auto":
        mode = "low"
    if mode == "provider":
        return {}
    if name.lower().startswith("deepseek"):
        if mode == "none":
            return {"extra_body": {"thinking": {"type": "disabled"}}}
        return {"reasoning_effort": mode, "extra_body": {"thinking": {"type": "enabled"}}}
    return {"reasoning_effort": mode}


class TextModel:
    """Transport for structured stage proposals and file-edit responses."""
    def __init__(self, *, json_mode: bool = True, implementation: bool = False) -> None:
        """Read compiler/.env and configure the text model client; reject missing credentials or model name.

        implementation=True marks stages that write code from an accepted design (05, 08, 10, 12);
        IMPLEMENTATION_REASONING overrides MODEL_REASONING for them.
        """
        load_dotenv(Path(__file__).resolve().parents[3] / ".env", encoding="utf-8-sig")
        self.name = os.getenv("MODEL") or "deepseek-v4-flash"
        api_key = os.getenv("OPENAI_API_KEY")
        if not self.name or not api_key:
            raise ValueError("Set MODEL and OPENAI_API_KEY in compiler/.env")
        try:
            self.max_output_tokens = int(os.getenv("MAX_OUTPUT_TOKENS", "8192"))
        except ValueError as error:
            raise ValueError("MAX_OUTPUT_TOKENS must be a positive integer") from error
        if self.max_output_tokens < 1:
            raise ValueError("MAX_OUTPUT_TOKENS must be a positive integer")
        self.reasoning = os.getenv("MODEL_REASONING", "none").lower()
        if implementation and os.getenv("IMPLEMENTATION_REASONING"):
            self.reasoning = os.getenv("IMPLEMENTATION_REASONING").lower()
        if self.reasoning not in REASONING_MODES:
            raise ValueError("MODEL_REASONING and IMPLEMENTATION_REASONING must be auto, provider, none, low, high or max")
        self._reasoning_supported = True
        self.json_mode = json_mode
        self._token_parameter = "max_completion_tokens"
        self.client = OpenAI(
            api_key=api_key,
            base_url=os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1",
            timeout=600, max_retries=2,
            http_client=http_client(),
        )

    def _request(self, **arguments):
        """Apply one output budget to JSON calls, with legacy endpoint compatibility."""
        while True:
            options = dict(arguments)
            if not getattr(self, "_reasoning_supported", True):
                options.pop("reasoning_effort", None)
                options.pop("extra_body", None)
            try:
                return invoke(self.client, {**options, self._token_parameter: self.max_output_tokens})
            except OpenAIError as error:
                message = str(error).lower()
                rejected = getattr(error, "status_code", None) in {400, 422} and any(
                    word in message for word in ("unsupported", "unknown", "unrecognized", "not supported", "not allowed", "unexpected"))
                if rejected and self._token_parameter == "max_completion_tokens" and "max_completion_tokens" in message:
                    self._token_parameter = "max_tokens"
                    continue
                if getattr(self, "_reasoning_supported", True) and reasoning_rejected(error):
                    self._reasoning_supported = False
                    print("Provider rejected reasoning controls; using provider defaults.", flush=True)
                    continue
                raise

    def _complete(self, instructions: str, payload: dict, mode: str):
        try:
            return self._request(
                model=self.name,
                messages=[
                    {"role": "system", "content": instructions.rstrip() + "\n" + JSON_OUTPUT_RULE},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                **({"response_format": {"type": "json_object"}} if getattr(self, "json_mode", True) else {}),
                **reasoning_arguments(self.name, mode),
            )
        except OpenAIError as error:
            raise RuntimeError(f"Text model request failed: {error}") from error

    def generate_json(self, instructions: str, payload: dict) -> dict:
        """Request JSON using the stage prompt and serialized task data.

        A truncated response with reasoning enabled is retried once with reasoning disabled: in recorded
        runs most truncations spent >=80% of the cap on reasoning, and a larger cap did not help.
        """
        mode = getattr(self, "reasoning", "low")
        response = self._complete(instructions, payload, mode)
        if (truncated(response) and mode not in {"none", "provider"}
                and getattr(self, "_reasoning_supported", True)):
            usage = response.usage.model_dump() if response.usage else {}
            record_event("reasoning_fallback", reasoning=mode, usage=usage)
            print(f"Output truncated with reasoning={mode}; retrying once with reasoning disabled.", flush=True)
            response = self._complete(instructions, payload, "none")
        if truncated(response):
            raise TruncatedOutput(response.choices[0].message.content or "",
                f"Model output was truncated (finish_reason=length). The output budget is "
                f"{self.max_output_tokens} tokens including reasoning; this is not an input-length error. "
                "Return a complete JSON object with only necessary edits; omit unchanged files. "
                "Do not spend the entire budget restating the task.")
        if response.choices and getattr(response.choices[0].message, "refusal", None):
            raise ValueError(f"Text model refused the request: {response.choices[0].message.refusal}")
        if not response.choices or not response.choices[0].message.content:
            raise ValueError("Text model returned empty content")
        content = response.choices[0].message.content.strip()
        return read_json_object(content)


def truncated(response) -> bool:
    return bool(response.choices) and response.choices[0].finish_reason == "length"
