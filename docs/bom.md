# Bill of materials

## Hub

| Part | Qty | Notes |
|---|---|---|
| Raspberry Pi 4 + microSD | 1 | Have it |
| USB-C power supply, 5.1 V 3 A | 1 | Have a 3 A adapter; the official Raspberry Pi 15 W supply is ideal. Slim or right-angle plug fits the front opening best |
| GX12 2-pin panel socket | 5 | Ordered (GX12-2, 10 sets) |
| 16-LED WS2812 5050 ring | 1 | ~44.5 mm OD; measure before printing the lens |
| 1N4001 diode | 1 | Optional: ring-flicker fallback 1 (inline in the ring's 5V wire) |
| 74AHCT125 (DIP-14) + socket | 1 | Optional: ring-flicker fallback 2 (3.3V → 5V level shifter) |
| 1k resistor | 5 | Button inputs |
| 100 nF ceramic capacitor | 5 | Button inputs |
| 330 Ω resistor | 1 | Ring data line |
| 470–1000 µF 6.3V+ electrolytic | 1 | Across ring power |
| 5×7 cm perfboard | 1 | |
| 16 mm momentary panel pushbutton | 1 | Safe shutdown (spare from the buzzer handles) |
| M3 heat-set inserts (≤ 5.7 mm long, ~4.6 mm OD) + M3×6 button head | 4 each | Lid. Not longer than 6 mm: the insert holes are 6 mm deep. See `hardware/case/README.md` |
| M2.5×6 screws | 4 | Pi standoffs (self-tap; ×8 is too long) |
| M2×5 (or ×6) screws | 4 | Perfboard standoffs (self-tap) |
| 18 AWG + 22–24 AWG hookup wire | — | |
| Rubber feet, 10 mm | 4 | Recesses printed in the base |

## Per remote (×5)

| Part | Qty | Notes |
|---|---|---|
| Adafruit printed button case | 1 | Player colors + host |
| Arcade / momentary button | 1 | Unlit, 2 wires |
| GX12 2-pin plug (cable end) | 1 | Comes with the socket sets |
| 2-conductor cable | 1 | Length to suit the table |
| Quick-disconnect terminals | 2 | Match the switch tab size |
