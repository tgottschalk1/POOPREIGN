"""Keep Soulstruct's import-time diagnostic log in ER extraction storage."""
from pathlib import Path
import os


def configure():
    import soulstruct.logging_utils as logging_utils
    original = logging_utils.setup

    def workspace_log(**kwargs):
        directory = Path(__file__).resolve().parents[2] / 'extracted/eldenring/audio'
        directory.mkdir(parents=True, exist_ok=True)
        kwargs['log_path'] = directory / f'soulstruct-{os.getpid()}.log'
        return original(**kwargs)

    logging_utils.setup = workspace_log
    try:
        import soulstruct.config  # noqa: F401
    finally:
        logging_utils.setup = original
