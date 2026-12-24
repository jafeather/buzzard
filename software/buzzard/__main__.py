import os

import uvicorn


def main() -> None:
    uvicorn.run("buzzard.server:app",
                host=os.environ.get("BUZZARD_HOST", "0.0.0.0"),
                port=int(os.environ.get("BUZZARD_PORT", "8000")),
                # uvicorn hangs up after 5 idle seconds. A phone that taps a button at that very moment
                # loses the tap ("the network connection was lost"), and in a game that's a common pause.
                timeout_keep_alive=75)


if __name__ == "__main__":
    main()
