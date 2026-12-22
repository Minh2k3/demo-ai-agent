"""Thin CLI entrypoint preserving `python -m agent_demo.main`."""
from .cli.main import main

if __name__ == "__main__":
    main()
