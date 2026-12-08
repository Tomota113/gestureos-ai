CURRENT (2026-12-08): J9 I2C LCD firmware built, not flashed; the user is rewiring (I2C LCD + GY-521 on the shared A4/A5 bus, README table). Previous firmware (parallel LCD) still on the Uno. Branch pivot-uno-pc (not merged, not pushed).
NEXT (needs the user / hardware):
0. After the user's rewiring and go-ahead: flash J9 (reflash until avrdude verifies), check boot without E,lcd_noack, LCD screens, D frames with no seq gap and dt <= ~11 ms while G commands update the LCD.
1. User confirms the LCD shows "MAGIC WAND IA / TEST PC OK" (last G command sent) and the boot screens CALIBRATION -> PRET.
2. (Startup issue fixed in J8b.) live (.venv-wand/bin/python -m magicwand.live --port /dev/ttyACM0): vertical stroke to validate axis directions (--axes).
3. evaluate with the official model (first real accuracy/latency numbers).
4. collect several sessions, retrain in Colab, evaluate on unseen sessions.
Watch: intermittent flash verify errors (one byte at page offset 0x2e left 0xFF, different page each time); reflash until avrdude verifies. Suspects: USB cable/port, backlight on 3.3 V without resistor.
Never present simulation or public-data numbers as the user's measurements.
