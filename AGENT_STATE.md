# Magic Wand IA — état de reprise des agents

Mis à jour : 2026-12-06 — pivot Arduino Uno + PC, jalons logiciels J1–J7 terminés, premier flash fait (branche `pivot-uno-pc`).

## Architecture actuelle
Arduino Uno (MPU6050 GY-521 en I2C, LCD 16×2 parallèle 4 bits) : acquisition à 100 Hz
et affichage seulement. PC Python : portage du traitement magic_wand de TFLM
(trait → image 32×32) et modèle pré-entraîné à 10 chiffres. Liaison série « mw1 » à 115200
bauds (`docs/protocol.md`). Pas de servo (décision de l'utilisateur du 2026-12-06).
L'architecture ESP32 (M1–M13) est archivée sous le tag `esp32-m13`.

## Terminé (vérifié sans matériel)
- J1 firmware Uno + protocole : build PlatformIO (RAM 889/2048 o), tests natifs.
- J2 liaison PC : décodeur strict, recoupé avec l'encodeur C++ réel ; simulateur.
- J3 portage magic_wand : image identique bit à bit et trait à ±1 LSB contre la
  référence compilée (`third_party/magic_wand`) ; modèle extrait (SHA-256 dans `models/README.md`).
- J4 application en direct + matplotlib ; J5 collecte + notebook Colab (test de fumée local) ;
  J6 évaluation (matrice de confusion, latences) ; J7 README, câblage, requirements.
- Suite : `.venv-wand/bin/python -m unittest discover -s tests -t .` (26 tests OK).

## À faire, dépendant de l'utilisateur
Firmware flashé sur l'Uno (2026-12-06) : IMU détectée, calibration OK, 100,2 Hz, 0 trame perdue au
repos, ping 3,5 ms, accusé LCD 10 ms (captures brutes `reports/hardware/uno-first-boot-*`).
Restent : confirmation visuelle des écrans LCD, axes, tracés réels, précision et latence réelles,
collecte de plusieurs séances puis réentraînement. Aucun score sur les données de l'utilisateur
n'existe. Les scores sur données publiques ou simulées ne sont pas des mesures.

## Données à préserver
`data/raw`, `data/pending`, `data/session_notes` (captures ESP32), `backups/`,
`reports/hardware/` : intacts. Les nouvelles séances vont dans `data/collected/` (jamais écrasées).
