# ADR 004: Persistence and Provider-Independent Agent Abstraction

## Context
TaskSentinel must run core QA workflows with zero external API keys or external database servers, while scaling cleanly to PostgreSQL and multiple LLM APIs.

## Decision
- Use SQLAlchemy 2.x + Alembic with SQLite as the zero-config default and PostgreSQL compatibility via `TASKSENTINEL_DATABASE_URL`, deduplicating task versions by `(task_slug, version, content_hash)`.
- Define an `AgentProvider` protocol with `MockAgentProvider` (offline deterministic testing), `OpenAICompatProvider` (OpenAI/OpenRouter/local endpoints), and `AnthropicCompatProvider`, and keep `DifficultyAnalyzer` honest by marking mock or low-sample runs as `unverified`.
