# Protocole série « mw1 » (Arduino Uno ↔ PC)

Liaison USB série, **115200 bauds, 8N1**. Les broches D0/D1 de l'Uno sont
réservées à cette liaison. Toutes les trames sont des lignes ASCII terminées par
`\n` (un `\r` éventuel est ignoré).

Implémentations : `firmware/uno/lib/wand_core/wand_protocol.cpp` (Uno) et
`pc/magicwand/protocol.py` (PC). Les tests croisent les deux : le PC doit
accepter les trames produites par le code C++ réel.

## Uno → PC

Chaque ligne a la forme `<corps>*<crc>\n`, où `<crc>` est le CRC-32 IEEE (le
même que `zlib.crc32`) du corps, écrit en 8 chiffres hexadécimaux minuscules.
Une ligne dont le CRC est faux est rejetée par le PC.

| Type | Corps | Sens |
|---|---|---|
| `S` | `S,<état>` | État : `boot`, `calibrating`, `calib_retry` (mouvement détecté pendant la calibration, reprise) |
| `H` | `H,mw1,<rate_hz>,<acc_lsb_g>,<gyro_lsb_dps_x10>,<gox>,<goy>,<goz>,<calib>` | En-tête de flux, envoyé après chaque calibration. `calib` = `ok` ou `fail` |
| `D` | `D,<seq>,<t_us>,<ax>,<ay>,<az>,<gx>,<gy>,<gz>,<sat>` | Un échantillon IMU |
| `A` | `A,<id>,<t_us>` | Accusé d'une commande `G` (une fois le texte affiché sur le LCD) ou `P` |
| `E` | `E,<code>` | Erreur : `imu_noack_sda<0|1|l>scl<0|1|l>` (rien ne répond en 0x68/0x69 ; état de chaque ligne : `1` = résistance de tirage externe détectée, donc un module (GY-521 ou LCD, qui partagent le bus) relié et alimenté sur cette ligne ; `0` = ligne flottante, fil non relié ; `l` = ligne maintenue à 0 V malgré le tirage interne : capteur bloqué ou court-circuit à GND), `imu_id_<xx>` (WHO_AM_I inattendu, en hexadécimal), `imu_config` (écriture/relecture de registre en échec), `i2c`, `lcd_noack` (aucun LCD I2C trouvé au démarrage), `lcd_i2c` (écriture LCD refusée), `bad_cmd`, `cmd_too_long` |

### Champs de `H`

Valeurs actuelles : `H,mw1,100,8192,164,<gox>,<goy>,<goz>,ok`.

