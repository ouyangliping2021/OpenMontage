# OpenMontage Auto

Esta versão usa planos Auto. Para criar uma animação local, instale Python 3.11, Node LTS, Chromium, FFmpeg e ffprobe. Em um ambiente virtual do Python, execute os comandos abaixo.

```bash
make install-dev install-revideo
python -m examples.revideo.prepare lever orchard --reference examples/revideo/water.mp4
python -m lib.production status orchard --brief
```

Revise os quadros antes de exportar. Consulte o [guia de uso](README.md), a [análise de referências](docs/reference.md) e o [fluxo Revideo](docs/revideo.md).
