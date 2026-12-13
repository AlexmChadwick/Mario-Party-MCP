"""Local prompt for API seats. Secrets do not enter chat, command arguments, or git."""

import getpass
import json
import os
import tempfile

from party.players import CONFIG, NAMES, Profile


def main():
    if not os.isatty(0):
        raise SystemExit("Run this setup in a private interactive terminal.")
    CONFIG.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    data = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    print("Configure OpenAI API seats. Any seat can still join through Codex or MCP.")
    print(
        "Select a model with image input and Structured Outputs. Setup makes no API calls."
    )
    print(f"Profiles are saved in plaintext for this Mac user at {CONFIG}.")
    for name in NAMES:
        if name in data:
            print(f"{name} already has a saved profile.")
        model = input(
            f"{name} model ID (Enter keeps current settings, - removes profile) "
        ).strip()
        if not model:
            continue
        if model == "-":
            data.pop(name, None)
            continue
        key = getpass.getpass(f"{name} API key (hidden) ").strip()
        try:
            data[name] = Profile(model=model, key=key).model_dump()
        except ValueError:
            raise SystemExit("Invalid profile. No settings changed.") from None
    with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG.parent, delete=False) as f:
        json.dump(data, f)
    os.replace(f.name, CONFIG)
    print(f"Saved {len(data)} local profiles in {CONFIG} (owner only).")


if __name__ == "__main__":
    main()
