# Magic Wand IA

Baguette magique qui reconnaît les **chiffres 0 à 9 tracés en l'air**.

- Une **Arduino Uno** lit un MPU6050 (GY-521) à 100 Hz, envoie les mesures au PC
  et affiche le résultat sur un **LCD 16×2**.
- Le **PC (Python)** fait la reconnaissance. Il réimplémente le traitement de
  l'exemple officiel TensorFlow Lite Micro « magic_wand » (gyroscope → trait 2D
  → image 32×32) et utilise son modèle `.tflite` pré-entraîné, chargé avec
  `tf.lite.Interpreter`.

```
 MPU6050 ──I2C──► Arduino Uno ──USB série 115200──► PC Python
 (GY-521)          · lecture 100 Hz                  · réception + contrôle CRC
                   · calibration gyro                · rééchantillonnage 119 Hz
                   · LCD 16×2 I2C ◄──────── commande · trait 2D magic_wand
                                            « G »    · image 32×32 → modèle TFLite
                                                     · tracé en direct (matplotlib)
```

L'Uno ne fait que l'acquisition et l'affichage (2 Ko de RAM, aucun modèle à
bord). Le servo de la version précédente a été retiré. L'ancienne architecture
ESP32 reste disponible dans Git sous le tag `esp32-m13`.

## État réel

| Vérifié sans matériel | À valider physiquement (non fait) |
|---|---|
| Firmware Uno compilé (PlatformIO) : RAM 1000/2048 o, Flash 11 444/32 256 o ; flux IMU mesuré au repos sur la vraie carte (100,2 Hz, 0 trame perdue) | LCD I2C sur la vraie carte, tracés réels |
| Tests natifs du cœur firmware (protocole, CRC, commandes, calibration, textes LCD) | Cadence réelle et pertes de trames sur la vraie liaison série |
| Le décodeur Python accepte les trames produites par le code C++ réel | Sens des axes selon le montage du GY-521 sur la baguette |
| Portage Python comparé au code officiel compilé : image identique bit à bit ; trait identique, à ±1 LSB près sur un point | Précision sur **vos** tracés et latence réelle geste → LCD |
| Chaîne complète sur une carte **simulée** (mouvements synthétiques) | Utilité d'un réentraînement sur vos données |

Sur les 1000 tracés publics de l'exemple, le modèle pré-entraîné reconnaît
993 chiffres. Environ 80 % de ces tracés ont servi à l'entraîner : ce chiffre
vérifie le pipeline, **ce n'est pas une précision attendue sur vos gestes**. Le
modèle a été appris sur environ 1000 tracés d'une seule personne, avec un autre
capteur. Prévoyez de collecter vos tracés et de réentraîner (voir plus bas).

## Matériel et câblage

Composants : Arduino Uno, module GY-521 (MPU6050), LCD 16×2 avec module I2C
(PCF8574 soudé au dos, 4 broches GND/VCC/SDA/SCL), câble USB. **D0 et D1
restent libres** : c'est la liaison série avec le PC. Le LCD et le GY-521
partagent le même bus I2C (A4/A5) ; aucune autre broche n'est utilisée.

### Bus I2C partagé : LCD et GY-521

| Signal | Arduino Uno | LCD I2C | GY-521 |
|---|---|---|---|
| 5 V | 5V | VCC | VCC (le module a son propre régulateur 3,3 V) |
| Masse | GND | GND | GND |
| Données | **A4** (SDA) | SDA | SDA |
| Horloge | **A5** (SCL) | SCL | SCL |
| — | — | — | AD0 : GND ou libre (adresse 0x68 ; 0x69 essayée aussi) ; INT, XDA, XCL libres |

L'Uno n'a qu'une broche 5V : passez par la platine. 5V vers la ligne
d'alimentation `+`, GND vers la ligne `−`, puis A4 vers une rangée où arrivent les
deux SDA, et A5 vers une autre rangée où arrivent les deux SCL. Sur une Uno R3,
les broches SDA et SCL à côté d'AREF sont les mêmes que A4 et A5 : le LCD peut
s'y brancher directement.

