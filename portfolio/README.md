# Sharing Cortex

Run these commands from the project root with the Python standard library.

```sh
python3 portfolio/build.py
python3 portfolio/package.py
```

Open `dist/Cortex-portfolio.html` in your browser. Try **Repeat**, compare latency with accuracy, then inspect a missed question. The first card illustrates the state transitions. The charts use [recorded measurements](../benchmarks/README.md). The page embeds screenshots from the disposable [browser check](../tests/README.md). It works offline and never connects to your notebook.

The other command makes `dist/Cortex-0.8.0-source.zip`. The manifest is an explicit list so a new notebook or local configuration cannot accidentally enter the release by being in the same directory. Review changed files and screenshots before sharing. Add newly required source files to the manifest and run the demo from the extracted directory. First setup downloads the models separately.

For a live presentation follow the [three-minute walkthrough](../docs/PORTFOLIO.md). After changing the benchmark, update the narrative and chart denominators in the template before rebuilding.
