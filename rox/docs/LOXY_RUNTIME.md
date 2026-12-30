# LOXY runtime in ROX

ROX is the desktop/runtime repository. Rox-AI is the training and model-improvement repository.

## Boundary

```text
Rox-AI
  training → evaluation → exported/deployed LOXY model
                         ↓
ROX.exe
  context → LOXY system contract → model endpoint → plan → permission → tools → verification
```

ROX deliberately does **not** import the Rox-AI training pipeline, datasets, tokenizer builders, or training configuration.

### What belongs in Rox-AI

- Qwen3 fine-tuning / QLoRA work
- dataset construction and curation
- training configurations
- training checkpoints and evaluation artifacts
- model conversion/export work

### What belongs in ROX

- the LOXY system/deployment contract
- project context assembly
- tool schemas and permissions
- agent-plan parsing and bounded execution
- simulator/filesystem/Git/experiment/verification tools
- audit events and user approval
- the desktop UI and `.exe`
- the adapter that calls the deployed LOXY model

## Model deployment

The local desktop uses an OpenAI-compatible endpoint. Ollama is the current development backend:

- URL: `http://127.0.0.1:11434/v1`
- current development model: `qwen3:0.6b`
- deployed specialized LOXY model: selected with `ROX_LOXY_MODEL`

For example, once a trained LOXY artifact has been packaged into Ollama under the tag `loxy:0.6b`:

```powershell
$env:ROX_LOXY_MODEL="loxy:0.6b"
$env:ROX_LOXY_URL="http://127.0.0.1:11434/v1"
python -m rox.app
```

`ROX_LOXY_MODEL` takes precedence over `ROX_LOCAL_MODEL`. This lets development continue with `qwen3:0.6b` while the specialized model is being trained in Rox-AI.

## Runtime behavior

LOXY is not a raw chatbot in ROX. The desktop supplies:

1. project context;
2. the shared LOXY engineering system contract;
3. registered tool schemas;
4. local permission levels;
5. verification/observation tools;
6. execution results.

The model proposes. ROX validates and executes. The model must not be allowed to invent tools, permissions, execution results, or measurements.

For consequential work the normal loop is:

`OBSERVE → UNDERSTAND → PLAN → APPROVE → ACT → VERIFY → REPORT`

Real measurements and ROX verification results are authoritative over model assumptions.