```
                 Arduino Uno
              ┌───────────────┐
   USB ◄──────┤ D0/D1 (libres)│
              │            5V ├──┬── LCD VCC ── GY-521 VCC
              │           GND ├──┼── LCD GND ── GY-521 GND
              │       A4 (SDA)├──┼── LCD SDA ── GY-521 SDA
              │       A5 (SCL)├──┴── LCD SCL ── GY-521 SCL
              └───────────────┘   (rangées communes sur la platine)
```

Le firmware cherche le LCD aux adresses 0x27 et 0x3F (puis 0x20-0x26,
0x38-0x3E) : aucune adresse à configurer. Si le LCD s'allume sans texte lisible,
tournez le petit potentiomètre bleu au dos du module (contraste). Le cavalier
du rétroéclairage doit rester en place. Les deux modules ont leurs résistances
de rappel I2C ; ensemble elles restent dans les valeurs admises.

Le GY-521 ne reste pas sur la platine : il est relié par 4 fils souples (VCC,
GND, SCL, SDA) et fixé au bout de la baguette, tandis que l'Uno et le LCD restent
posés. À 100 kHz, avec les résistances de rappel des modules, 30 à 50 cm de fil
conviennent. Torsadez les 4 fils ensemble et immobilisez les connexions (ruban
adhésif) : un faux contact sur SDA ou SCL coupe le flux (l'Uno signale
`E,imu_noack…` et réessaie toutes les 2 s).

Le modèle lit des **rotations** (gyroscope), pas des déplacements : faire
glisser le capteur sur la table ne trace presque rien. Tracez en pivotant le
poignet, comme avec un pointeur laser dirigé vers un mur à 2 m, un chiffre
d'environ 1 m de haut sur ce mur, en 1 à 2 s, puis gardez la baguette immobile.

### Montage sur la baguette et axes

Comme dans l'exemple officiel, fixez le capteur **au bout de la baguette**, à
plat, avec un axe imprimé sur le GY-521 (X ou Y) parallèle au manche. Le
pipeline compense la rotation autour du manche grâce à la gravité. Seuls
comptent l'axe parallèle au manche et son sens. Choisissez l'option `--axes`
selon cet axe et le sens de sa flèche :

| Flèche du GY-521 le long du manche | `--axes` |
|---|---|
| X vers la pointe (défaut) | `-x,-y,z` |
| X vers la main | `x,y,z` |
| Y vers la pointe | `-y,x,z` |
| Y vers la main | `y,-x,z` |

Dans le repère du modèle, x va de la pointe vers la main. Ce tableau est
vérifié par un test qui simule les rotations physiques de chaque montage
(`tests/test_link.py`). Une première version avait les sens inversés : avec
la flèche X vers la pointe, les chiffres sortaient retournés de haut en bas.

**Vérification** : lancez `live` et tracez un trait vertical de haut en bas,
puis un trait horizontal de gauche à droite. Dans la fenêtre matplotlib, le
premier doit descendre et le second aller vers la droite. Sinon, la flèche du
GY-521 n'est pas montée comme vous l'avez indiqué : vérifiez-la, ou prenez la
ligne du sens opposé. Le tableau a été vérifié en simulation, pas encore sur la
vraie baguette.

## Installation

### Firmware Uno (PlatformIO)

```bash
pio run -d firmware/uno
```

```bash
pio run -d firmware/uno -t upload
```

Au démarrage, le LCD affiche `CALIBRATION / NE PAS BOUGER` : posez la baguette
pendant environ 2 s (décalages du gyroscope), puis `PRET - TRACEZ`. En cas de
mouvement pendant la calibration, l'Uno recommence, avec au plus 5 essais.

### PC (Python 3.10 à 3.12, à cause de TensorFlow ; testé avec 3.12.15)

```bash
python3.12 -m venv .venv-wand
```

(ou, avec `uv` : `uv venv --python 3.12 .venv-wand`, puis `uv pip install -r requirements.txt`
avec `VIRTUAL_ENV=.venv-wand`)

