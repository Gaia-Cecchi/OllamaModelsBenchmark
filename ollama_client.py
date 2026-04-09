import json
import subprocess
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional


class OllamaClientError(Exception):
    pass


class OllamaClient:
    def __init__(self, base_url: str, timeout: float = 180.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request_json(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Content-Type": "application/json"}

        if payload is not None:
            data = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(url=url, method=method, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
                if not body:
                    return {}
                return json.loads(body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise OllamaClientError(f"HTTP {exc.code} on {path}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise OllamaClientError(f"Connection error on {path}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise OllamaClientError(f"Timeout calling {path}") from exc
        except json.JSONDecodeError as exc:
            raise OllamaClientError(f"Invalid JSON from {path}: {exc}") from exc

    def get_version(self) -> Dict[str, Any]:
        return self._request_json("GET", "/api/version")

    def list_models(self) -> List[str]:
        payload = self._request_json("GET", "/api/tags")
        models = payload.get("models", [])
        names = [m.get("name") for m in models if isinstance(m, dict) and m.get("name")]
        return sorted(names)

    def generate(
        self,
        model: str,
        prompt: str,
        seed: int,
        num_predict: int,
        temperature: float = 0.0,
        top_p: float = 1.0,
        keep_alive: Optional[str] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "seed": seed,
            "options": {
                "num_predict": num_predict,
                "temperature": temperature,
                "top_p": top_p,
            },
        }
        if keep_alive is not None:
            body["keep_alive"] = keep_alive

        return self._request_json("POST", "/api/generate", payload=body)

    def stop_model(self, model: str) -> None:
        try:
            subprocess.run(
                ["ollama", "stop", model],
                check=True,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise OllamaClientError("Ollama CLI not found. Install Ollama or ensure 'ollama' is on PATH.") from exc
        except subprocess.CalledProcessError as exc:
            output = exc.stderr.strip() or exc.stdout.strip()
            raise OllamaClientError(f"Failed to stop model '{model}': {output}") from exc
