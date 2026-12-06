CURRENT (2026-12-06): software milestones J1-J7 done on branch pivot-uno-pc (not merged, not pushed).
NEXT (needs the user / hardware):
1. LCD already validated by the user (HelloWorld) and GY-521 wired. Next: flash (pio run -d firmware/uno -t upload), check LCD CALIBRATION -> PRET and that the IMU is detected (no E,imu_init).
2. live --no-plot: check lost frames / rejected lines; validate axis direction (vertical stroke).
3. evaluate with the official model (first real accuracy/latency numbers).
4. collect several sessions, retrain in Colab, evaluate on unseen sessions.
Never present simulation or public-data numbers as the user's measurements.
