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
brew install --cask gcenx/wine/game-porting-toolkit  # aporta las librerias x86_64 para compilar
brew install bison flex gnutls freetype mingw-w64    # herramientas y headers de build
./metalrun.sh engine build                           # compila Wine desde las fuentes de CrossOver (~1 h)
./metalrun.sh engine update-d3dmetal                 # instala D3DMetal desde TU dmg del GPTK
./metalrun.sh engine probe                           # prueba real de DirectX 11

./metalrun.sh init                                   # prefijo + Steam oficial de Valve
./metalrun.sh steam                                  # abre Steam: inicia sesion e instala el juego
./metalrun.sh stop                                   # cierra Steam y Wine

./metalrun.sh run                                    # lanza GTA V Legacy via Steam con D3DMetal
./metalrun.sh run --hud                              # con FPS en pantalla (Metal HUD)
./metalrun.sh run --perf --restart                   # HUD + registro de FPS en el log del sistema
./metalrun.sh perf                                   # resume FPS y tirones de esa partida
./metalrun.sh tune                                   # ajusta settings.xml de GTA V para Mac (tras abrirlo 1 vez)
./metalrun.sh tune calidad --pantalla ventana        # otro preset / ventana sin bordes en vez de completa
./metalrun.sh rockstar                               # arreglo del Rockstar Games Launcher (run lo aplica solo)
./metalrun.sh status                                 # resumen: disco, motor, msync, Steam, juego, energia
./metalrun.sh shortcut                               # crea ~/Applications/GTA V (metalrun).app
./metalrun.sh cache list | clear                     # cache de shaders de D3DMetal
```

### Rendimiento

| Que | Por defecto | Por que |
|---|---|---|
| msync (motor CrossOver) | activado | Sincronizacion entre hilos ~3x mas rapida (ping-pong de eventos: 19.5 -> 6.6 us). `METALRUN_MSYNC=0` lo apaga |
| Perfil `equilibrado` | tope 60 FPS | Pantalla de 60 Hz y equipo sin ventilador: >60 no se ve y provoca estrangulamiento termico. `--profile rendimiento` quita el tope, `bateria` lo baja a 30 |
| Overlay de Steam en el juego | desactivado | Fuente comun de caidas y perdida de FPS bajo Wine (`SteamNoOverlayUIDrawing=1`; `--overlay` lo mantiene) |
| Modo Retina de Wine (`tune`) | activado | Sin el, Windows ve el escritorio en puntos (1280x832 en un MacBook Air de 13"): GTA entrega cuadros de ese tamano aunque pida 2560x1600 y macOS duplica cada pixel (dientes de sierra, texto pixelado). Con Retina el juego se dibuja a los pixeles reales; el DPI sube a 192 para que Steam y los launchers se vean del mismo tamano. Vale para todo el prefijo: `run` reinicia Steam si cambia (la app lo hace sola). `tune --sin-retina` lo quita |
| `tune equilibrado` | pantalla completa a resolucion nativa (2560x1664), mundo 3D a la mitad (escalado de cuadro 1/2), VSync on, DX11, FXAA, anisotropico x16, sombras suaves, efectos medios | Benchmark de GTA en un MacBook Air M5 (tope 60): igual que sin Retina, 60 FPS de media y 99,9% de cuadros bajo 33 ms en la pasada mas pesada; menus, HUD y texto nitidos y el 3D agrandado suave, sin bloques. `tune calidad` dibuja el 3D a resolucion nativa (la imagen mas nitida; en esa pasada baja a 52 FPS de media) y `tune rendimiento` baja los efectos |
| VSync del juego | activado | Sin VSync los fotogramas no van alineados al refresco y hay saltos aunque vaya a 60 FPS |
| Pantalla completa nativa de macOS (solo `GTA5.exe`) | activada | D3DMetal muestra la "pantalla completa" como una ventana sin bordes del tamano del escritorio. Con el parche `winemac-native-fullscreen` esa ventana entra en la pantalla completa de macOS, en su propio Space: los gestos del trackpad, Cmd+Tab y las demas pantallas siguen funcionando, sin barra de menu, Dock ni cursor de macOS encima. En Macs con notch el Space queda debajo de la camara: el juego sigue creyendo que ocupa la pantalla entera y macOS lo muestra escalado a esa zona, sin deformar. `tune --pantalla ventana` la quita |

Las opciones de `run` se heredan del proceso de Steam: si Steam ya esta abierto con otras, `run` pide
`--restart` (cierre ordenado con `steam.exe -shutdown`; las descargas se retoman solas).

### Solucion de problemas

| Sintoma | Que hacer |
|---|---|
| El juego dejo de arrancar sin cambios | `metalrun cache clear` (recomendacion del Read Me del GPTK) |
| El Rockstar Games Launcher no deja iniciar sesion | `metalrun run --offline` (`-scOfflineOnly`: modo historia sin login de Social Club) |
| Aviso de BattlEye | Solo GTA Online lo exige y no funciona en Wine. Para modo historia, desactiva BattlEye en los ajustes del Rockstar Games Launcher |
| FPS bajos | Conecta el cargador y quita el modo de bajo consumo (`metalrun status` lo avisa); `metalrun tune rendimiento` |
| Tirones | La primera partida compila shaders (van a menos). `run` avisa si queda poca memoria libre: cierra navegador, Teams, Outlook. Mide con `run --perf` + `metalrun perf` |
| Imagen con dientes de sierra / sin pantalla completa | `metalrun tune` (modo Retina y pantalla completa nativa) y `metalrun run --restart`; en el juego, Configuracion > Graficos > Tipo de pantalla |
| `metalrun run` no abre el juego (Steam: `AppError_16`) | Un informador de errores de Steam quedo colgado de la partida anterior y Steam lo cuenta como parte del juego. `run` lo cierra solo si GTA V no esta abierto; a mano: `metalrun stop` |
| La camara va mas rapida que antes | Con el modo Retina el raton cuenta en pixeles: baja la sensibilidad en Ajustes > Raton del juego |
| El juego no entra en pantalla completa de macOS (cursor de macOS encima, barra de menu o Dock visibles) | Si abrio detras de otra ventana, haz clic en el. `metalrun run` activa la pantalla completa nativa si no se configuro otra cosa y `metalrun tune` la vuelve a activar; Wine la lee al abrir el juego. Requiere el motor con el parche (`metalrun engine build`) |
| "The Rockstar Games Launcher failed to initialize" | `metalrun rockstar` (run ya lo aplica): el launcher necesita el Direct3D de Wine, no D3DMetal |
| Expulsar el SSD | `metalrun stop` y luego `metalrun storage unmount` (se niega si Wine sigue usando la imagen) |

### Por que compilar Wine

| Motor | Steam 64-bit | D3DMetal |
|---|---|---|
| cask `game-porting-toolkit` 3.0-3 (Wine 7.7) | ❌ se cae en `BCryptGenRandom(BCRYPT_RNG_ALG_HANDLE)` | ✅ 3.0 / ❌ 4.0b3 |
| Wine 11 de WineHQ | - | ❌ falta `macdrv_functions` (parche de CrossOver) |
| **Wine de fuentes CrossOver 26.3.0 (Wine 11.0)** + parches de metalrun | ✅ UI, conexion y login | ✅ 4.0b3 |

`engine build` usa las fuentes LGPL que publica CodeWeavers, llvm-mingw para la parte Windows y las
librerias x86_64 del cask para gnutls/freetype. Notas del build en
`metalrun/scripts/build_crossover_wine.sh` (orden del PATH, SONAME de gnutls, imports diferidos).

Parches de metalrun sobre CrossOver (`metalrun/scripts/patches/`):

| Parche | Problema en macOS |
|---|---|
| `kernelbase-cef-in-process-gpu` | UI de Steam negra y ventana del Rockstar Games Launcher invisible: el proceso GPU de CEF compone en una ventana de otro proceso |
| `ntdll-querydirectoryobject-boolean-macos` | `GetLogicalDrives` en bucle infinito (pagina Storage de Steam, Rockstar Games Launcher colgado en el logo): el clang de Apple lee el BOOLEAN `restart` con 32 bits y la basura de la pila lo vuelve TRUE |
| `server-udp-connect-port0-macos` | macOS rechaza `connect()` UDP a puerto 0; Steam no obtiene la IP local y nunca conecta a sus servidores |
| `winemac-native-fullscreen` | La "pantalla completa" de D3DMetal es una ventana sin bordes encima del escritorio, y capturar las pantallas apaga las demas y desactiva los gestos. Agrega la opcion `NativeFullscreen`: esa ventana entra en la pantalla completa nativa de macOS (Space propio). Si el Space es mas chico que la pantalla (notch), el juego conserva su marco y se muestra escalado, con el raton convertido: informarle el marco del Space hacia que GTA volviera a pedir la pantalla entera sin fin (imagen que se estira y se corta) |
| `kernelbase-hide-auto-debugger` | Al arrancar, GTA V a veces dispara una asercion de Steam; el informador de errores de Steam se cae en Wine y `winedbg` abria una consola que sacaba al juego de su pantalla completa. La consola queda oculta (el informador sigue en manos de winedbg: si muere, GTA se cierra con el) |
| `winemac-d3dmetal-destroy-deadlock` | Juego colgado en pantalla negra al arrancar: `macdrv_DestroyWindow` liberaba las superficies de D3DMetal con el candado de la ventana tomado, en orden inverso al de `client_surface_present`; si GTA cerraba una ventana auxiliar mientras presentaba un cuadro, los dos hilos se esperaban para siempre |



Tests (Python 3.9+, sin dependencias):

```sh
python3 -m unittest
```

## Plan

| Fase | Contenido | Estado |
|---|---|---|
| 0 | Requisitos: Rosetta 2, Xcode CLT, GPTK, disco | Hecho (`doctor`) |
| 1 | Almacenamiento (`storage`), motor (`engine`) y prueba DX11 real (`engine probe`) | Hecho |
| 2 | Motor propio (`engine build`), Steam (`init`, `steam`, `stop`) | En curso: Steam OK, falta GTA |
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
| Apple M5, 16 GB, SSD externo USB 3.1 (exFAT) | 27.2 | `d3d11probe` | DX11 OK via D3DMetal 4.0b3 en Wine CrossOver 26.3.0 |
| Apple M5, 16 GB, SSD externo USB 3.1 (exFAT) | 27.2 | Steam (64-bit) | UI, conexion a CM y login OK |
| Apple M5, 16 GB, SSD externo USB 3.1 (exFAT) | 27.2 | GTA V Legacy | Pendiente |

## Aviso legal

metalrun es un proyecto independiente, **no afiliado, patrocinado ni aprobado** por Rockstar Games,
Take-Two Interactive, Valve ni Apple. "Grand Theft Auto", "GTA" y sus logos son marcas de Take-Two Interactive;
se mencionan solo para indicar compatibilidad. Necesitas tu propia copia legitima del juego.
El Game Porting Toolkit esta sujeto a la licencia de Apple, que debes aceptar al descargarlo.

## Licencia

[GPL-3.0](LICENSE) - Nicolas Barbosa
