# ROX dependency and model licensing register

Last reviewed: 2026-12-31

This is an engineering screening register, not legal advice. A permissive license on a Python package does **not** automatically license its model weights, voice packs, datasets, bundled native libraries, or third-party assets.

## Current project dependencies and options

| Component | Role in ROX | Upstream license / terms | Commercial-use status |
|---|---|---|---|
| Godot Engine 4.6 | Simulator and physics | MIT | Generally permissive; retain copyright/license notices. Audit bundled third-party libraries and project assets separately. |
| Gymnasium | RL environment API | MIT | Generally permissive; retain notice. |
| Stable-Baselines3 (optional `rl` extra) | PPO training | MIT | Generally permissive; retain notice. |
| Vosk API (optional `speech` extra) | Offline speech recognition code | Apache-2.0 | Generally permissive; retain notices. **Each downloaded Vosk model has its own license/provenance and must be checked separately.** |
| pyttsx3 (optional `speech` extra) | Offline TTS wrapper | MPL-2.0 | Usable under MPL conditions; review file-level obligations. The actual system speech engine and installed voice assets have separate terms. |
| Ultralytics (optional `vision` extra) | YOLO inference | AGPL-3.0, with a separate Enterprise license | **Not approved for a closed-source commercial ROX product without an appropriate commercial license or an AGPL-compliant release of the complete relevant work.** This applies to Ultralytics code, training pipelines and models trained/fine-tuned with it. |
| Ollama | Local LLM runtime | MIT | Runtime is permissively licensed; every model downloaded through it has a separate model license and use restrictions. |

Upstream references:
- Godot: https://godotengine.org/license/
- Gymnasium: https://github.com/Farama-Foundation/Gymnasium/blob/main/LICENSE
- Stable-Baselines3: https://github.com/DLR-RM/stable-baselines3/blob/master/LICENSE
- Vosk API: https://github.com/alphacep/vosk-api
- pyttsx3: https://github.com/nateshmbhat/pyttsx3/blob/master/LICENSE
- Ultralytics: https://www.ultralytics.com/license
- Ollama: https://github.com/ollama/ollama/blob/main/LICENSE

## Explicit commercial-use gate

The optional `ultralytics` package in `pyproject.toml` is an AGPL-3.0 dependency. Do not assume that custom-trained weights, local inference, private deployment, or embedding it into a robot avoids the license conditions. Ultralytics states that a proprietary/commercial deployment needs an Enterprise license unless the applicable project is released under AGPL-3.0.

Until the project chooses and documents a compliant route:
- Keep Ultralytics optional and development-only.
- Do not ship it or an Ultralytics-trained model in a proprietary product.
- Evaluate an independently licensed Apache-2.0/MIT vision stack before commercial deployment.
- Recheck the exact upstream license and model terms at the time of release.

## Assets and model files requiring separate review

| Asset class | Current status | Required action before redistribution |
|---|---|---|
| `rox/Assets/*` OBJ, MTL, BBModel and generated Godot resources | No per-asset license/provenance evidence recorded in this repository | Identify author/source and obtain explicit license or replace with original assets. |
| Vosk model directories / archives | Not part of this code-level license register | Record exact model name, version, source URL, model license and redistribution terms. |
| YOLO `.pt` weights and exported models | Not part of this code-level license register | Record architecture, training code license, pretrained-weight license, dataset licenses and model redistribution terms. |
| Ollama model weights | Not part of this code-level license register | Record exact model ID/revision and model card/license. |
| Datasets and annotations | No complete dataset manifest recorded here | Record source, creator, license, consent/privacy constraints and redistribution permission for every dataset. |
| System voices / eSpeak or OS speech engines | Supplied by the host operating system or separate packages | Audit the exact engine and voice-pack licenses on each deployment platform. |

## Release checklist

- [ ] Generate a pinned software bill of materials for the exact release environment.
- [ ] Preserve all required LICENSE, NOTICE and copyright files.
- [ ] Record hashes and source URLs for every model weight and dataset snapshot.
- [ ] Confirm model licenses separately from framework licenses.
- [ ] Confirm all 3D assets and textures have documented commercial redistribution rights.
- [ ] Review PySide6/Qt and native platform libraries for the chosen distribution method.
- [ ] Review the final dependency graph for transitive licenses.
- [ ] Obtain legal review before shipping a proprietary commercial build.

## Scope

This register records the direct dependencies declared in `rox/pyproject.toml` and major runtime/model components identified in the current code. It is not a complete transitive SBOM and does not certify the current repository or any trained model as commercially cleared.
