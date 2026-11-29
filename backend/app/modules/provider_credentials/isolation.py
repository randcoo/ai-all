from contextlib import contextmanager
from pathlib import Path
import shutil
import tempfile

from app.modules.provider_credentials.service import ResolvedCredential


@contextmanager
def temporary_provider_home(resolved: ResolvedCredential, task_root: Path):
    task_root.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="provider-", dir=task_root))
    home.chmod(0o700)
    try:
        if resolved.provider_code == "qoder":
            env = {
                "QODER_PERSONAL_ACCESS_TOKEN": resolved.secret,
                "QODER_CONFIG_DIR": str(home),
            }
        elif resolved.provider_code == "codex":
            env = {
                "CODEX_API_KEY": resolved.secret,
                "CODEX_HOME": str(home),
            }
        else:
            raise ValueError(f"Unsupported Provider: {resolved.provider_code}")
        yield home, env
    finally:
        shutil.rmtree(home, ignore_errors=True)
