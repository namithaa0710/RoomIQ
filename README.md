<div align="center">
  <img src="LOGO.jpeg" alt="RoomIQ logo" width="180" />

  # RoomIQ

  **Reimagine your room, one conversation at a time.**

  AI-powered interior design · Visual room editing · Multilingual voice · Amazon product discovery

  ![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
  ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
  ![AWS](https://img.shields.io/badge/AWS-Cloud-FF9900)
  ![AI](https://img.shields.io/badge/AI-Multimodal-7357B8)
</div>

## About RoomIQ

RoomIQ is an AI-powered interior design and shopping assistant that turns a room photograph into an interactive design experience. Users can redesign their space through natural conversations, discover relevant products from Amazon India, and visualize changes in their own room before making a purchase.

Instead of switching between design tools and shopping websites, users can explore styles, budgets and products within one guided experience.

## Key Features

| Feature | What it does |
| --- | --- |
| Room understanding | Detects furniture and room elements from an uploaded photo. |
| Conversational design | Collects style, colour, size and budget preferences through natural language. |
| Multilingual voice | Supports text and voice interactions, including English, Tamil and mixed-language requests. |
| Amazon product discovery | Finds relevant Amazon India listings and filters them against the user's requirements. |
| AI room editing | Removes or replaces selected objects using image masks and product references. |
| Before/after preview | Visualizes design changes and supports iterative editing. |
| Personal design history | Provides account access and saved design sessions. |
| Seasonal styling | Lets users request cozy, winter-inspired makeovers tailored to their room and budget. |

## System Architecture

![RoomIQ system architecture](RoomIQ%20architecture%20diagram%20with%20AWS%20updates.png)

The React web client communicates with a FastAPI orchestration layer that coordinates room perception, design reasoning, product discovery, image editing, multilingual voice and account services.

## How It Works

1. **Sign in** — Access your account or verify your email.
2. **Upload** — Add a photograph of your room.
3. **Discuss** — Describe your preferred design through text or voice.
4. **Approve** — Confirm the proposed design or product search.
5. **Select** — Choose a relevant Amazon product for the replacement, when applicable.
6. **Generate** — Preview the room with the selected item or object removed.
7. **Save** — Download your design or continue customizing it.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 19, Vite, i18next |
| Backend | Python, FastAPI, Uvicorn, Pydantic, HTTPX |
| Room perception | Google Gemini, Roboflow SAM 3, Pillow, NumPy |
| Design reasoning | Groq, Qwen, Gemini, Cloudflare fallback |
| Product discovery | SerpApi, Amazon India |
| Image editing | Cloudflare FLUX.2 Klein 4B |
| Voice | Groq Whisper Large V3, Web Speech API, Gemini TTS |
| Local accounts & storage | SQLite, Gmail SMTP |
| AWS architecture | Amazon Cognito, Amazon SES, Amazon DynamoDB, Amazon S3, optional Amazon Polly |
| Deployment | Docker-ready architecture |

## AWS Integration

RoomIQ's cloud architecture includes:

- **Amazon Cognito** — User identity and authentication.
- **Amazon SES** — Email verification and notifications.
- **Amazon DynamoDB** — Session and design metadata.
- **Amazon S3** — Private design snapshots and image storage.
- **Amazon Polly** — Optional text-to-speech fallback.

The application also includes a local development path using SQLite and Gmail SMTP. The architecture diagram describes the AWS integration; consult the deployment configuration for the status of the live AWS environment.

## Getting Started

### Prerequisites

- Python 3.11+ and Node.js
- npm
- API credentials for the providers configured in your environment

### Local setup

1. Clone the repository and open the project root.
2. Install the backend dependencies from the project's Python requirements file.
3. Configure the server-side environment variables using the supplied example configuration; never commit real credentials.
4. Start the FastAPI backend on port `8000` using the project's backend entry point.
5. Start the web client:

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

6. Open the Vite URL shown in the terminal (normally `http://localhost:5173`).

## Privacy & Responsible Design

RoomIQ uses server-side provider credentials, authenticated access, user approval before design actions, and private storage for the cloud architecture. External AI inference may process uploaded images or audio when enabled; users should avoid uploading sensitive content.

> AI-generated previews are design visualizations, not guaranteed physical measurements or installation results.

---

<div align="center">
  <strong>RoomIQ — See it. Style it. Make it yours.</strong>
</div>
