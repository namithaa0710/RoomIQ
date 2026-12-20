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

## Demo Video

▶️ [Watch the RoomIQ demo](Video_Project_1__1_.mp4)

## Screenshots

<table>
  <tr>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/1_INTRO.png" alt="Intro screen introducing RoomIQ." width="100%" /><br/>
      <sub><b>1.</b> Intro screen introducing RoomIQ.</sub>
    </td>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/2_Login.png" alt="Secure login for returning users." width="100%" /><br/>
      <sub><b>2.</b> Secure login for returning users.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/3_Create_account.png" alt="Account creation for new users." width="100%" /><br/>
      <sub><b>3.</b> Account creation for new users.</sub>
    </td>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/4_OTP.png" alt="Email OTP verification step." width="100%" /><br/>
      <sub><b>4.</b> Email OTP verification step.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/5_Home_page.png" alt="Home page where users start a new design." width="100%" /><br/>
      <sub><b>5.</b> Home page where users start a new design.</sub>
    </td>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/6_after_uploading_image.png" alt="Room photo uploaded and ready for analysis." width="100%" /><br/>
      <sub><b>6.</b> Room photo uploaded and ready for analysis.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/7_Design_preff.png" alt="Collecting style, colour and budget preferences." width="100%" /><br/>
      <sub><b>7.</b> Collecting style, colour and budget preferences.</sub>
    </td>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/8_AI_response.png" alt="AI design suggestions based on the room and preferences." width="100%" /><br/>
      <sub><b>8.</b> AI design suggestions based on the room and preferences.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/9_Multilingual_responsse.png" alt="Multilingual chat responding in the user's language." width="100%" /><br/>
      <sub><b>9.</b> Multilingual chat responding in the user's language.</sub>
    </td>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/10_automatic_object_selection.png" alt="Automatic detection and selection of the object to replace." width="100%" /><br/>
      <sub><b>10.</b> Automatic detection and selection of the object to replace.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/11_amazon_findings.png" alt="Matching Amazon India products found for the selection." width="100%" /><br/>
      <sub><b>11.</b> Matching Amazon India products found for the selection.</sub>
    </td>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/12_replaced_object.png" alt="Selected product placed into the room by AI editing." width="100%" /><br/>
      <sub><b>12.</b> Selected product placed into the room by AI editing.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="ROOM_IQ_Images/13_final_view.png" alt="Final before/after view of the redesigned room." width="100%" /><br/>
      <sub><b>13.</b> Final before/after view of the redesigned room.</sub>
    </td>
    <td width="50%"></td>
  </tr>
</table>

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



---

<div align="center">
  <strong>RoomIQ — See it. Style it. Make it yours.</strong>
</div>
