# Observing incremental speech in the Interaction Tester

A test case can use `start_session_options` to pass a mapping directly to the
service's `request.start_session` object. The service decides which options it
supports. `incremental_input` in that mapping takes precedence over the existing
case-level `incremental_input` setting. Cases without options keep their normal
session-start behavior.

For a streaming test, an `incremental_speech_content` user turn can include
`sse_observation`. This subscribes and waits for `INIT` before sending revisions
and uses the same connection for the final response. The last revision is the
finalization; give only that revision to test a final-only turn. For example:

```json
{
  "speaker": "user",
  "incremental_speech_content": [
    [{"utterance": "Which drawer holds the spare?"}],
    [{"utterance": "Which drawer holds the spare?"}]
  ],
  "sse_observation": {
    "interim_hold_seconds": 1.5,
    "useful_text_markers": ["top drawer", "upper drawer"]
  }
}
```

The optional hold is 0–10 seconds after **each** interim acknowledgement. The
result's `sse_observations` list contains the interaction `entry_index`, event
names, and receive times relative to the start of the finalization request.
Negative times mean the event was seen before finalization. Control payloads are
not recorded. `first_useful_text_seconds` is the first time the accumulated text
contains any marker (case-insensitive), or the first non-whitespace text if no
markers were given. `null` means no marker arrived or finalization was not sent.

This measures client-observed SSE timing, not playback or how the server
generated the answer. Use server-side evidence if a test must distinguish
reusing an earlier result from generating the same answer again.
