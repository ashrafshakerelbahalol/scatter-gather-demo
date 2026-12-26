package com.example.scattergather.aggregator;

import static com.example.scattergather.aggregator.ProviderFailure.Reason.ERROR;
import static com.example.scattergather.aggregator.ProviderFailure.Reason.REJECTED;
import static com.example.scattergather.aggregator.ProviderFailure.Reason.TIMEOUT;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class ScatterGatherServiceTest {

    private static final Duration GENEROUS = Duration.ofSeconds(5);

    private ExecutorService pool = Executors.newFixedThreadPool(3);

    @AfterEach
    void stopPool() {
        pool.shutdownNow();
    }

    @Test
    void allProvidersSucceed_mergesAndSortsByPrice() {
        var result = scatter(GENEROUS,
                provider("A", () -> List.of(quote("A", "300"), quote("A", "100"))),
                provider("B", () -> List.of(quote("B", "200"))),
                provider("C", () -> List.of(quote("C", "50"))));

        assertThat(result.quotes()).extracting(q -> q.price().intValue()).containsExactly(50, 100, 200, 300);
        assertThat(result.respondedProviders()).containsExactly("A", "B", "C");
        assertThat(result.timedOutOrFailedProviders()).isEmpty();
    }

    @Test
    void oneProviderSlowerThanTimeout_returnsPartialResultWithoutWaitingForIt() {
        var result = scatter(Duration.ofMillis(300),
                provider("A", () -> List.of(quote("A", "100"))),
                provider("SLOW", () -> {
                    Thread.sleep(3_000);
                    return List.of(quote("SLOW", "1"));
                }),
                provider("C", () -> List.of(quote("C", "50"))));

        assertThat(result.quotes()).extracting(Quote::provider).containsExactly("C", "A");
        assertThat(result.respondedProviders()).containsExactly("A", "C");
        assertThat(result.timedOutOrFailedProviders())
                .extracting(ProviderFailure::provider, ProviderFailure::reason)
                .containsExactly(tuple("SLOW", TIMEOUT));
        assertThat(result.elapsedMs()).isBetween(250L, 2_000L);
    }

    @Test
    void allProvidersFailOrTimeOut_returnsEmptyResultInsteadOfThrowing() {
        var result = scatter(Duration.ofMillis(200),
                provider("A", () -> {
                    throw new IllegalStateException("boom");
                }),
                provider("B", () -> {
                    Thread.sleep(3_000);
                    return List.of();
                }),
                provider("C", () -> {
                    throw new IllegalStateException("boom");
                }));

        assertThat(result.quotes()).isEmpty();
        assertThat(result.respondedProviders()).isEmpty();
        assertThat(result.timedOutOrFailedProviders())
                .extracting(ProviderFailure::provider, ProviderFailure::reason)
                .containsExactly(tuple("A", ERROR), tuple("B", TIMEOUT), tuple("C", ERROR));
    }

    @Test
    void oneProviderThrows_keepsTheOthers() {
        var result = scatter(GENEROUS,
                provider("A", () -> List.of(quote("A", "100"))),
                provider("BAD", () -> {
                    throw new IllegalStateException("boom");
                }));

        assertThat(result.quotes()).extracting(Quote::provider).containsExactly("A");
        assertThat(result.timedOutOrFailedProviders())
                .containsExactly(new ProviderFailure("BAD", ERROR, "boom"));
    }

    @Test
    void emptyReplyCountsAsResponded_andUnpricedQuotesAreDropped() {
        var result = scatter(GENEROUS,
                provider("EMPTY", List::of),
                provider("PARTIAL", () -> List.of(quote("PARTIAL", null), quote("PARTIAL", "80"))));

        assertThat(result.quotes()).extracting(q -> q.price().intValue()).containsExactly(80);
        assertThat(result.respondedProviders()).containsExactly("EMPTY", "PARTIAL");
        assertThat(result.timedOutOrFailedProviders()).isEmpty();
    }

    /** Each call waits until all three are running, so this can only pass if they truly overlap. */
    @Test
    void callsRunConcurrently() {
        var allRunning = new CyclicBarrier(3);
        Call meetTheOthers = () -> {
            allRunning.await(3, TimeUnit.SECONDS);
            return List.of();
        };

        var result = scatter(GENEROUS, provider("A", meetTheOthers), provider("B", meetTheOthers),
                provider("C", meetTheOthers));

        assertThat(result.respondedProviders()).containsExactly("A", "B", "C");
    }

    @Test
    void fullPool_reportsProviderAsRejected() {
        usePool(new ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS, new SynchronousQueue<>()));

        var result = scatter(GENEROUS,
                provider("A", () -> {
                    Thread.sleep(300);
                    return List.of(quote("A", "100"));
                }),
                provider("B", () -> List.of(quote("B", "50"))));

        assertThat(result.respondedProviders()).containsExactly("A");
        assertThat(result.timedOutOrFailedProviders())
                .extracting(ProviderFailure::provider, ProviderFailure::reason)
                .containsExactly(tuple("B", REJECTED));
    }

    @Test
    void callStillQueuedAtTheDeadline_isNeverMade() throws InterruptedException {
        usePool(Executors.newFixedThreadPool(1));
        var callsToB = new AtomicInteger();

        var result = scatter(Duration.ofMillis(100),
                provider("A", () -> {
                    Thread.sleep(400);
                    return List.of();
                }),
                provider("B", () -> {
                    callsToB.incrementAndGet();
                    return List.of();
                }));
        pool.shutdown();

        assertThat(pool.awaitTermination(3, TimeUnit.SECONDS)).isTrue();
        assertThat(callsToB).hasValue(0);
        assertThat(result.timedOutOrFailedProviders()).extracting(ProviderFailure::reason)
                .containsExactly(TIMEOUT, TIMEOUT);
    }

    @Test
    void sequential_callsOneAtATimeAndAlsoKeepsPartialResults() {
        var running = new AtomicInteger();
        var maxRunning = new AtomicInteger();
        Call tracked = () -> {
            maxRunning.accumulateAndGet(running.incrementAndGet(), Math::max);
            Thread.sleep(50);
            running.decrementAndGet();
            return List.of(quote("ok", "100"));
        };

        var result = new ScatterGatherService(
                List.of(provider("A", tracked), provider("BAD", () -> {
                    throw new IllegalStateException("boom");
                }), provider("C", tracked)), pool)
                .sequential("CAI", "DXB", GENEROUS);

        assertThat(maxRunning).hasValue(1);
        assertThat(result.quotes()).hasSize(2);
        assertThat(result.respondedProviders()).containsExactly("A", "C");
        assertThat(result.timedOutOrFailedProviders()).extracting(ProviderFailure::provider).containsExactly("BAD");
    }

    // --- helpers ---

    private AggregatedQuotes scatter(Duration timeout, QuoteProvider... providers) {
        return new ScatterGatherService(List.of(providers), pool).scatterGather("CAI", "DXB", timeout);
    }

    private void usePool(ExecutorService replacement) {
        pool.shutdownNow();
        pool = replacement;
    }

    private interface Call {
        List<Quote> run() throws Exception;
    }

    private static QuoteProvider provider(String name, Call call) {
        return new QuoteProvider() {
            @Override
            public String name() {
                return name;
            }

            @Override
            public List<Quote> fetch(String origin, String destination, Duration timeout) {
                try {
                    return call.run();
                } catch (RuntimeException e) {
                    throw e;
                } catch (Exception e) {
                    throw new IllegalStateException(e);
                }
            }
        };
    }

    private static Quote quote(String provider, String price) {
        return new Quote(provider, provider + "1", "CAI", "DXB", price == null ? null : new BigDecimal(price), "USD");
    }
}
