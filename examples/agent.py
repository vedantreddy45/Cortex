"""A simple agent loop. Run with python -m examples.agent after starting Cortex."""

from uuid import uuid4

from cortex_sdk import CortexError, MemoryClient


def handle_turn(client, text, event_id):
    # Submit ONLY the new user turn. Never feed the assistant's guesses back
    # as user claims. Automatic writes happen before we retrieve the answer.
    result = client.observe(text, event_id=event_id)
    for decision in result["decisions"]:
        print(f"  [{decision['action']}] {decision['text']}")
        if decision["action"] == "review":
            print(
                "  No change made for this fact. Review your notebook before editing."
            )
    if "?" in text:
        reply = client.ask(text)
        if reply["answer"]:
            note = reply["evidence"][0]
            print(f"  Closest note (v{note['version']}): {reply['answer']}")
        else:
            print("  No close match.")
    elif not result["decisions"]:
        print("  No automatic changes.")


def main():
    print("Statements can change this notebook. Enter /quit to leave.")
    try:
        with MemoryClient.from_env() as client:
            while True:
                text = input("You > ").strip()
                if text == "/quit":
                    break
                if text:
                    # A real chat integration should supply the message ID from
                    # its queue and reuse it across retries of that message.
                    handle_turn(client, text, uuid4().hex)
    except (KeyboardInterrupt, EOFError):
        print()
    except CortexError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
