
import re
import sys
from pathlib import Path


def main():
    message = Path(sys.argv[1]).read_text(encoding="utf-8-sig")
    subject = message.splitlines()[0] if message.splitlines() else ""

    pattern = r"^[a-z]+(\([^()\r\n]+\))?!?: \S.*$"

    if not re.fullmatch(pattern, subject):
        print("Invalid commit message.")
        print("Expected: type(scope): description")
        print("Example: feat(dataset): add metadata editing")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