- `rate_hz` = 100 : cadence nominale (diviseur MPU6050 = 9, filtre passe-bas (DLPF) d'environ 20 Hz).
- `acc_lsb_g` = 8192 : plage ±4 g.
- `gyro_lsb_dps_x10` = 164 : 16,4 LSB par °/s, plage ±2000 °/s (la plage de
  l'exemple magic_wand d'origine, LSM9DS1).
- `gox,goy,goz` : décalages du gyroscope en LSB, mesurés au démarrage
  (50 échantillons de stabilisation ignorés, puis moyenne de 200 échantillons,
  soit 2,5 s en tout, baguette immobile). L'immobilité est
  exigée : écart crête à crête ≤ 64 LSB (3,9 °/s) sur chaque axe, sinon reprise.
  Après 5 essais en échec, les décalages valent 0 et `calib=fail` ; le PC
  garde de toute façon l'estimation de dérive de magic_wand.

`seq` repart à 0 après chaque `H`.

### Champs de `D`

- `seq` : compteur 16 bits des trames `D` envoyées (repasse de 65535 à 0).
- `t_us` : `micros()` de l'Uno au moment où le signal de donnée prête (DATA_RDY)
  est vu, sur 32 bits (repasse à 0 après environ 71 min). Ce n'est pas un horodatage
  matériel. Le PC déroule ce compteur et détecte les trous de cadence grâce à ces
  horodatages : un échantillon manqué par le MPU6050 ne crée pas de trou dans `seq`.
- `ax,ay,az` : accélération brute (int16, LSB, 8192 par g).
- `gx,gy,gz` : vitesse angulaire **corrigée** du décalage (`brut − go`), en LSB
  (16,4 par °/s). Elle peut légèrement dépasser la plage int16.
- `sat` : masque des axes saturés sur la valeur brute (bits 0-2 : accéléromètre x, y, z ;
  bits 3-5 : gyroscope x, y, z).

Longueur maximale d'une trame `D` : 61 octets de corps + 10 (`*crc\n`). À
100 Hz, cela occupe au plus environ 62 % du débit de 115200 bauds.

## PC → Uno

Commandes sans CRC, d'au plus 31 octets avant `\n`, en ASCII imprimable
uniquement. Une ligne trop longue ou contenant un octet non imprimable donne
`E,cmd_too_long` ; une commande mal formée donne `E,bad_cmd`.

| Commande | Effet | Réponse |
|---|---|---|
| `G,<id>,<texte>` | Affiche `MAGIC WAND IA` sur la ligne 1 et `<texte>` (1 à 16 caractères, virgules permises) sur la ligne 2 | `A,<id>,<t_us>` une fois le texte affiché |
| `P,<id>` | Ping (mesure de l'aller-retour) | `A,<id>,<t_us>` |
| `C` | Relance la calibration du gyroscope (ou la détection du capteur s'il était en erreur) | `S,calibrating` puis `H,…` |

`id` est un entier décimal de 0 à 65535, sans zéro de tête superflu (au plus
5 chiffres). Le PC envoie par exemple `G,42,CHIFFRE : 3` pour un chiffre
reconnu, `G,43,INCONNU` pour un tracé rejeté, ou `G,44,TRACEZ UN 3` pendant la
collecte.

## Séquence type

```
Uno: S,boot*…
Uno: S,calibrating*…            (LCD : CALIBRATION / NE PAS BOUGER)
Uno: H,mw1,100,8192,164,-12,7,30,ok*…   (LCD : MAGIC WAND IA / PRET - TRACEZ)
Uno: D,0,8123456,120,-340,8190,-4,2,1,0*…
Uno: D,1,8133460,…
PC : G,1,CHIFFRE : 3
Uno: A,1,9134001*…              (LCD : MAGIC WAND IA / CHIFFRE : 3)
```

Si le MPU6050 n'est pas initialisé : `E,imu_noack_sda…scl…`, `E,imu_id_<xx>` ou `E,imu_config` (LCD : `ERREUR CAPTEUR / VERIF.
CABLAGE`), avec une nouvelle tentative toutes les 2 s. Après 10 erreurs I2C
consécutives : `E,i2c`, puis nouvelle détection du capteur.

## LCD I2C

Le LCD 16×2 est piloté par un module I2C PCF8574 (câblage standard du module :
P0=RS, P1=RW, P2=E, P3=rétroéclairage, P4-P7=D4-D7), sur le même bus que le
MPU6050 (A4/A5, 100 kHz, la limite du PCF8574). L'Uno cherche le module en
0x27, 0x3F, puis 0x20-0x26 et 0x38-0x3E. Un caractère prend environ 0,65 ms
sur le bus (une ligne environ 11 ms, plus que la période de 10 ms) : l'Uno
n'écrit donc que les caractères qui changent, un par un, dans les 6 ms qui
suivent chaque échantillon. Aucun échantillon n'est retardé ; un texte de
16 caractères s'affiche en quelques périodes (environ 20 à 60 ms). L'accusé
`A` d'une commande `G` part quand le texte est entièrement affiché ; si un
nouveau `G` arrive avant, l'accusé du précédent part immédiatement.

Sans LCD au démarrage : `E,lcd_noack`, le flux IMU continue et le LCD est
recherché toutes les 2 s (sa réinitialisation, environ 60 ms, crée alors un trou
dans les instants `t_us` sans perte de numéro de séquence). Une écriture refusée
donne `E,lcd_i2c` et la même recherche. Les accusés `G` partent alors sans
attendre l'affichage.

Au démarrage du capteur (et à chaque nouvel essai), l'Uno libère d'abord le
bus I2C : si SDA est maintenue basse, il envoie jusqu'à 18 impulsions sur SCL
puis une condition STOP. Le MPU6050 n'est pas redémarré avec l'Uno ; un
redémarrage pendant une lecture le laissait bloqué environ 10 s (constaté).

Ouverture du port côté PC : elle redémarre l'Uno, mais des octets émis avant
le redémarrage peuvent encore arriver (constaté sur le matériel, y compris un
ancien `H`). Le PC ignore donc tout ce qui précède le premier `S,boot` ; les
lignes invalides de cette phase sont comptées à part (`stale_lines`). Pendant
l'attente de `H`, les trames `S` et `E` sont affichées et relancent le délai
d'attente : un capteur absent est réessayé tant que l'Uno le signale.
