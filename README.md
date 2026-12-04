# SpongeBob AI

SpongeBob AI is a cloud-first autonomous software-engineering assistant focused on understanding natural-language goals, inspecting projects, planning changes, executing controlled filesystem operations, validating results, and recovering through Last-Known-Good snapshots.

## Architecture

- **Model layer:** provider abstraction with Qwen through Amazon Bedrock; routing can be extended to additional providers.
- **Security layer:** identity, policy engine, capabilities, protected resources, and a model gateway that keeps raw credentials outside the model.
- **Brain:** request understanding, progressive requirements analysis, decision history, architecture planning.
- **Project awareness:** project and environment inspection before planning.
- **Agent loop:** LangGraph orchestration for planning, implementation, validation, diagnosis, repair, restore, and snapshot promotion.
- **Workspace safety:** project-bound filesystem operations, symlink traversal checks, and isolated command execution through Vercel Sandbox Firecracker microVMs.
- **Recovery:** Last-Known-Good snapshots before implementation changes.
- **CLI:** terminal-first user interface with a local SQLite LangGraph checkpointer; the graph state survives CLI restarts.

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

The project is intentionally being built in layers. The CLI has local SQLite checkpoints and Vercel Sandbox command execution. Production multi-user authentication/authorization, tamper-resistant audit logging, managed production persistence, and additional model providers remain future work. The host terminal backend is opt-in and is not a sandbox.
