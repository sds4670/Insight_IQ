# Embedding model

- **Model:** `sentence-transformers/all-MiniLM-L6-v2`
- **Revision (commit hash):** `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`
- **Local path:** `insightiq/models/all-MiniLM-L6-v2` (gitignored)
- **Downloaded once** via `huggingface_hub.snapshot_download` pinned to the commit above.

## Runtime is offline
- `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` are set in the backend image.
- The container mounts `./models` read-only at `/app/models` and sets
  `INSIGHTIQ_MODEL_DIR=/app/models`; the model is loaded from that folder only.
- Proven by `backend/tests/test_retrieval.py::test_runtime_touches_no_network`,
  which blocks all outbound sockets and still embeds successfully.

Only `model.safetensors` (~90 MB) is loaded at runtime; the snapshot also contains
other serialization formats (pytorch/tf/rust/onnx/openvino), which are unused.
