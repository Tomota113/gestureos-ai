CHECKPOINT ID: pivot-J8-first-flash
DATE: 2026-12-06
DONE: J1-J7 software + first flash on the real Uno (user-approved). Firmware fixes from the hardware session: detailed IMU init errors (imu_noack_sda<0|1>scl<0|1>, imu_id_<xx>, imu_config), 50 settle samples before gyro calibration, LCD row cache (only changed rows rewritten), PC drops stale input bytes at port open. 26 tests OK; build RAM 961/2048 B, Flash 10684/32256 B; flash verified with avrdude.
REAL MEASUREMENTS (Uno at rest, raw captures reports/hardware/uno-first-boot-20261206_*.serial): IMU detected (after a first E,imu_init boot, cause unknown, probably a contact), calibration OK first attempt, offsets (-63,-152,-8) LSB, rate 100.15-100.25 Hz, 0 seq gaps, 0 bad lines after H, accel at rest ~(0.00,0.00,1.17) g (norm 1.17: offset/scale error to note), gyro noise sd 0.02-0.13 dps, ping RTT ~3.5 ms, G (LCD) ack RTT ~10 ms, max dt 15.2 ms only at LCD writes (no lost sample).
NOT YET VALIDATED: our LCD screens seen by the user, axes, real strokes/recognition, accuracy, latency.
SAFE TO RESUME: YES.
