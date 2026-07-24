# Building Clapy: real-time manga colorization as a JIT compiler for color

*A build write-up.*

## The idea

Most long-running manga have an anime adaptation. The anime is already colored — by people who made the same creative decisions the manga's own art team would make, since it's the same source material. That's a ground truth that almost every existing "AI colorization" tool throws away: they either need a human to hand-paint every panel, or they hallucinate colors with nothing to anchor them.

Clapy's angle: extract the anime's color decisions once per series — as a compact style signature, not as pixels — and apply that signature live, per manga page, as the reader turns to it. Call it a JIT compiler for color: the "source" is a black-and-white page, the "compiled output" is a colorized one, and the compilation step is a cheap diffusion inference pass guided by a palette and LoRA weights extracted offline.

The numbers are the whole pitch: pre-coloring and hosting every page of a 10,000-series catalog is roughly 12 TB. Storing a ~10 MB style signature per series and compiling color on demand is roughly 100 GB. Be a calculator, not a hard drive.

## What got built

Ten phases, roughly in this order:

1. **Ingestion.** Pull black-and-white pages from MangaDex, sample frames from the anime adaptation via a Consumet/FFmpeg pipeline — offline only, never live-scraped per request.
2. **DNA extraction.** Offline KMeans clustering over sampled anime frames produces a color-centroid palette; a LoRA gets trained against the same frames. This is the "compile once" step.
3. **The inference wrapper.** SDXL + ControlNet + the per-series LoRA + YOLOv8 panel detection, wired together with a real fail-open chain: OOM retries once at reduced steps, then falls back to the original black-and-white crop rather than ever failing the whole page.
4. **The queue.** Celery, three priorities — the chapter you're on now (70% GPU share), the next few chapters pre-colorizing in the background (30%), and an off-peak DNA-extraction cron. The "lookahead" is the whole point: inference is slow (3-15s/page), but a reader is slower, so the system stays ahead of them instead of making them wait.
5. **Caching, delivery, observability.** Redis-cached colorized pages, a WebSocket bridge that pushes a finished page across the API/worker process boundary the moment it's ready, Prometheus + Grafana, structured logs correlated by request id.
6. **The frontend.** A real reader — sign in, open a chapter, watch it swap from black-and-white to color as the WebSocket delivers it.
7. **Real accounts and a real catalog.** Google OAuth, a live MangaDex-backed Browse/Library, replacing what had been mock data through most of the build.
8. **Hardening.** The subject of the rest of this write-up.

## What "hardening" actually turned up

The tests that are worth writing about aren't the ones that pass quietly — they're the ones that found something real. A few from this project:

**A load test found a genuine race condition.** Simulating 100 concurrent readers opening chapters, a lookahead-dedup query that checked "is this chapter already queued?" had no `LIMIT 1`. Under real concurrency, two readers could both pass the check before either's insert committed, so the query legitimately matched more than one row and `scalar_one_or_none()` raised — a 500 on the whole chapter-open request, from something that only shows up under actual concurrent load, never in a single-request test.

**The same load test found a connection-pool sizing bug that only exists because of how the system is deployed.** The pool size in config was set as if one process existed. In reality, the API process and every Celery worker child each import that same config and get their *own* pool — so the real ceiling was several times the configured number, and Postgres's own connection limit got exhausted so badly that even an unrelated `psql` connection was refused, and it didn't recover on its own. The fix (raise Postgres's ceiling, right-size the per-process pool) was straightforward once the actual failure mode was visible; finding it required actually running the concurrent load, not reasoning about it.

**A GPU-OOM stress test caught a real coverage gap, not a real bug.** Unit tests proved the retry-then-fallback logic in isolation, and proved the pipeline's per-panel retry against a fake error. Nothing had proven the two *wired together*, for real, under volume. Running 60 real OOM-and-retry cycles through the actual `DiffusionInference` class confirmed the full fail-open chain holds — worth building even though it didn't find a bug, because "the unit tests pass" and "the fail-open chain actually holds under real conditions" are different claims.

**Rate limiting had a subtle library gotcha.** Adding a per-user tier on top of an existing per-IP backstop, the naive version silently *replaced* the IP limit instead of stacking with it — `slowapi`'s `override_defaults` defaults to `True`, and the fix is one keyword argument, but the two failure modes (both limits enforced vs. one silently dropped) look identical until you actually fire requests at it and check.

**Two end-to-end tests had quietly gone stale.** Real Google OAuth replaced a mock sign-in flow in an earlier phase, but two Playwright tests still asserted the *old* mock-mode redirect behavior — passing against nothing, since they'd never been re-run against real mode. Rewriting them meant minting a real signed JWT locally (the same trick the load test and demo seed script use) and driving the app through its own real OAuth-completion route, so the tests now exercise the actual code path a signed-in user hits.

## What's honestly still missing

The inference pipeline — SDXL, ControlNet, the LoRA, YOLOv8 — has never run against a real GPU with real model weights in any environment this project has been developed in. Every stage is real code, and the fail-open path has been proven for real (see above), but "proven the fallback works" and "proven the primary path works" are different claims, and only the first one is true right now. Every real chapter open today dispatches a genuine Celery job that correctly fails at the GPU step and falls back to the original black-and-white page — which is the system working exactly as designed, not a bug being quietly tolerated.

The backend also isn't deployed. A CPU-only staging box would prove the API boots and would not prove the product works, and wasn't worth paying for just to make that narrower claim. The frontend is deployed on its own free tier; the backend deploy is the next real step, gated on having an actual GPU host worth pointing it at.

## The throughline

Almost everything above came from the same habit: don't trust a claim about the system until you've actually run the thing the claim is about. A 100-reader load test, not an estimate of what 100 readers would do. A real OOM cycled through the real retry logic, not a mock exception. A real signed JWT driving the real OAuth-completion route, not an assertion about what used to happen in mock mode. The bugs worth finding were never in the code paths that had already been reasoned about carefully — they were in the gap between "this should work" and "this has been made to actually run."
