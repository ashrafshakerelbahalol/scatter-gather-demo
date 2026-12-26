package com.example.scattergather.aggregator;

import java.time.Duration;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import com.example.scattergather.aggregator.ProviderFailure.Reason;

/**
 * The Scatter-Gather pattern: ask every provider at once, wait up to a deadline, merge whatever arrived.
 */
@Service
public class ScatterGatherService {

    private static final Logger log = LoggerFactory.getLogger(ScatterGatherService.class);

    private final List<QuoteProvider> providers;
    private final Executor scatterPool;

    public ScatterGatherService(List<QuoteProvider> providers, Executor scatterPool) {
        this.providers = providers;
        this.scatterPool = scatterPool;
    }

    public AggregatedQuotes scatterGather(String origin, String destination, Duration timeout) {
        var clock = new RequestClock();
        log.info("{} SCATTER start: {} providers, timeout {} ms", clock, providers.size(), timeout.toMillis());

        // SCATTER: start every call before waiting for any of them.
        List<CompletableFuture<ProviderResult>> calls = providers.stream()
                .map(provider -> scatterOne(provider, origin, destination, timeout, clock))
                .toList();

        // GATHER: each future is time-bounded and never fails, so this join is safe and cannot hang.
        CompletableFuture.allOf(calls.toArray(CompletableFuture[]::new)).join();
        return gather(calls.stream().map(CompletableFuture::join).toList(), clock);
    }

    /** The same calls one after another, for comparison. The timeout applies to each call, so the waits add up. */
    public AggregatedQuotes sequential(String origin, String destination, Duration timeoutPerCall) {
        var clock = new RequestClock();
        log.info("{} SEQUENTIAL start: {} providers, timeout {} ms each",
                clock, providers.size(), timeoutPerCall.toMillis());

        var results = new ArrayList<ProviderResult>();
        for (QuoteProvider provider : providers) {
            try {
                results.add(toResult(provider, call(provider, origin, destination, timeoutPerCall, clock), null, clock));
            } catch (RuntimeException e) {
                results.add(toResult(provider, null, e, clock));
            }
        }
        return gather(results, clock);
    }

    private CompletableFuture<ProviderResult> scatterOne(QuoteProvider provider, String origin, String destination,
                                                         Duration timeout, RequestClock clock) {
        CompletableFuture<List<Quote>> call;
        try {
            call = CompletableFuture.supplyAsync(() -> {
                // Time spent queueing for a thread counts against the deadline too.
                Duration remaining = timeout.minus(clock.elapsed());
                return call(provider, origin, destination, remaining, clock);
            }, scatterPool);
        } catch (RejectedExecutionException e) {
            // A full pool makes supplyAsync itself throw. Only this provider should be lost, not the request.
            call = CompletableFuture.failedFuture(e);
        }

        // orTimeout stops us WAITING; it does not stop the thread doing the work.
        // That is why fetch() also receives the remaining time and gives up by itself.
        return call
                .orTimeout(Math.max(0, timeout.minus(clock.elapsed()).toMillis()), TimeUnit.MILLISECONDS)
                .handle((quotes, error) -> toResult(provider, quotes, error, clock));
    }

    private List<Quote> call(QuoteProvider provider, String origin, String destination,
                             Duration timeout, RequestClock clock) {
        try {
            if (!timeout.isPositive()) {
                throw new TimeoutException("deadline passed before the call could start");
            }
            log.info("{} CALL start: {}", clock, provider.name());
            return provider.fetch(origin, destination, timeout);
        } catch (TimeoutException e) {
            throw new CompletionException(e);
        }
    }

    /** Turns any outcome, good or bad, into a plain value, so one failure cannot sink the others. */
    private ProviderResult toResult(QuoteProvider provider, List<Quote> quotes, Throwable error, RequestClock clock) {
        String name = provider.name();
        if (error == null) {
            log.info("{} CALL done: {} returned {} quotes", clock, name, quotes.size());
            return new ProviderResult(name, quotes, null);
        }

        Throwable cause = error instanceof CompletionException && error.getCause() != null ? error.getCause() : error;
        ProviderFailure failure = switch (cause) {
            case TimeoutException e -> new ProviderFailure(name, Reason.TIMEOUT, "no answer before the deadline");
            case RejectedExecutionException e -> new ProviderFailure(name, Reason.REJECTED, "scatter pool is full");
            default -> new ProviderFailure(name, Reason.ERROR, cause.getMessage());
        };
        log.warn("{} CALL {}: {} ({})", clock, failure.reason(), name, failure.message());
        return new ProviderResult(name, List.of(), failure);
    }

    private AggregatedQuotes gather(List<ProviderResult> results, RequestClock clock) {
        List<Quote> received = results.stream().flatMap(result -> result.quotes().stream()).toList();
        List<Quote> merged = received.stream()
                .filter(quote -> quote.price() != null)
                .sorted(Comparator.comparing(Quote::price))
                .toList();
        List<String> responded = results.stream().filter(r -> r.failure() == null).map(ProviderResult::provider).toList();
        List<ProviderFailure> failures = results.stream().map(ProviderResult::failure).filter(f -> f != null).toList();

        log.info("{} GATHER merge: {} quotes ({} dropped for having no price), {} responded, {} missing",
                clock, merged.size(), received.size() - merged.size(), responded.size(), failures.size());
        return new AggregatedQuotes(merged, responded, failures, clock.elapsed().toMillis());
    }

    /** {@code failure} is null when the provider responded. */
    private record ProviderResult(String provider, List<Quote> quotes, ProviderFailure failure) {
    }

    /** Request id and stopwatch; prints as {@code [3f9a1c +12ms]} so log lines can be followed and compared. */
    private static final class RequestClock {
        private final String id = UUID.randomUUID().toString().substring(0, 6);
        private final long startNanos = System.nanoTime();

        Duration elapsed() {
            return Duration.ofNanos(System.nanoTime() - startNanos);
        }

        @Override
        public String toString() {
            return "[%s +%dms]".formatted(id, elapsed().toMillis());
        }
    }
}
