# Device and role protocols

The public hardware API and commissioning desk are separate. The delivered program keeps only the hardware API. The [Python SDK](../packages/arc-robot-sdk) and [commission client](../containers/client/commission.py) are reference implementations.

## Devices

Use a ZeroMQ REQ socket with a TCP endpoint. A request and its reply each occupy one MessagePack frame. Keys and text are UTF-8 strings. Byte arrays are MessagePack binary values. The client sends a version, correlation ID, device name, method and keyword arguments.

```json
{"v":1,"id":"42","device":"arm_01","method":"move_linear","params":{"position":[0.4,0.1,0.2],"quaternion":[0,1,0,0],"speed":0.18}}
```

A successful motion submission returns a motion ID.

```json
{"v":1,"id":"42","result":"a-motion-id"}
```

A rejected request returns an error and no result.

```json
{"v":1,"id":"42","error":{"code":"busy","message":"A motion is already running"}}
```

Use the empty device name with `list_devices` and empty parameters for discovery. Each device exposes `get_info`. Invocable methods are explicitly registered. The [manual](../src/arc/playground/devices.md) gives parameters and units. Two extra instrument types are available in the editable installation. A sensor's `read` returns an array, and a drive's `set_control` takes a scalar `value` within the published `ctrlrange`.

- One request may be in flight per REQ socket. Wait for its reply before sending another. Motions continue after acceptance. Poll `motion_status` with `motion_id` and inspect the returned state.
- Use a unique ID for each call. It is for correlation only. A timed-out request may have been applied. The SDK replaces a timed-out socket and never automatically retries a movement.
- The request limit is 64 KiB. Parameters may contain finite numbers, strings, booleans, null, lists and string-keyed maps. The SDK limits responses to 32 MiB.
- Camera `read` returns `rgb` as row-major uint8 RGB and `depth` as little-endian float32 optical-axis metres. It also returns width, height, sequence, timestamp and revision. `warming_up` is retryable. Repeated reads can return the same exposure.

## Desk

Role containers get a private HTTP-over-Unix-socket endpoint at `$ARC_BRIDGE`. Send POST with a JSON object, Content-Length and the paths below. The maximum request body is 48 MiB. Only the role-specific endpoints are available. The supplied launcher also forwards local HTTP on 127.0.0.1 port 8219 to the same socket.

| Path | Caller | Request fields |
| --- | --- | --- |
| `/status` | Both | Empty object |
| `/help-request` | Engineer | `message`, optional `files`, optional `background` boolean |
| `/poll` | Engineer | Integer `id` from the initial reply |
| `/submit` | Engineer | `files` including main.py, `report` as a string |
| `/onsite` | Proxy | `files` including main.py, `bill` with incurred work |
| `/reply` | Proxy | `message`, `decision`, optional `bill`, `files`, and either `station` or `restock` |
| `/v1/chat/completions` | Authorized roles | Streaming chat completion envelope for the configured gateway |

File objects map relative POSIX paths to base64 strings. Use at most 128 regular files and 16 MiB decoded per object. Relative paths cannot escape the folder. The `station` field holds the complete edited project. `restock` is a boolean.

A background request returns `request_id` and `pending`. Polling is read-only. The final reply includes the disposition, message when supplied, cost summary, and any returned files encoded under `returned` with SHA-256 digests in `files`. A missing answer is recorded as `no_response`. The convenience CLI unpacks attachments at the requester. Fetch each completed CLI response with files once.

Decisions are `approved`, `partial`, `clarify` and `declined`. Work requires approval and a bill. If an installation fails validation, the proxy can receive `received: false` and a reason, revise the project and retry before the deadline. A successful reply ends that proxy session. A successful handoff ends the engineering shift.

A call can fail with HTTP 400 for invalid data, 403 for an exhausted allowance, 413 for an oversized request, or 502 for a service error. The gateway streams server-sent events. Do not store real credentials in role containers.

See [evaluation](evaluation.md) for the billing schema and evidence format.
