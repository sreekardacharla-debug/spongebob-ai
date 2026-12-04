import os
import shlex
import subprocess
from pathlib import Path

from app.security.capabilities import Capability
from app.security.capability_authorizer import CapabilityAuthorizer
from app.security.capability_request import CapabilityRequest
from app.security.identity import Identity
from app.security.policy_engine import PolicyEngine
from app.security.resources import Resources


class TerminalTool:
    """
    Host terminal adapter for trusted local development only.

    This is NOT an operating-system sandbox. Host command execution is
    disabled unless SPONGEBOB_ALLOW_UNSANDBOXED_TERMINAL=1 is explicitly set.
    Production deployments should inject a real isolated runner (for example,
    a disposable container or microVM) instead of enabling this adapter.
    """

    ENABLE_ENV = "SPONGEBOB_ALLOW_UNSANDBOXED_TERMINAL"
    MAX_TIMEOUT_SECONDS = 300

    def __init__(
        self,
        workspace: str,
        identity: Identity | None = None,
        project_id: str = "default",
    ):
        self.workspace = Path(workspace).expanduser().resolve()

        if identity is None:
            identity = Identity(user_id="owner", principal="owner")

        self.identity = identity
        self.project_id = project_id
        self.resource = Resources.user_project(identity.user_id, project_id)
        self.policy = PolicyEngine()
        self.authorizer = CapabilityAuthorizer(self.policy)

    def _check_capability(self, capability: Capability) -> None:
        request = CapabilityRequest(
            identity=self.identity,
            capability=capability,
            resource=self.resource,
        )
        self.authorizer.check(request)

    def run(self, command: str | list[str], timeout: int = 60) -> dict:
        """Run a simple argv command; shell interpretation is never enabled."""
        self._check_capability(Capability.TERMINAL_EXECUTE)

        if os.environ.get(self.ENABLE_ENV) != "1":
            return {
                "command": command,
                "return_code": None,
                "stdout": "",
                "stderr": (
                    "Host terminal execution is disabled. Use an isolated "
                    "runner, or explicitly opt in for trusted local development "
                    f"with {self.ENABLE_ENV}=1."
                ),
                "success": False,
            }

        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= self.MAX_TIMEOUT_SECONDS:
            raise ValueError(
                f"timeout must be an integer between 1 and {self.MAX_TIMEOUT_SECONDS} seconds."
            )

        if not self.workspace.exists() or not self.workspace.is_dir():
            raise NotADirectoryError(
                f"Terminal workspace is not an existing directory: {self.workspace}"
            )

        if isinstance(command, str):
            argv = shlex.split(command, posix=(os.name != "nt"))
        elif isinstance(command, list) and all(
            isinstance(part, str) and part for part in command
        ):
            argv = command
        else:
            raise ValueError("command must be a non-empty string or list of arguments.")

        if not argv:
            raise ValueError("command cannot be empty.")

        try:
            result = subprocess.run(
                argv,
                shell=False,
                cwd=str(self.workspace),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            return {
                "command": argv,
                "return_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "success": result.returncode == 0,
            }
        except subprocess.TimeoutExpired:
            return {
                "command": argv,
                "return_code": None,
                "stdout": "",
                "stderr": f"Command timed out after {timeout} seconds.",
                "success": False,
            }
