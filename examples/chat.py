"""A retrieval-only chat loop with a persistent profile."""

from cortex.engine import Memory


def main():
    memory = Memory()
    print("Use /remember followed by a fact, ask a question, or type /quit.")
    print("Saved facts also appear in the Personal notebook.")
    while True:
        try:
            line = input("You > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line == "/quit":
            break
        if not line:
            continue
        try:
            if line.startswith("/remember "):
                saved = memory.save(
                    "personal", line.removeprefix("/remember "), source="chat"
                )
                print("Cortex >", "Already saved." if saved["duplicate"] else "Saved.")
            else:
                matches = memory.search("personal", line, limit=1)
                if matches:
                    print("Closest note >", matches[0]["text"])
                else:
                    print(
                        "Cortex > No close match. Try /remember followed by a sentence."
                    )
        except ValueError as exc:
            print(exc)


if __name__ == "__main__":
    main()
