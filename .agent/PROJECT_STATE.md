PROJECT: Magic Wand IA (ex GestureOS AI)
DATE: 2026-12-06
ARCHITECTURE: Arduino Uno (MPU6050 GY-521 I2C A4/A5 + LCD 16x2 parallel 4-bit RS12 E11 D4-5 D5-4 D6-3 D7-2) streams IMU at 100 Hz over 115200 baud; PC Python runs the TFLM magic_wand pipeline (stroke -> 32x32 raster -> pretrained 10-digit model) and sends the result to the LCD. NO servo (user decision 2026-12-06). ESP32 architecture archived at tag esp32-m13.
BRANCH: pivot-uno-pc
STATUS: J1, J2 done. J3..J7 pending.

J1: firmware/uno builds (pio, RAM 899/2048 B, Flash 10190/32256 B); native core tests OK (protocol mw1, CRC, commands, calibration, LCD text). docs/protocol.md. No flash, no hardware run.

UPSTREAM: tensorflow/tflite-micro-arduino-examples@7948b85e (archived), examples/magic_wand; LSM9DS1 reference 119 Hz, +/-2000 dps, +/-4 g. Public digits dataset petewarden/magic_wand_digit_data@8170591 (sha256 zip 7d9c0cb4...). Downloaded to session scratchpad only.

ENV: .venv-wand (Python 3.12, tensorflow 2.22.0, numpy 2.5.5, matplotlib 3.11.2, pyserial 3.5). Old .venv (3.14) untouched.

USER DATA: data/raw, data/pending, data/session_notes, backups/, reports/hardware untouched.
HARDWARE: nothing wired/flashed; all physical validation pending (user wires later).

J2: pc/magicwand protocol.py (strict mw1 parser, CRC, commands), link.py (SerialLink thread, SampleConverter units/axis map/micros wrap/lost frames), simulator.py (FakeUno, SIMULATION only). Python parser accepts frames produced by the real C++ encoder. 8 tests OK.
