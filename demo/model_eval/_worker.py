"""Private child of the evaluator. No user interface, inherited secrets or disk records."""
import json
import os
import sys
from pathlib import Path


def read():
    line = sys.stdin.buffer.readline(512 * 1024)
    if not line.endswith(b"\n"):
        raise EOFError
    return json.loads(line)


def send(**data):
    sys.stdout.buffer.write(json.dumps(data, allow_nan=False, separators=(",", ":")).encode() + b"\n")
    sys.stdout.buffer.flush()


def offline(event, args):
    if event.startswith(("socket.connect", "socket.bind", "socket.getaddrinfo", "subprocess.")):
        raise RuntimeError("offline only")


def serve(approved=False):
    sys.path.append(sys.argv[1])
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from demo.model_eval.cost import MODEL, MAX_OUTPUT, WIRE_LIMIT
    from demo.model_eval.fixtures import MODES, reply
    from demo.model_eval.protocol import schema, INSTRUCTIONS

    boot = read()
    mode = boot["mode"]
    if mode in MODES:
        sys.addaudithook(offline)
        key = "in-memory-test"
    elif approved and mode == "authorized_batch":
        # Boot material only arrives over a private pipe after pilot approval.
        from demo.model_eval.pilot import fingerprint
        if boot.get("approval") != fingerprint():
            return
        key = boot.pop("secret")
        if type(key) is not str or not key:
            return
    else:
        return
    import httpx
    import openai
    if (openai.__version__, httpx.__version__) != ("2.54.0", "0.28.1"):
        send(error="version")
        return

    network = httpx.HTTPTransport(retries=0, trust_env=False) if mode == "authorized_batch" else None
    turn = 0

    def transport(request):
        nonlocal sent
        body = json.loads(request.content)
        if (sent or request.method != "POST" or str(request.url) != "https://api.openai.com/v1/responses"
                or len(request.content) > WIRE_LIMIT or body != expected or body["model"] != MODEL
                or body["store"] is not False or body["parallel_tool_calls"] is not False
                or body["max_output_tokens"] != MAX_OUTPUT or body["service_tier"] != "default"
                or body["instructions"] != INSTRUCTIONS or body["tool_choice"] != "required"
                or not all(tool == schema(tool["name"]) for tool in body["tools"])):
            raise RuntimeError("unexpected request")
        # Ask the parent to recheck revocation and deadlines after SDK serialization.
        send(prepared=True)
        if read() != {"proceed": True}:
            raise RuntimeError("withdrawn")
        sent = True
        send(post=True)
        if network is not None:
            return network.handle_request(request)
        return reply(request, body, mode, turn, httpx)

    # No automatic proxy, environment defaults, redirects, retry loop or SDK telemetry endpoint.
    http = httpx.Client(transport=httpx.MockTransport(transport), follow_redirects=False, trust_env=False)
    try:
        with openai.OpenAI(http_client=http, base_url="https://api.openai.com/v1/", api_key=key,
                           timeout=3.0, max_retries=0) as client:
            create = client.responses.create
            send(ready=True, pid=os.getpid())
            while True:
                expected = read()
                turn += 1
                if turn > 6:
                    return
                sent = False
                try:
                    response = create(**expected)
                    send(response=response.model_dump(mode="json", exclude_none=True))
                except openai.RateLimitError:
                    send(error="rate_limit")
                except openai.APITimeoutError:
                    send(error="provider_timeout")
                except openai.APIStatusError as exc:
                    send(error="redirect" if 300 <= exc.status_code < 400 else "http_status")
                except openai.APIConnectionError:
                    send(error="transport")
                except Exception:
                    send(error="protocol")
    finally:
        if network is not None:
            network.close()


def main(approved=False):
    try:
        serve(approved)
    except EOFError:
        pass
    except Exception:
        send(error="worker")


if __name__ == "__main__":
    main()
