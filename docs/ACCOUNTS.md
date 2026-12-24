# Personal workspaces

## Account setup

Choose **Create account** and pick a unique username and a passphrase of at least 15 characters. Save your username and the one-time recovery code separately. Sign in using your username and password. Choose the initials in the header to change your password, sign out or end all sessions. **Forgot password?** accepts your username and recovery code and replaces the password, code and sessions. Recovery requires the saved code. There is no email reset, external identity provider or MFA.

Account credentials use Argon2id password hashes. Only digests of high-entropy recovery codes and session cookies are stored. HTTP-only cookies expire after 12 hours and use Secure in production. Creating a second account never grants access to an earlier account's projects. Shared review links retain their existing guest permissions until revoked or expired.

## Bringing forward older projects

Back up the project database and uploaded files. Run `uv run alembic upgrade head` for managed deployments. The Vercel entry point also creates missing tables at startup. Earlier sessions and the previous shared password cannot sign in. Existing ownerless projects stay unassigned, with their records intact. Only a trusted database operator may link a specific legacy project after verifying the intended account.

```sh
uv run python -m backend.assign_project
uv run python -m backend.assign_project --project PROJECT_ID --username VERIFIED_USERNAME
```

The first command lists only unassigned projects. The second accepts only an existing username and an unassigned project. Run these on the machine configured for the relevant database. Protect direct database credentials and local MCP process access accordingly. Use FIXTURE_ACCESS only in disposable automated tests. The setting is ignored outside development.

## Assistant

Open **Assistant** or press Alt+J. Speak with the microphone button when available or type a request. Preview it and select the proposed destination. A search opens a draft query for you to review. Try “Check citations”, “Open library”, “Upload PDF” or “Find papers on coastal erosion”. The assistant cannot approve experiments, invite guests, run shell commands or submit a form. Highlight text in the workspace before opening the assistant to translate up to 2,000 characters. Review the original text for numbers, citations and technical terms. A translation is never written into the source.

Microphone recognition depends on browser support and permissions. The browser may send audio to its recognition service. The application receives a transcript. Explicit translations and unmatched commands send the submitted text to NVIDIA. The assistant returns text. No audio or transcript is kept in the account tables. Consider your institution's rules before submitting unpublished material.

The citation check flags missing links, outdated findings and verdicts other than supported. It reads the current project records and does not perform a fresh audit or establish correctness.

## Hosted pilot limits

The application limits sign-in traffic per client and username. Assistant interpretation has an hourly allowance of 30 requests per account and 300 overall. The hosted pilot also limits model requests from research runs to 500 per hour across accounts, project creation to 20 per account per UTC day and upload attempts to 12 per account per UTC day with a 4 MB file limit. These safeguards are independent of provider billing. Set infrastructure budgets and abuse controls, and arrange database backups before broad distribution.
