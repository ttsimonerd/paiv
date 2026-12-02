"""``python -m paiv`` behaves exactly like the ``paiv`` command."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
