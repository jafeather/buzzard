import os

import uvicorn


def main() -> None:
    uvicorn.run("buzzard.server:app",
                host=os.environ.get("BUZZARD_HOST", "0.0.0.0"),
                port=int(os.environ.get("BUZZARD_PORT", "8000")))


if __name__ == "__main__":
    main()
