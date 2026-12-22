# Gate 10: sign-in, plans and cost

Read on 22 December 2026, from search summaries of the providers' own pages. **Not a passed gate:** nothing was tried with a real account, and the pages themselves were not read in full.

| Provider | What Freefall says | What the provider's pages say | Result |
|---|---|---|---|
| ChatGPT plan (Codex CLI) | Uses your plan, no API key | Codex is included in ChatGPT plans, and sign-in needs no API key. Usage comes out of a shared allowance. Plus has a 5-hour and a weekly limit; Pro has a weekly one | Matches. Freefall should also say that the allowance is shared with ChatGPT |
| Claude plan (Claude Code) | Uses your plan; Freefall removes API keys first | `claude -p` signed in with a plan uses the plan's limits. If `ANTHROPIC_API_KEY` is set it is always used in `-p`, and is billed | Matches. Removing the key matters |
| Claude plan, for other people | Nothing | Third-party developers may not offer Claude.ai login, or send their users' requests through Free, Pro, Max or Ultra plan logins. They should use API keys | **Open risk.** Check with Anthropic before giving Freefall to others with this option on |
| Ollama (local) | Runs on this Mac | Not checked | Untested |
| API keys (OpenAI, Anthropic, Gemini, OpenRouter and others) | You pay for what you use | Not checked. The user does not use these | Untested |

Anthropic also says that a planned change to how plans cover the Agent SDK is paused, so this can change.

Sources: [Codex with a ChatGPT plan](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan), [shared limits](https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-shared-usage-limits), [Agent SDK with a Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan), [API key variables](https://support.claude.com/en/articles/12304248-manage-api-key-environment-variables-in-claude-code), [Claude Code legal page](https://code.claude.com/docs/en/legal-and-compliance).
