# SpongeBob AI

SpongeBob AI is a cloud-first autonomous software-engineering assistant focused on understanding natural-language goals, inspecting projects, planning changes, executing controlled filesystem operations, validating results, and recovering through Last-Known-Good snapshots.

## Architecture

- **Model layer:** configurable Qwen and Claude providers through Amazon Bedrock Converse, with explicit routing and no silent provider fallback.
- **Security layer:** identity, policy engine, capabilities, protected resources, and a model gateway that keeps raw credentials outside the model.
- **Brain:** request understanding, progressive requirements analysis, decision history, architecture planning.
- **Project awareness:** secret-aware project inspection plus a bounded repository map of source files, symbols, imports, and SHA-256 hashes.
- **Agent loop:** LangGraph orchestration for planning, precise implementation edits, independent peer review, validation, diagnosis, repair, restore, and snapshot promotion.
- **Workspace safety:** project-bound filesystem operations, symlink traversal checks, and isolated command execution through Vercel Sandbox Firecracker microVMs.
- **Recovery:** Last-Known-Good snapshots before implementation changes.
- **CLI:** streamed node-by-node progress, independent checkpoint threads, and local SQLite LangGraph persistence.

## Run

After authenticating AWS in the environment:

```bash
python -m app.main
```

Or:

```bash
python main.py
```

## Verify

Run the complete verification suite (it includes a live AWS Bedrock request):

```bash
python scripts/verify_all.py
```

The verifier checks the Python test suite, imports, security policy, filesystem isolation, snapshot recovery, decision history, LangGraph structure, CLI wiring, AWS authentication, and a live Qwen → Bedrock request. The full verifier requires AWS credentials and a live Bedrock request; run the unit tests separately with `python -m pytest` when you do not want to make a live model call.

## Model selection and independent review

The default coding model is Qwen3 Coder Next through Amazon Bedrock. Claude is available as an explicit alternative or as a separate reviewer model.

Set these in `.env.local` (or your process environment):

```dotenv
SPONGEBOB_BEDROCK_REGION=us-east-1
SPONGEBOB_MODEL_PROVIDER=qwen
SPONGEBOB_QWEN_MODEL_ID=qwen.qwen3-coder-next
SPONGEBOB_CLAUDE_MODEL_ID=anthropic.claude-opus-5

# Optional independent peer reviewer
SPONGEBOB_ENABLE_CODE_REVIEW=1
SPONGEBOB_REVIEW_MODEL_PROVIDER=claude
SPONGEBOB_REQUIRE_CODE_REVIEW=0
```

The independent reviewer receives only bounded diffs for files changed by the current implementation. It has no tools and cannot modify the workspace. High-severity review findings fail validation and enter the existing diagnosis/repair loop. Review-service errors are non-blocking by default; set `SPONGEBOB_REQUIRE_CODE_REVIEW=1` to make review availability mandatory. Set `SPONGEBOB_ENABLE_CODE_REVIEW=0` to disable peer review.

The implementation agent receives exact source context and hashes only for files approved for modification in the architecture plan. It prefers unique exact-text patches for small edits and refuses paths outside the plan, secret-like paths, stale file hashes, or ambiguous patch matches. Local syntax checks cover Python, JSON, TOML and XML; configured project tests run in Vercel Sandbox.

The repository map is a bounded static index: it does not import or execute inspected source. It omits common secrets, dependency folders, build caches, binary assets and symlinks.

## Isolated command execution

SpongeBob uses the official Vercel Sandbox Python SDK for terminal commands. The default backend is `vercel`; it does not silently fall back to running model-generated commands on the host.

1. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. Link this local project to a Vercel project and pull the local OIDC token:

   ```bash
   vercel link
   vercel env pull .env.local
   python scripts/smoke_test_sandbox.py
   ```

   The smoke test creates an ephemeral VM, runs a harmless Python command, and stops the VM. It requires valid Vercel credentials and uses billable Sandbox resources. The CLI loads `.env` and `.env.local`. Keep these files private; they are excluded from Git and are never uploaded to the sandbox.

3. Optional: configure a project check command. For example:

   ```powershell
   $env:SPONGEBOB_SANDBOX_CHECK_COMMAND = "python -m pytest -q"
   ```

4. If dependencies must be installed in the sandbox, set a setup command and a narrow egress allow-list:

   ```powershell
   $env:SPONGEBOB_SANDBOX_SETUP_COMMAND = "python -m pip install -r requirements.txt"
   $env:SPONGEBOB_SANDBOX_ALLOWED_DOMAINS = "pypi.org,files.pythonhosted.org"
   ```

The default network policy is `deny-all`. An allow-list is optional and only permits the domains explicitly named. The runner excludes Git metadata, dotenv files, virtual environments, dependency folders, common credential files/directories, private keys, and symlinks from uploads. It enforces transfer limits and execution time, uses an ephemeral sandbox, and only copies changed regular files back. If a local file changes while a sandbox command is running, it reports a sync conflict rather than overwriting that concurrent edit. Sandbox deletions are not mirrored to the local project.

For trusted local development only, the old host backend remains available by explicitly setting `SPONGEBOB_EXECUTION_BACKEND=host` and `SPONGEBOB_ALLOW_UNSANDBOXED_TERMINAL=1`. This bypasses microVM isolation and must never be enabled for untrusted or model-generated commands.

The LangGraph workflow runs a sandbox check only when `SPONGEBOB_SANDBOX_CHECK_COMMAND` is configured. The optional `SPONGEBOB_SANDBOX_SETUP_COMMAND` runs first in the same ephemeral VM. Both commands are parsed as argv; shell operators are not interpreted.

## AWS

SpongeBob uses the AWS credential chain available to the runtime. Do not put access keys, session tokens, SSO tokens, or other secrets in source code or send them through the model.

For an expired AWS session, refresh the AWS login in the runtime and run the verifier again.

## Current scope

The project is intentionally being built in layers. The current branch includes Qwen/Claude provider selection, bounded repository mapping, plan-scoped edits, independent review, local syntax validation, optional sandbox test execution, SQLite checkpoints, and Vercel Sandbox command execution. Production multi-user authentication/authorization, tamper-resistant audit logging, managed production persistence, retrieval-augmented documentation search, and deployment automation remain future work. The host terminal backend is opt-in and is not a sandbox.
