# AI Blueprint

AI Blueprint is an interactive legal-AI laboratory. Describe a legal objective, generate a team of specialised AI agents, inspect and edit how each agent is configured, approve the workflow, and watch the agents hand work to one another.

The project is intentionally a single browser file: [`index.html`](index.html).

## What it teaches

- What an AI agent actually is: a model call with a role, instructions, context, settings, and an expected output.
- How agent teams are designed from a plain-language legal objective.
- How model choice, temperature, output limits, prompts, and dependencies affect results.
- Why focused context and deliberate handoffs matter.
- How errors can enter a multi-agent workflow and why human review remains essential.

AI Blueprint includes examples for litigation preparation, contract review, legal due diligence, and legal research. Users can also start from a blank agent and build a workflow manually.

## Run it

Download `index.html` and open it directly in a modern browser. It is the complete application: no installation, build step, application server, local server, or database is required.

On Android, open the downloaded file in Chrome, Firefox, or another browser that supports interactive local HTML. On iPhone and iPad, the Files app may show HTML in a restricted preview instead of running it as an interactive page; in that case, open the hosted AI Blueprint page in Safari and optionally add it to the Home Screen.

An internet connection is needed for live model calls and for PDF or DOCX extraction. The blueprint designer, local teaching examples, configuration controls, and JSON import/export remain available without a model call.

## Model access

AI Blueprint uses [OpenRouter](https://openrouter.ai/) for live model calls. Add an OpenRouter API key under **Provider & defaults**. When the browser permits persistent storage, the key is stored on that device; otherwise it lasts only for the current session. It is sent only to OpenRouter when making API requests.

Without an API key, users can still generate representative teaching blueprints locally, edit agent teams, explore their settings, and export the workflow. Running the agents requires a valid key.

## Documents

The browser can extract text from TXT, Markdown, HTML, PDF, and DOCX files. PDF and DOCX extraction use browser libraries loaded from a public CDN.

Uploaded document text is processed in the browser and sent to the selected model provider only when an agent is run. Document contents are not saved as part of a blueprint.

Avoid uploading confidential or privileged material when using AI Blueprint for teaching. Review OpenRouter's and the selected provider's retention and data-use terms before sending sensitive information.

## Local data

The browser may store the OpenRouter API key, selected default model, and a saved agent blueprint. Some mobile and local-file modes do not preserve browser storage; export the blueprint if it must be retained. Use the browser's site-data controls to remove stored information, and do not use a shared browser profile for API keys or sensitive work.

## Educational scope

AI Blueprint is an educational and prototyping tool. It is not a law firm, matter-management system, secure client repository, or substitute for professional legal judgment. AI outputs may be incomplete, incorrect, or fabricated. Verify every factual statement, quotation, citation, legal proposition, and recommendation before relying on it.

## Legacy Max and Mini editions

The previous multi-file Max application and standalone Mini edition remain permanently available in the [AI Blueprint Legacy — Max + Mini release](https://github.com/rohasnagpal/AI-Blueprint/releases/tag/legacy-max-mini-2026-08). They are preserved for historical reference and are no longer the actively developed product.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) for the lightweight contribution workflow and [SECURITY.md](SECURITY.md) for private vulnerability reporting.

## Licence

AI Blueprint is released under the [MIT License](LICENSE).

Built in 🇮🇳 India for the world by Rohas Nagpal.
