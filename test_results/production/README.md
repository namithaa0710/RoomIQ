# RoomIQ production verification

The audited website source and built assets are in the project. The release
archive excludes the private environment file, provider credentials, private
cache, local account database, virtual environments and node_modules.

## Verification summary

- 224 baseline backend tests passed before the audit.
- The updated broad suite passed 229 of 230 cases. The remaining isolated
  editor-app compatibility failure was fixed and passed on retest. The additional
  concurrent OTP challenge case also passed; the final account and production
  focused regression run passed 14/14.
- The focused rendering, perception, dialogue and cache checks passed 28/28;
  the updated Gemini audio/discovery and production checks passed 33/33.
- Final Vite production build succeeded; all eight frontend tests passed.
- The actual built website, backed by the local FastAPI API and an isolated
  test account, passed 13 browser flows at 390px and 1440px. The test used
  mocked email delivery and deterministic AI boundaries, the bundled bedroom
  photograph, historical public catalog listings and cached native model images.
  See browser_results.json and the screenshots.
- The actual configured live AI and catalog services were verified using the
  user-approved bundled bedroom sample. See reference_live_results.json.
  Gemini discovery and Roboflow found 37 objects and 8 surfaces after fixing
  model identifier validation. Groq replied successfully in English, Tamil
  and Hindi. Amazon search returned 8 eligible listings. Cloudflare produced
  both removal and replacement images. Gemini synthesized WAV speech and Groq
  transcribed the final synthetic phrase exactly. These are sample results,
  and generated previews still require visual review. The removal preview
  reconstructs the surrounding background; the replacement preview preserves
  pixels outside its selected mask.

## Deployment prerequisites

Set production environment variables and configure Cognito password authentication, SES, private S3, DynamoDB and the AWS execution role as described in
docs/AWS_STUDIO_SETUP.txt. The application has no public unauthenticated
design route. Local Gmail SMTP has since been tested as described below. AWS infrastructure requires verification in the target AWS environment. Use HTTPS, a single backend worker/instance for active
room sessions and the readiness endpoint. The Dockerfile is included, but the
local Docker engine was stopped, so the image could not be built on this PC.
The current application tests and frontend build were run directly on Windows.

No successful billable AWS operation or deployment was performed.

## Email authentication follow-up

Existing accounts use email and password. New accounts and password recovery
require a six-digit email OTP. The developer inbox fallback has been removed.
The live isolated authentication test received SMTP acceptance for three Gmail
messages (registration, resend and recovery), sent as RoomIQ
<verify.roomiq@gmail.com>. Account activation, resend cooldown, incorrect and
superseded codes, single-use verification, password login, password reset and
session revocation passed. Expired OTP rejection passed targeted regression
testing. Mailbox receipt awaits user confirmation. An isolated test directory
cleanup issue after the final successful check was resolved. The two existing
accounts and 11 saved designs were preserved. Twenty targeted backend cases,
two sender/Cognito reruns, eight frontend tests and the production build passed.
AWS Cognito and SES were exercised with controlled test responses only.
