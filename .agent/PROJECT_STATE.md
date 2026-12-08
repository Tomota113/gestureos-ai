PROJECT: Magic Wand IA (ex GestureOS AI)
DATE: 2026-12-06
ARCHITECTURE: Arduino Uno (MPU6050 GY-521 I2C A4/A5 + LCD 16x2 parallel 4-bit RS12 E11 D4-5 D5-4 D6-3 D7-2) streams IMU at 100 Hz over 115200 baud; PC Python runs the TFLM magic_wand pipeline (stroke -> 32x32 raster -> pretrained 10-digit model) and sends the result to the LCD. NO servo (user decision 2026-12-06). ESP32 architecture archived at tag esp32-m13.
BRANCH: pivot-uno-pc
STATUS: J1-J7 done (software). J8 first flash: IMU stream validated at rest; strokes/axes/accuracy pending.

J1: firmware/uno builds (pio, RAM 899/2048 B, Flash 10190/32256 B); native core tests OK (protocol mw1, CRC, commands, calibration, LCD text). docs/protocol.md. No flash, no hardware run.

UPSTREAM: tensorflow/tflite-micro-arduino-examples@7948b85e (archived), examples/magic_wand; LSM9DS1 reference 119 Hz, +/-2000 dps, +/-4 g. Public digits dataset petewarden/magic_wand_digit_data@8170591 (sha256 zip 7d9c0cb4...). Downloaded to session scratchpad only.

ENV: .venv-wand (Python 3.12, tensorflow 2.22.0, numpy 2.5.5, matplotlib 3.11.2, pyserial 3.5). Old .venv (3.14) untouched.

USER DATA: data/raw, data/pending, data/session_notes, backups/, reports/hardware untouched.
HARDWARE: PHYSICAL (reported by the user via a side session, 2026-12-06): LCD 16x2 parallel wired and working with the Arduino LiquidCrystal HelloWorld example, LiquidCrystal(12, 11, 5, 4, 3, 2) -> 'hello, world!'. Actual wiring: VSS->GND, VDD->5V, V0->GND direct (no potentiometer), RS->D12, RW->GND, E->D11, D0-D3 unconnected, D4->D5, D5->D4, D6->D3, D7->D2, BLA->3.3V (no resistor), BLK->GND. GY-521 wired per plan (VCC 5V, GND, SCL A5, SDA A4, AD0/INT unconnected) but NOT tested: waits for the Uno firmware flash. D9 free (no servo). Still pending: IMU, real rate, axes, our firmware's LCD screens, accuracy/latency.

J2: pc/magicwand protocol.py (strict mw1 parser, CRC, commands), link.py (SerialLink thread, SampleConverter units/axis map/micros wrap/lost frames), simulator.py (FakeUno, SIMULATION only). Python parser accepts frames produced by the real C++ encoder. 8 tests OK.

J3: pc/magicwand stroke.py (StrokeTracker = port of magic_wand.ino front end, Resampler 100->119 Hz), raster.py (port of rasterize_stroke.cpp), model.py (tf.lite.Interpreter, contract checks, notebook threshold 0.75 = uncalibrated softmax). third_party/magic_wand = vendored reference sources (sha256 listed). Tests compile the reference natively: raster bit-exact (random + public strokes); stroke detection same trigger samples, points within 1 LSB on synthetic sessions. models/magic_wand_digits.tflite extracted (sha256 c123604f..., 30880 B). Public digits pipeline sanity 993/1000 top-1 — ~80% were training data, NOT an accuracy claim. 15 tests OK.

J4: recognizer.py (resample+tracker+raster+model, detection timestamps), live.py (CLI --port/--simulate, --axes, --threshold, G commands, ack latency print), plot.py (matplotlib stroke/raster/scores), datasets.py (petewarden JSON format), simulator.digit_motion (SYNTHETIC inverse of the projection + synthetic roll and wrist accelerations). Simulation (not measurements): isolated strokes 99/100 detected, 95 recognized; continuous sessions ~13% spurious extra detections (reference drift freeze), documented limit. 18 tests OK.

J5: collect.py (guided prompts on console+LCD, keep/retry/quit, exclusive session dir data/collected/<subject>/<session>/ with session.json, serial.raw, strokes.json [magic_wand format + source], rejected.json; simulation goes to work/collected-simulation with source=simulation). LCD result top line now "MAGIC WAND IA", PC sends "CHIFFRE : n" / "INCONNU" / "TRACEZ UN n" (firmware rebuilt RAM 889 B, Flash 10180 B). notebooks/retrain_magic_wand.ipynb: official CNN + augmentation, raster identical to PC (tested), test = whole user sessions (warns when not independent), skips simulation files, int8 export with checked contract; smoke run locally (1 epoch, copies of public strokes as fake user data, code-path check only, metrics meaningless). 23 tests OK.

J6: evaluate.py — live guided trials (prompt on LCD, confusion matrix incl. INCONNU column, latency stages: motion end->detection [Uno clock, estimate], detection->send [PC], send->ack [serial+LCD], serial ping baseline) and --offline on strokes.json; reports in reports/evaluations/<time>/ (simulation: work/evaluations-simulation/) with results.json, summary.md, confusion.png, serial.raw; never overwrites. CLI run in simulation + offline on public digits (993/1000, pipeline check only). 26 tests OK.

J7: README (architecture, real status table, wiring tables + ASCII diagram, axis mounting table, install, usage, MPU6050->model adaptation table, structure, physical validation checklist, provenance), requirements.txt (pinned, resolves in .venv-wand), editable install checked, AGENT_STATE/ANTIGRAVITY_HANDOFF/decisions updated.

J8 (2026-12-06, user-approved flash): real Uno run. IMU detected, calibration OK, 100.2 Hz, 0 seq gaps, ping 3.5 ms, LCD ack 10 ms, accel norm at rest 1.17 g. Fixes: detailed IMU errors + pull-up probe, calibration settle samples, LCD row cache, reset_input_buffer. Raw captures kept in reports/hardware/uno-first-boot-20261206_*.serial. Flash writes intermittently miss one byte (verify catches it).

J8b (2026-12-06): I2C bus recovery at sensor init (MPU6050 stuck holding SDA after a Uno reset mid-read, ~10 s outage seen), wait_header skips pre-boot frames and reports S/E, CRC-checked frame recovery after reset noise. 11 of 12 real openings: H in 4.25 s with no E; the remaining one fixed on the PC side. 29 tests OK.

J9 (2026-12-08): user switched to an I2C LCD (PCF8574) on the MPU6050 bus; parallel pins D2-D5, D11, D12 freed. Firmware driver + incremental non-blocking updater (native tests); docs/protocol.md section LCD I2C; README wiring table. Built, not flashed.
J9 flashed 2026-12-08: LCD I2C found, 0 seq gaps, dt max 10.4 ms with LCD updates, G ack 31-42 ms. Visual check pending.
J10 (2026-12-08): axis default fixed to -x,-y,z (X arrow toward the tip); previous default drew digits upside down. Physical-rotation regression test added.
LCD I2C readable, confirmed visually by the user (2026-12-08).