```bash
.venv-wand/bin/pip install -r requirements.txt
```

```bash
.venv-wand/bin/python tools/fetch_upstream.py
```

`fetch_upstream.py` télécharge, depuis des commits figés et avec vérification du
SHA-256, les tracés publics (pour les tests et la simulation) et le tableau C du
modèle officiel, dont il extrait `models/magic_wand_digits.tflite`. Ce modèle est
déjà versionné ; la commande le revérifie sans l'écraser.

Remarque : TensorFlow 2.22 signale que `tf.lite.Interpreter` est déprécié au
profit de LiteRT (`ai-edge-litert`). Le code utilise `tf.lite.Interpreter`
comme demandé, et `ai_edge_litert` si TensorFlow est absent (même API).

## Utilisation

Le port série se nomme `/dev/ttyACM0` sous Linux et `COM3` (ou autre) sous Windows.

### Reconnaissance en direct

```bash
.venv-wand/bin/python -m magicwand.live --port /dev/ttyACM0
```

Tracez un chiffre avec le poignet, assez vite et sans vous arrêter, puis
**immobilisez la baguette** : c'est l'immobilité qui termine le trait. La
fenêtre montre :
- le trait (orange pendant le tracé) ;
- l'image 32×32 donnée au modèle ;
- les scores.

Le LCD affiche `CHIFFRE : n`, ou `INCONNU` si le score est sous le seuil du
notebook officiel (0,75). Ce seuil est un score softmax **non calibré** : ce
n'est pas une probabilité, et il n'est pas réglé pour vous. Options utiles :
`--axes`, `--threshold`, `--model`, `--no-plot`.

Sans matériel, une carte **simulée** redessine des tracés publics :

```bash
.venv-wand/bin/python -m magicwand.live --simulate 3,7,1
```

Tout ce qui sort de `--simulate` est synthétique et n'est jamais une mesure.

### Collecter vos tracés

```bash
.venv-wand/bin/python -m magicwand.collect --port /dev/ttyACM0 --subject moi --reps 10
```

Le script demande chaque chiffre dans un ordre mélangé, sur la console et sur
le LCD (`TRACEZ UN 3`). Après chaque tracé : Entrée pour garder, `r` pour
refaire, `q` pour quitter. Chaque séance va dans son propre dossier
`data/collected/<sujet>/<séance>/`, jamais écrasé. Il contient :
- les octets série bruts ;
- `strokes.json`, au format d'entraînement de magic_wand ;
- les tracés rejetés ;
- les métadonnées.

Faites **plusieurs séances** (des jours ou des moments différents) : le notebook
garde des séances entières pour le test.

### Réentraîner (Colab)

Ouvrez `notebooks/retrain_magic_wand.ipynb` dans Google Colab, exécutez les
cellules et envoyez un zip de `data/collected/` quand il est demandé. Le notebook :
- reprend l'architecture et l'augmentation officielles ;
- utilise la même rasterisation que le PC ;
- teste sur vos séances non vues pendant l'entraînement ;
- affiche la matrice de confusion ;
- exporte un `.tflite` int8 avec le même format d'entrée et de sortie.

Copiez ce fichier dans `models/`, puis passez-le avec `--model`.

### Mesurer la précision et la latence

```bash
.venv-wand/bin/python -m magicwand.evaluate --port /dev/ttyACM0 --reps 5
```

Ce mode guidé produit la matrice de confusion (avec une colonne INCONNU) et la
latence par étape :
- fin du mouvement → détection (estimée, côté Uno) ;
- détection → envoi (calcul PC) ;
- envoi → accusé (liaison série + écriture LCD) ;
- ping série de référence.

