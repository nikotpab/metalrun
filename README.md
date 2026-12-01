# metalrun

Herramienta **gratuita y de codigo abierto** para jugar **Grand Theft Auto V** (version de Steam, copia legitima)
en Macs con Apple Silicon, orquestando Wine + D3DMetal (Game Porting Toolkit de Apple) + Steam para Windows.

> **Solo modo historia.** GTA Online usa el anti-trampas BattlEye, que bloquea Wine/Proton.
> metalrun no lo soporta y **no intentara evadirlo**: hacerlo puede costarte un ban de tu cuenta.

## Requisitos

- Mac con Apple Silicon (M1 o posterior). Se recomiendan 16 GB de RAM.
- Version de macOS compatible con el Game Porting Toolkit que descargues (ver notas de Apple).
- Rosetta 2 y Xcode Command Line Tools.
- Game Porting Toolkit (`.dmg`), descargado por ti con tu Apple ID desde
  <https://developer.apple.com/download/all/>. metalrun **no** lo incluye ni lo redistribuye.
- Copia de GTA V comprada en Steam.
- ~130 GB libres (interno o disco externo rapido).

`metalrun doctor` revisa todo esto por ti.

## Uso

```sh
./metalrun.sh doctor              # verifica requisitos; detecta discos externos
./metalrun.sh doctor --disk RUTA  # verifica un disco/carpeta concreto

./metalrun.sh storage create --disk /Volumes/MiSSD   # prepara el almacenamiento
./metalrun.sh storage status                         # estado y uso
./metalrun.sh storage mount | unmount                # desmonta antes de expulsar el disco

brew tap gcenx/wine && brew trust --cask gcenx/wine/game-porting-toolkit
brew install --cask gcenx/wine/game-porting-toolkit  # Wine del Game Porting Toolkit
./metalrun.sh engine status
./metalrun.sh engine probe                           # prueba real de DirectX 11 (requiere mingw-w64)
./metalrun.sh engine update-d3dmetal                 # instala D3DMetal desde TU dmg del GPTK
./metalrun.sh engine restore                         # vuelve al D3DMetal original del cask
```

`engine update-d3dmetal` corre `engine probe` despues de instalar y **revierte solo** si DirectX 11
deja de funcionar.

### Compatibilidad del motor

| Cask `game-porting-toolkit` | Wine | D3DMetal | `engine probe` |
|---|---|---|---|
| 3.0-3 | 7.7 | 3.0 (incluido) | ✅ OK |
| 3.0-3 | 7.7 | 4.0b3 (GPTK 4.0 beta 3) | ❌ `d3d11.dll` no inicializa: requiere un Wine mas nuevo |

Recomendado hoy: dejar el D3DMetal que trae el cask.

Tests (Python 3.9+, sin dependencias):

```sh
python3 -m unittest
```

## Plan

| Fase | Contenido | Estado |
|---|---|---|
| 0 | Requisitos: Rosetta 2, Xcode CLT, GPTK, disco | Hecho (`doctor`) |
| 1 | Almacenamiento (`storage`), motor (`engine`) y prueba DX11 real (`engine probe`) | Hecho |
| 2 | CLI: `init`, `install`, `run`, perfiles de ajustes | Pendiente |
| 3 | Pulido: logs, backend DXVK alternativo, `.app` para el Dock | Pendiente |
| 4 | (Opcional) GTA V Enhanced (DX12) | Pendiente |

## Decisiones de diseno

- **Python 3, solo stdlib:** funciona con el `python3` que trae macOS, sin instalar nada.
- **Discos exFAT/NTFS:** no soportan symlinks ni permisos Unix, que Wine necesita. En esos discos metalrun
  crea una imagen APFS (`metalrun.sparsebundle`) y la monta al jugar. Nunca reformatea tu disco.
- **Sin binarios de terceros en el repo:** D3DMetal se toma de tu propia copia del GPTK y Wine se instala
  con Homebrew.

## Probado en

| Equipo | macOS | Juego | Resultado |
|---|---|---|---|
| Apple M5, 16 GB, SSD externo USB 3.1 (exFAT) | 27.2 | `d3d11probe` | DX11 OK via D3DMetal 3.0, feature level 11_1 |
| Apple M5, 16 GB, SSD externo USB 3.1 (exFAT) | 27.2 | GTA V Legacy | Pendiente (Fase 2) |

## Aviso legal

metalrun es un proyecto independiente, **no afiliado, patrocinado ni aprobado** por Rockstar Games,
Take-Two Interactive, Valve ni Apple. "Grand Theft Auto", "GTA" y sus logos son marcas de Take-Two Interactive;
se mencionan solo para indicar compatibilidad. Necesitas tu propia copia legitima del juego.
El Game Porting Toolkit esta sujeto a la licencia de Apple, que debes aceptar al descargarlo.

## Licencia

[GPL-3.0](LICENSE) - Nicolas Barbosa
