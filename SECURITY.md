# Security Policy

## Supported Versions

The `main` branch is the supported development line.

## Reporting a Vulnerability

Please do not open a public issue for suspected security vulnerabilities.

Use GitHub's private vulnerability reporting feature if it is enabled for this repository. If it is not enabled, contact the repository owner directly and include:

- A clear description of the issue
- Steps to reproduce
- Impact assessment
- Any relevant logs, screenshots, or proof of concept

## Security Expectations

AI Blueprint is a browser-based educational application. It stores the OpenRouter API key and saved blueprint in the browser's local storage. The key is not encrypted by AI Blueprint. Do not use the product in a shared browser profile.

Uploaded documents are extracted in the browser. Their text is sent to OpenRouter and the selected model provider only when an agent is run. PDF and DOCX extraction libraries are loaded from a public CDN.

Contributions must not commit API keys, databases, uploaded documents, client material, local browser exports, logs, or other private data. Changes affecting external scripts, model-provider requests, local storage, document parsing, HTML rendering, or exported files require particular security review.

AI Blueprint is not designed to be a secure client-document repository. Use synthetic or non-confidential material for teaching unless you have independently reviewed and accepted every provider's security, retention, and data-use terms.
