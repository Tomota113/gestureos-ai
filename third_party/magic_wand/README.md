# Reference sources: TensorFlow Lite Micro « magic_wand »

Unmodified copies from `tensorflow/tflite-micro-arduino-examples` (dépôt
archivé le 24 février 2025), commit `7948b85e020470a30a83bf00e10fc43b486bfcba`,
dossier `examples/magic_wand/`. Licence Apache-2.0 (`LICENSE`).

They are not compiled into the product. The tests build them natively to check
that the Python port (`pc/magicwand/stroke.py`, `pc/magicwand/raster.py`)
reproduces the reference behaviour.

| Fichier | SHA-256 |
|---|---|
| magic_wand.ino | e0bcfb5db962df2c82540de7c01b714d067175eb1b0d6eed0fd649dea7f92a24 |
| rasterize_stroke.cpp | d7c11a8589b490029a86d0d17c04d63b6cad9d9b575d1ecff39dbd876ae07276 |
| rasterize_stroke.h | 14034bee02a59f27134111f328e512b8bbb74b59f3882acd766ee2dc777aa0db |
| LICENSE | c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4 |

The pretrained model lives in `models/` (extracted by `tools/fetch_upstream.py`).
