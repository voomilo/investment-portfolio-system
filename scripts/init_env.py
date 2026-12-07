"""Create .env from the template and generate a JWT signing secret, preserving existing values."""

from pathlib import Path
from secrets import token_urlsafe


def main():
    path = Path(".env")
    text = (
        path.read_text(encoding="utf-8")
        if path.exists()
        else Path(".env.example").read_text(encoding="utf-8")
    )
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("JWT_SECRET="):
            if not line.partition("=")[2].strip():
                lines[index] = "JWT_SECRET=" + token_urlsafe(48)
            break
    else:
        lines.append("JWT_SECRET=" + token_urlsafe(48))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(".env prepared; existing settings preserved; JWT secret is not displayed")


if __name__ == "__main__":
    main()
