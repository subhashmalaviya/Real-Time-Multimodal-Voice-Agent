# Topcoder submission index

**Project:** Pulse — Real-Time Multimodal Voice Agent

**Challenge:** Real-Time Multimodal Voice Agent (Sub-500ms Video-to-Speech Streaming)

**Author:** MalaviyaSubhash (2023CS10749)

**Repository:** https://github.com/subhashmalaviya/Real-Time-Multimodal-Voice-Agent.git

This ZIP is the source-code deliverable. It includes:

1. Complete Python server and browser client (`app/`, `web/`).
2. Runnable offline simulation plus configurable live Gemini Multimodal Live (`BidiGenerateContent`) and OpenAI Realtime integrations.
3. Demo video (`demo/pulse-demo.mp4`) showing the running offline simulation with audio.
4. Implementation report (`docs/REPORT.md`), setup guide (`README.md`), and protocol reference.
5. Automated tests (`22` passing), benchmark scripts, raw local & live Gemini results (`benchmarks/`), and Docker configuration.
6. SHA-256 manifest for included files.

**Review path:** read `README.md`, start the app, click **Run guided simulation** (or add `GEMINI_API_KEY` / `OPENAI_API_KEY` in `.env` for **Live model**), then inspect `docs/REPORT.md` and `benchmarks/`.

**Disclosure:** `benchmarks/mock.json`, `benchmarks/browser.json`, `benchmarks/capture.json`, `benchmarks/filters.json`, and `demo/pulse-demo.mp4` are offline simulation/local results. `benchmarks/live.json` records a 30-run Gemini Live API benchmark (`30/30` completed, `31.11 ms` p95 app cancel ack, `4,249.22 ms` p95 TTFAB over residential internet before `gemini-3.1-flash-live-preview` and compression updates). No live sub-500 ms claim, real-world visual accuracy score, or acoustic sub-150 ms claim is made. Docker setup is provided but was not built in the preparation environment.

No API key, private media, virtual environment, or external account credentials
are included.
