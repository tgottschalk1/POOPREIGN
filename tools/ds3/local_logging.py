"""Keep Soulstruct's automatic diagnostic log inside the build workspace.

The library otherwise opens AppData/soulstruct.log during import. This only
redirects that log; it does not change the user's persistent library settings.
"""
from pathlib import Path
import os


def configure():
    import soulstruct.logging_utils as logging_utils

    original = logging_utils.setup

    def workspace_log(**kwargs):
        kwargs["log_path"] = Path(__file__).resolve().parents[2] / f"extracted/ds3/soulstruct-{os.getpid()}.log"
        return original(**kwargs)

    logging_utils.setup = workspace_log
    try:
        import soulstruct.config  # noqa: F401
    finally:
        logging_utils.setup = original


if __name__ == "__main__":
    import runpy
    import sys

    configure()
    sys.argv = sys.argv[1:]
    sys.path.insert(0, str(Path(sys.argv[0]).resolve().parent))
    runpy.run_path(sys.argv[0], run_name="__main__")