Pour évaluer hors ligne des séances enregistrées (par exemple non utilisées à
l'entraînement) :

```bash
.venv-wand/bin/python -m magicwand.evaluate --offline data/collected/moi/20261210_101500
```

Les rapports vont dans `reports/evaluations/<date>/` : `results.json`,
`summary.md`, `confusion.png` et les octets série bruts.

## Adaptation MPU6050 → modèle magic_wand

| | Exemple officiel (Nano 33 BLE Sense, LSM9DS1) | Ce projet (Uno + MPU6050) |
|---|---|---|
| Cadence | 119 Hz | 100 Hz (diviseur 9), **rééchantillonnée à 119 Hz** sur le PC par interpolation linéaire, pour garder telles quelles les constantes exprimées en échantillons (fenêtre de 50, seuil 9,0, 320 échantillons au plus par trait) |
| Gyroscope | ±2000 °/s, en °/s | ±2000 °/s, 16,4 LSB par °/s → °/s ; décalages mesurés au démarrage par l'Uno, puis estimation de dérive de magic_wand |
| Accéléromètre | ±4 g, en g | ±4 g, 8192 LSB par g → g |
| Filtre | BW d'environ 16 Hz (registre du LSM9DS1) | Filtre passe-bas (DLPF) du MPU6050 d'environ 20 Hz |
| Axes | x le long du manche, de la pointe vers la main ; trait à partir de y et z | `--axes` remet l'axe du manche sur x (voir le tableau) |
| Horodatage | FIFO du capteur | `micros()` de l'Uno à la lecture du signal DATA_RDY ; trous détectés par le PC |

## Protocole série

Voir [docs/protocol.md](docs/protocol.md). En résumé : trames ASCII avec CRC-32
(`D` mesures, `H` en-tête de calibration, `A` accusés, `S` états, `E` erreurs),
et commandes `G,<id>,<texte>` (affichage LCD), `P,<id>` (ping) et `C`
(recalibrer).

## Structure

```
firmware/uno/            Firmware Arduino Uno (PlatformIO)
  src/                   main.cpp (boucle), mpu6050.* et lcd_i2c.* (pilotes I2C),
                         i2c_bus.* (bus partagé, déblocage)
  lib/wand_core/         Protocole, calibration, textes et mise à jour LCD (testés nativement)
pc/magicwand/            Paquet Python
  protocol.py link.py    Trames mw1, liaison série, unités, axes
  stroke.py raster.py    Portage de magic_wand (trait, image 32×32)
  model.py recognizer.py Modèle TFLite, chaîne complète
  live.py plot.py        Reconnaissance en direct + matplotlib
  collect.py             Collecte de vos tracés
  evaluate.py            Matrice de confusion et latence
  simulator.py           Carte simulée (données synthétiques)
models/                  Modèle pré-entraîné officiel (+ provenance)
notebooks/               Notebook Colab de réentraînement
third_party/magic_wand/  Sources de référence officielles (pour les tests)
tools/fetch_upstream.py  Téléchargements figés et vérifiés
tests/                   Tests Python et natifs C++
docs/protocol.md         Protocole série
data/                    Données (non versionnées)
```

## Tests

```bash
.venv-wand/bin/python -m unittest discover -s tests -t .
```

Ils demandent `g++`. Les tests qui utilisent le modèle ou les tracés publics
sont sautés si TensorFlow ou `data/external/` manquent (lancez d'abord
`tools/fetch_upstream.py`).

## Validations physiques à faire

1. Câbler, flasher, puis vérifier que le LCD affiche `CALIBRATION` puis `PRET - TRACEZ`.
2. `live --no-plot` : vérifier qu'aucune trame n'est perdue ni rejetée (bilan affiché en sortie).
3. Valider le sens des axes avec un trait vertical, puis horizontal.
4. Faire une première évaluation avec le modèle officiel (`evaluate`).
5. Collecter plusieurs séances, réentraîner, puis réévaluer sur des séances non vues.

## Licences et provenance

Le code de ce dépôt réimplémente en Python des parties de l'exemple magic_wand
(TensorFlow Authors, Apache-2.0). Les sources de référence et le modèle viennent
de `tensorflow/tflite-micro-arduino-examples` (commit `7948b85e`, dépôt archivé)
et les tracés publics de `petewarden/magic_wand_digit_data` (commit `8170591`).
Voir `third_party/magic_wand/` et `models/README.md`.
