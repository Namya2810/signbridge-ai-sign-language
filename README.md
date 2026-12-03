# SignBridge

SignBridge is a local Indian Sign Language assistant. A React camera interface sends frames to a FastAPI backend, which recognizes letters, forms words, converts signed text to speech, and can transcribe spoken audio for sign-reference playback.

## Current status versus the final plan

The app recognizes the 36 static ISL alphabet/number signs. It is **Phase 1**, not the final dynamic-word model described in the project write-up. The interface labels this honestly as **Alphabet prototype**.

### Landmark model (default)

`landmark_model.npz` classifies MediaPipe hand landmarks (up to two hands, 21 points each) instead of camera pixels, so lighting and background matter far less. It is a small neural network that runs in plain NumPy: about 0.2 ms per prediction, 406 KB, and TensorFlow is not loaded at all.

| | Landmark model | Image CNN (`sign_model_grey.keras`) |
|---|---|---|
| Held-out webcam images (last 20% of each letter, never trained on) | 96.5% | — |
| Held-out public dataset images | 85.8% | — |
| 24 held-out mirrored webcam frames through the backend | 22 / 24 | 10 / 24 |
| Time per camera frame (hand tracking + model) | ~21 ms | ~80 ms |

Known weak spots: `O`/`0` are the same hand shape in ISL, and `H`/`N`/`M`/`R` are close. The backend uses the landmark model whenever `landmark_model.npz` exists. Set `SIGNBRIDGE_RECOGNIZER=cnn` to use the old image CNN.

Retrain it from the local dataset:

```powershell
.\.venv\Scripts\python tools\extract_landmarks.py      # ~9 min, resumable; writes landmark_data/
.\.venv\Scripts\python tools\train_landmark_model.py   # ~2 min; writes landmark_model.npz
```

The final documented target is a privacy-first, bi-directional conversation system using MediaPipe Holistic landmarks and a 30-frame LSTM sequence model for full-word gestures. Completing that phase requires collecting labelled landmark sequences and training/exporting a new sequence model; those sequence datasets and models are not part of this repository yet.

## What was improved

- MediaPipe hand-landmark gating and cropping; prediction is paused when no real hand is detected
- Seven-frame probability smoothing and top-class confidence-margin filtering
- Stable-letter acceptance that prevents accidental repeated characters
- Per-pause spacing, clear, and backspace controls
- Model paths resolved from the project folder with shape/class validation
- Lazy loading for speech recognition and text-to-speech
- Graceful degraded backend status instead of startup crashes
- Responsive camera, dashboard, status, and touch-friendly controls

## Requirements

- Windows 10 or 11
- Python 3.12 (64-bit)
- Node.js 20 or newer
- Webcam and microphone permissions

The included model expects `64 × 64 × 3` images and produces 36 classes (A–Z and 0–9).

## First-time setup

Open PowerShell in this folder and run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
```

The setup creates `.venv`, installs Python packages, and installs the frontend packages.

## Start the application

```powershell
.\scripts\start.ps1
```

Then open `http://127.0.0.1:5173`. Keep the backend window open while using the app.

You can also launch the two services separately:

```powershell
.\scripts\start-backend.ps1
.\scripts\start-frontend.ps1
```

## Recognition tips

1. Use an evenly lit background with your hand clearly separated from it.
2. Keep one hand inside the on-screen guide.
3. Hold a sign steadily until the progress indicator completes.
4. Change or briefly lower your hand before signing the same letter twice.
5. Lower your hand briefly to insert a space.
6. Lower your hand for five seconds to complete the draft automatically, or use **Complete & Speak** immediately.

## Conversation flow

The screen has three parts: the camera on the left, the chat on the right, and the **Speech → Sign** panel under the chat. A badge in the top bar shows whose turn it is (signing, speaking, or waiting).

- Camera gestures build a live draft on the video.
- **Complete & Speak** adds the draft as a signed-message chat bubble and reads it aloud.
- A five-second no-hand pause completes the same action automatically.
- **Turn mic on** keeps the microphone open. Each sentence is transcribed when the speaker pauses (about 0.8 s of quiet), added to the chat, and shown in the Speech → Sign panel. A level bar shows that the microphone hears sound. Listening pauses while SignBridge reads a signed message aloud, so it never transcribes its own voice. Background noise such as a fan is learned automatically.
- New spoken sentences glow in the chat and in the sign panel, because the person reading them cannot hear them arrive.
- The sign panel spells the sentence letter by letter at one-second intervals and loops until the next sentence arrives.

The microphone is opened by the backend on the computer running it. Turn the mic off when it is not needed: it hears everything in the room.

## Configuration

Copy `.env.example` values into your shell environment when custom paths or settings are needed. Copy `ui/.env.example` to `ui/.env` to point the interface at a backend on another host.

The backend health endpoint is `http://127.0.0.1:8000/status`. A `degraded` response includes the model-loading error so setup problems are visible without crashing the server.

## Project layout

- `backend.py` — API, WebSocket, model lifecycle, speech features
- `recognition.py` — image preprocessing, temporal smoothing, word formation
- `ui/` — React and Vite interface
- `tools/` — optional landmark data collection and classifier training
- `notebooks/train_cnn_kaggle.ipynb` — the Kaggle notebook that trained the shipped CNN: public images only scored 27% on our own webcam images (domain shift), mixed training reached 99.8% on held-out custom images, and the greyscale model shipped here scored 98.5% on its test split
- `docs/` — project plan and original write-up
- `tests/` — recognition state-machine tests
- `scripts/` — setup and launch scripts
- `landmarks.py` — landmark features and the NumPy classifier, shared by training and the backend
- `landmark_model.npz` — active landmark recognition model
- `sign_model_grey.keras` / `label_encoder_grey.pkl` — older image CNN (fallback)
- `isl_dataset/` — local-only training images (about 2.4 GB, 90,000 files; not committed, see `.gitignore`). It is not needed to run the app. `tools/collect_data.py` and `tools/train_classifier.py` use `landmark_data/landmarks.csv` (also not committed) instead.
