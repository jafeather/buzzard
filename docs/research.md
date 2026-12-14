# Research notes

## DIY projects reviewed

- **Adafruit – DIY Quiz Show Controller** (learn.adafruit.com/quiz-show-controller-keyboard-bluetooth): host lights in the winner's color; snap-fit printed cases. Button case prints come from here.
- **andygrunwald / things-with-buzzers** (GitHub): 4 printed buzzers on a Raspberry Pi with a GPIO hat; Jeopardy frontend with JSON game files (`game-content/`). Useful reference for the game file format.
- **schorschii / buzz1000** (GitHub): wired buzzers with WS2812B in each head over 3.5 mm 4-pin jacks.
- **RobSmithDev wireless quiz buzzer** (Hackster): 4 players, ready/reset, "pass to remaining players".
- **EricKarschner37 / Jeopardy** (GitHub): React board; host "opens the buzzers" after reading the clue.
- **rpi_ws281x**: PWM conflicts with analog audio; SPI on GPIO10 is the safe route; Pi 4 needs a fixed core_freq.

## Commercial / off-the-shelf

- Generic Amazon 4–8 player lockout sets (~$120), Me First! v4, Who's First? v3 (light tower, early-buzz lockout), Rolls GS76R (phone-cord wired), quiz-bowl systems (~$395).
- PlayStation **Buzz!** controllers: USB, Linux `hid-sony` support, ~$13 used for a set of 4. Zero-build fallback.
- Software that takes keystroke buzzers: Buzzinga (web), BuzzMaster (open source), Game Show Presenter.

## Ideas borrowed

- Kernel-timestamped edges so the first press always wins.
- Early-buzz penalty (Jeopardy rule): pressing before the host opens buzzing locks you out briefly.
- "Block players who already answered" when a question is passed.
- Optional: expose buttons as a USB keyboard so the hub works with Buzzinga-style apps.

## Boards considered

- Pi 4 — chosen. Pi 3 workable (1 GB RAM, core_freq=250 for SPI). Pi Zero W v1.1 — no usable browser (ARMv6), would need a native display app.
