"""Session-local Codex Responses adapter for explicitly selected chat providers."""

import json
import re
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import httpx

MODELS = {
    "codex-deepseek-flash": "deepseek-flash",
    "codex-deepseek-v4-pro": "deepseek-v4-pro",
    "codex-glm-5.3-flash": "zai-org/GLM-5.3-Flash",
}


def text(value):
    if isinstance(value, str):
        return value
    if any(part.get("type") not in ("input_text", "output_text", "text") for part in value):
        raise ValueError("Unsupported attachment")
    return "\n".join(part["text"] for part in value)


def message_content(value, model):
    if isinstance(value, str) or not any(x.get('type') == 'input_image' for x in value):
        return text(value)
    if model == 'deepseek-v4-pro':
        raise ValueError('Image input unavailable')
    parts = []
    for part in value:
        if part.get('type') == 'input_image':
            url = part.get('image_url', '')
            if not re.fullmatch(r'data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/]+=*', url):
                raise ValueError('Expected inline image')
            parts.append(dict(type='image_url', image_url=dict(url=url)))
        else:
            parts.append(dict(type='text', text=text([part])))
    return parts


def translate(req, model, reasoning, effort):
    messages = []
    if req.get("instructions"):
        messages.append(dict(role="system", content=req["instructions"]))
    for item in req["input"]:
        kind = item.get("type", "message")
        if kind == "message":
            role = item["role"]
            messages.append(
                dict(role="system" if role == "developer" else role, content=message_content(item["content"], model))
            )
        elif kind == "function_call":
            call = dict(
                id=item["call_id"],
                type="function",
                function=dict(name=item["name"], arguments=item["arguments"]),
            )
            if not messages or "tool_calls" not in messages[-1]:
                messages.append(
                    dict(
                        role="assistant",
                        content="",
                        tool_calls=[],
                        reasoning_content=reasoning.get(call["id"], ""),
                    )
                )
            messages[-1]["tool_calls"].append(call)
        elif kind == "function_call_output":
            messages.append(
                dict(role="tool", tool_call_id=item["call_id"], content=message_content(item["output"], model))
            )
        elif kind != "reasoning":
            raise ValueError("Unsupported input type")
    body = dict(model=model, messages=messages, max_tokens=8192)
    tools = [
        dict(
            type="function",
            function={k: t[k] for k in ("name", "description", "parameters") if k in t},
        )
        for t in req.get("tools", [])
        if t["type"] == "function"
    ]
    if tools:
        body["tools"] = tools
    if effort:
        if effort not in ("low", "high", "max"):
            raise ValueError("Unsupported effort")
        body["reasoning_effort"] = effort
        if model.startswith("deepseek"):
            body["thinking"] = {"type": "enabled"}
    return body


def request_chat(body):
    ds, a, sf, b = (
        Path(
            os.environ.get(
                "SUPERAGENT_PROVIDER_FILE", Path.home() / "Downloads" / "apis_for_codex.txt"
            )
        )
        .read_text("utf-8-sig")
        .split()
    )
    if (ds.lower(), sf.lower()) != ("deepseek", "siliconflow"):
        raise ValueError("Credential format")
    glm = body["model"].startswith("zai-org/")
    url = "https://api.siliconflow.cn/v1" if glm else "https://api.deepseek.com"
    r = httpx.post(
        url + "/chat/completions",
        headers={"Authorization": "Bearer " + (b if glm else a)},
        json=body,
        timeout=150,
    )
    r.raise_for_status()
    return r.json()


def events(result, reasoning):
    choice = result["choices"][0]
    msg = choice["message"]
    uid = secrets.token_hex(12)
    if choice["finish_reason"] not in ("stop", "tool_calls"):
        raise ValueError("Incomplete response")
    response = dict(id="resp_" + uid, object="response", status="in_progress", output=[])
    yield dict(type="response.created", response=response.copy())
    items = []
    if msg.get("content"):
        items.append(
            dict(
                type="message",
                id="msg_" + uid,
                role="assistant",
                status="completed",
                content=[dict(type="output_text", text=msg["content"], annotations=[])],
            )
        )
    for call in msg.get("tool_calls", []):
        reasoning[call["id"]] = msg.get("reasoning_content") or ""
        items.append(
            dict(
                type="function_call",
                id="fc_" + secrets.token_hex(10),
                call_id=call["id"],
                name=call["function"]["name"],
                arguments=call["function"]["arguments"],
                status="completed",
            )
        )
    if not items:
        raise ValueError("Empty response")
    for i, item in enumerate(items):
        start = dict(item, status="in_progress")
        if item["type"] == "message":
            start["content"] = []
        else:
            start["arguments"] = ""
        yield dict(type="response.output_item.added", output_index=i, item=start)
        if item["type"] == "message":
            yield dict(
                type="response.output_text.delta",
                output_index=i,
                item_id=item["id"],
                content_index=0,
                delta=msg["content"],
            )
        yield dict(type="response.output_item.done", output_index=i, item=item)
    u = result.get("usage", {})
    response.update(
        status="completed",
        output=items,
        usage=dict(
            input_tokens=u.get("prompt_tokens", 0),
            output_tokens=u.get("completion_tokens", 0),
            total_tokens=u.get("total_tokens", 0),
        ),
    )
    yield dict(type="response.completed", response=response)


class Bridge:
    def __init__(self, alias, send=request_chat):
        self.effort = None
        token = secrets.token_urlsafe(32)
        reasoning = {}
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_error(404)

            def do_POST(self):
                if self.path != "/" + token + "/responses" or self.headers.get("Origin"):
                    self.send_error(403)
                    return
                try:
                    n = int(self.headers["Content-Length"])
                    if not 0 < n <= 32000000:
                        raise ValueError()
                    req = json.loads(self.rfile.read(n))
                    if req["model"] != alias:
                        raise ValueError("Unexpected model")
                    body = translate(req, MODELS[alias], reasoning, bridge.effort)
                    result = send(body)
                    data = "".join(
                        "event: " + e["type"] + "\ndata: " + json.dumps(e) + "\n\n"
                        for e in events(result, reasoning)
                    ).encode()
                except Exception as exc:
                    status = (
                        exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else 400
                    )
                    self.send_error(
                        400, "Provider request failed: " + type(exc).__name__ + " " + str(status)
                    )
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/{token}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def overrides(self):
        return [
            'model_provider="localchat"',
            'model_providers.localchat={name="Local Chat",base_url="'
            + self.url
            + '",wire_api="responses",request_max_retries=0,stream_max_retries=0}',
            'web_search="disabled"',
        ]

    def close(self):
        self.server.shutdown()
        self.server.server_close()
