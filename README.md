# gtamac

Herramienta personal para correr **GTA V (Steam, copia original)** en macOS con Apple Silicon,
orquestando Wine + D3DMetal (Game Porting Toolkit de Apple) + Steam para Windows.

> Solo modo historia. GTA Online usa BattlEye y bloquea Wine/Proton: no esta soportado ni se intentara evadir.

## Equipo objetivo

- Apple M5, 16 GB RAM, macOS 27
- SSD externo USB 3.1 Gen 2 (10 Gb/s), exFAT
- GTA V Legacy (DX11)

## Uso

```sh
./gtamac.sh doctor              # verifica requisitos; detecta discos externos
./gtamac.sh doctor --disk RUTA  # verifica un disco/carpeta concreto
```

Tests (Python 3.9+, sin dependencias):

```sh
python3 -m unittest
```

## Plan

| Fase | Contenido | Estado |
|---|---|---|
| 0 | Requisitos: Rosetta 2, Xcode CLT, GPTK, disco externo | En curso |
| 1 | Motor: Wine + D3DMetal, prueba con juego DX11 liviano | Pendiente |
| 2 | CLI `gtamac`: `init`, `install`, `run`, `doctor`, perfiles | Pendiente |
| 3 | Pulido: logs, backend DXVK alternativo, `.app` para el Dock | Pendiente |
| 4 | (Opcional) Probar GTA V Enhanced (DX12) | Pendiente |

## Decisiones

- **Lenguaje:** Python 3 (solo stdlib, compatible con el `python3` del sistema).
- **Almacenamiento (propuesta, por confirmar):** el SSD externo es exFAT (sin symlinks ni permisos Unix, que Wine necesita).
  Prefijo de Wine y juego viven en una imagen APFS `gtamac.sparsebundle` dentro del SSD,
  montada por la herramienta. No se reformatea el disco.
- **D3DMetal:** cada usuario descarga GPTK desde developer.apple.com; la licencia no permite redistribuirlo,
  asi que este repo nunca incluye binarios de Apple.

## Autor

Nicolas Barbosa
