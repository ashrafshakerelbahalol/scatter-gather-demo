# Scatter-Gather demo

A flight quote aggregator that asks three airlines at once, waits up to a deadline, and returns whatever arrived.

```
                         ┌─► AirlineA  200 ms ─┐
GET /api/quotes ─scatter─┼─► AirlineB  500 ms ─┼─gather─► merged, sorted by price
                         └─► AirlineC  900 ms ─┘
```

The airlines are fake: they are controllers in this same app, but the aggregator calls them over real HTTP, so the
timeouts and errors are real too.

## Run

Needs Java 21 or newer. Maven is downloaded by the wrapper if it is missing.

```powershell
.\mvnw.cmd spring-boot:run
```

Run the tests with `.\mvnw.cmd verify`. On macOS or Linux, use `sh mvnw` instead of `.\mvnw.cmd`.

## Try each scenario

The provider delays are fixed, so `timeoutMs` alone picks the scenario. In PowerShell type `curl.exe`, as below; elsewhere
use `curl`. The first request after startup is slower because the JVM is still warming up.

**1. All providers succeed.** Takes about 900 ms, the time of the slowest provider and not the sum.

```powershell
curl.exe "http://localhost:8080/api/quotes?origin=CAI&destination=DXB&timeoutMs=1200"
```

**2. One provider is too slow.** Answers at about 700 ms with A and B; C is listed as `TIMEOUT`.

```powershell
curl.exe "http://localhost:8080/api/quotes?origin=CAI&destination=DXB&timeoutMs=700"
```

**3. Every provider times out.** Still HTTP 200, with empty `quotes` and all three listed.

```powershell
curl.exe "http://localhost:8080/api/quotes?origin=CAI&destination=DXB&timeoutMs=50"
```

**4. Sequential against parallel.** About 1600 ms against 900 ms. In sequential mode the timeout applies to each call,
so the worst case is three times `timeoutMs`.

```powershell
curl.exe "http://localhost:8080/api/quotes/compare-sequential?origin=CAI&destination=DXB&timeoutMs=1200"
```

**5. One provider is broken.** Restart with B always failing, then repeat scenario 1. B is listed as `ERROR`.

```powershell
.\mvnw.cmd spring-boot:run "-Dspring-boot.run.arguments=--simulated.providers.airline-b.failure-rate=1"
```

**6. Chaos.** Random delays, failures, empty replies and quotes with no price. Repeat scenario 1 a few times.

```powershell
.\mvnw.cmd spring-boot:run "-Dspring-boot.run.profiles=chaos"
```

## Response

```json
{
  "quotes": [
    {"provider": "AirlineB", "flightNumber": "B101", "origin": "CAI", "destination": "DXB", "price": 275.00, "currency": "USD"}
  ],
  "respondedProviders": ["AirlineA", "AirlineB"],
  "timedOutOrFailedProviders": [
    {"provider": "AirlineC", "reason": "TIMEOUT", "message": "no answer before the deadline"}
  ],
  "elapsedMs": 703
}
```

`reason` is `TIMEOUT`, `ERROR`, or `REJECTED` (our own thread pool was full, so the call was never made).
A provider that answers with no quotes still counts as responded. Quotes without a price are dropped.

## Read the logs

Each line has a timestamp, the thread, a request id, and the time since the request started.

- **Parallel:** three `CALL start` lines at almost the same moment, on different `scatter-N` threads.
- **Sequential:** each `CALL start` comes after the previous `CALL done`, all on one `http-nio` thread.
- **Timeout:** often logged by `CompletableFutureDelayScheduler`. That is the JDK timer thread that fires `orTimeout`;
  the worker is still busy at that moment, so it cannot report its own timeout.

## Read the code

Start with [ScatterGatherService](src/main/java/com/example/scattergather/aggregator/ScatterGatherService.java).
Four things to notice:

1. **`handle` turns failures into values.** Without it, one failed future makes `allOf(...).join()` throw and the good
   quotes are lost.
2. **`orTimeout` does not stop the work.** It only ends the waiting. The HTTP call gets the remaining time as its own
   timeout, otherwise slow providers would keep holding threads until the pool ran out.
3. **The pool is dedicated and bounded.** The default common pool is shared by the whole JVM and sized for CPU work.
4. **A full pool throws inside `supplyAsync`,** before any future exists, so it needs its own `catch`.

Delays, failure rates and pool size are in [application.yml](src/main/resources/application.yml).

### Other ways to scatter

- **Virtual threads:** replace the pool with `Executors.newVirtualThreadPerTaskExecutor()`. Threads become cheap, but you
  lose the pool's limit on concurrent calls and need another one, such as a semaphore.
- **`StructuredTaskScope`:** ties the calls to one block and cancels leftovers for you. It is a preview API in Java 21 and
  its shape changed in later versions, so this demo does not use it.

## Architecture map

Open [docs/architecture/architecture.html](docs/architecture/architecture.html) in a browser (it needs internet access for
its diagram libraries). With the app running, "Try it out" in its Swagger tab calls the live endpoints. After changing the
code, refresh it with `python docs/architecture/build_html.py --sync`.

`build_html.py` has small local additions, marked `Local addition`, that put real parameters and responses in the Swagger
tab. Keep them if you replace the file with a newer copy.
