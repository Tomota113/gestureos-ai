# Modèles

## `magic_wand_digits.tflite` (pré-entraîné, officiel)

- Source : tableau C `magic_wand_model_data.cpp` de
  `tensorflow/tflite-micro-arduino-examples`, commit `7948b85e…`
  (Apache-2.0, voir `third_party/magic_wand/LICENSE`). Le dépôt ne publie pas
  de fichier `.tflite` : `tools/fetch_upstream.py` télécharge le tableau C,
  vérifie son SHA-256, puis en extrait les octets.
- SHA-256 : `c123604fa66d3c04dd56fb9fd35ad614e2ecd8d5b606127c626ffd96627cdd42`
  (30 880 octets).
- Classes : chiffres `0`…`9` tracés en l'air.
- Entrée : int8 `[1, 32, 32, 3]`, scale 1.0, zero point −128 (image
  uint8 − 128). Sortie : int8 `[1, 10]`, scale 1/256, zero point −128.
- Entraîné par Pete Warden sur environ 1000 tracés d'une seule personne
  (`petewarden/magic_wand_digit_data`), avec une Arduino Nano 33 BLE Sense.

### Ce qui a été vérifié (sans matériel)

Sur les 1000 tracés publics, rasterisés par le portage Python : 993/1000
corrects (top-1). Environ 80 % de ces tracés ont servi à entraîner le modèle,
et le notebook ne fixe pas de graine : on ne peut pas isoler ceux qui n'ont pas
servi. Ce chiffre vérifie donc le **câblage du pipeline**. Ce n'est **pas** une
mesure de précision sur vos gestes, avec votre MPU6050.

## Modèles réentraînés

Le notebook `notebooks/retrain_magic_wand.ipynb` produit un `.tflite` avec le
même format d'entrée et de sortie. Placez-le ici sous un autre nom (les fichiers
autres que le modèle officiel ne sont pas versionnés), puis passez-le avec
`--model`.
