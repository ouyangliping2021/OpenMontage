# OpenMontage Auto

Esta rama trabaja con planes Auto. Para preparar una animación local usa Python 3.11, Node LTS, Chromium, FFmpeg y ffprobe. Desde un entorno virtual de Python ejecuta los siguientes comandos.

```bash
make install-dev install-revideo
python -m examples.revideo.prepare lever orchard --reference examples/revideo/water.mp4
python -m lib.production status orchard --brief
```

Revisa los fotogramas antes de exportar. Consulta la [guía de uso](README.md), el [análisis de referencias](docs/reference.md) y el [flujo Revideo](docs/revideo.md).
