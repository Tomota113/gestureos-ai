# gestureos-ai

## Rôle
Magic Wand IA : acquisition IMU sur Arduino Uno et reconnaissance de chiffres sur PC. Lire AGENTS.md et AGENT_STATE.md.

## Stack
Firmware C++ (PlatformIO) dans `firmware/uno` ; côté PC Python 3.12, TensorFlow, pyserial (`pc/magicwand`).

## Lancer
```bash
pio run -d firmware/uno -t upload
.venv-wand/bin/python -m magicwand.live --port /dev/ttyACM0
.venv-wand/bin/python -m magicwand.live --simulate 3,7,1   # sans carte
```

## Tester
```bash
.venv-wand/bin/python -m pytest tests
```
