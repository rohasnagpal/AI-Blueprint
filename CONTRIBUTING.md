# Contributing to AI Blueprint

Thanks for your interest in contributing. AI Blueprint is intentionally a single-file educational product. Keep contributions focused, understandable, and portable.

## Getting Started

1. Fork and clone the repository.
2. Create a focused branch.
3. Serve the repository:

```bash
python3 -m http.server 8080
```

4. Open `http://127.0.0.1:8080/` and test the affected workflow in a modern browser.

## Development Guidelines

- Keep the product in one `index.html` file unless the maintainers explicitly approve an architectural change.
- Preserve the warm cream, amber, and neutral visual system.
- Keep interactions keyboard-accessible and responsive.
- Do not commit API keys, databases, uploaded documents, logs, or other private runtime data.
- Never include real client or privileged material in examples or tests.
- Document changes to provider access, browser storage, privacy, or data transmission.
- Prefer synthetic legal examples.

## Pull Requests

Before opening a pull request, test direct file opening and local HTTP serving. Exercise agent creation, editing, approval, blueprint import/export, document extraction when relevant, responsive layout, and error handling. Never include a real API key in screenshots, recordings, commits, or issue reports.

## Issues

Use the issue templates for reproducible bugs and focused feature proposals. Open-ended teaching ideas are welcome in GitHub Discussions.
