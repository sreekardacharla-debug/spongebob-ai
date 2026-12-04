"""Live smoke test for the configured Vercel Sandbox connection.

Run after linking a Vercel project and pulling VERCEL_OIDC_TOKEN into .env.local:
    python scripts/smoke_test_sandbox.py
"""

from dotenv import load_dotenv

from app.tools.terminal import TerminalTool
from app.project.workspace import ProjectWorkspace


def main() -> int:
    load_dotenv(".env", override=False)
    load_dotenv(".env.local", override=False)

    project_workspace = ProjectWorkspace()
    project_workspace.create()
    workspace = project_workspace.get_path()
    result = TerminalTool(workspace).run(
        ["python3", "-c", "print('spongebob-vercel-sandbox-ok')"],
        timeout=60,
    )

    if not result.get("success"):
        print("Vercel Sandbox smoke test failed:")
        print(result.get("stderr", "Unknown error"))
        return 1

    print(result.get("stdout", "").strip())
    print(f"Backend: {result.get('backend')}")
    print(f"Network policy: {result.get('network')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
