package com.example.scattergather.aggregator;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import java.time.Duration;
import java.util.List;
import java.util.concurrent.TimeoutException;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.http.RequestEntity;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.util.TestSocketUtils;

/** The whole app with real HTTP. C is far slower than A and B so a cold JVM cannot blur the scenarios. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.DEFINED_PORT, properties = {
        "simulated.providers.airline-a.latency=100ms",
        "simulated.providers.airline-b.latency=150ms",
        "simulated.providers.airline-c.latency=2500ms"})
class QuoteApiIntegrationTest {

    /** The provider URLs contain the port, so it must be known before startup; RANDOM_PORT would be too late. */
    @DynamicPropertySource
    static void freePort(DynamicPropertyRegistry registry) {
        int port = TestSocketUtils.findAvailableTcpPort();
        registry.add("server.port", () -> port);
    }

    @Autowired
    TestRestTemplate http;

    @Test
    void allProvidersSucceed() {
        var result = quotes(8_000);

        assertThat(result.respondedProviders()).containsExactly("AirlineA", "AirlineB", "AirlineC");
        assertThat(result.timedOutOrFailedProviders()).isEmpty();
        assertThat(result.quotes()).hasSize(6).isSortedAccordingTo((a, b) -> a.price().compareTo(b.price()));
    }

    @Test
    void slowProviderIsLeftOut() {
        var result = quotes(1_500);

        assertThat(result.respondedProviders()).containsExactly("AirlineA", "AirlineB");
        assertThat(result.timedOutOrFailedProviders())
                .extracting(ProviderFailure::provider, ProviderFailure::reason)
                .containsExactly(tuple("AirlineC", ProviderFailure.Reason.TIMEOUT));
        assertThat(result.quotes()).hasSize(4);
        assertThat(result.elapsedMs()).isLessThan(2_400);
    }

    @Test
    void everyProviderTimesOut_stillAnswers200WithEmptyQuotes() {
        var result = quotes(20);

        assertThat(result.quotes()).isEmpty();
        assertThat(result.respondedProviders()).isEmpty();
        assertThat(result.timedOutOrFailedProviders()).hasSize(3)
                .allMatch(failure -> failure.reason() == ProviderFailure.Reason.TIMEOUT);
    }

    @Test
    void comparisonShowsSequentialIsSlower() {
        var result = http.getForObject(
                "/api/quotes/compare-sequential?origin=CAI&destination=DXB&timeoutMs=8000", ComparisonResult.class);

        assertThat(result.sequential().quotes()).isEqualTo(result.scatterGather().quotes()).hasSize(6);
        assertThat(result.sequential().elapsedMs()).isGreaterThanOrEqualTo(2_700);
        assertThat(result.speedup()).isGreaterThan(1.0);
    }

    /** The HTTP call itself must give up, otherwise a timed-out provider would keep holding a pool thread. */
    @Test
    void httpCallGivesUpAtItsTimeout(@Autowired List<QuoteProvider> providers) {
        QuoteProvider slow = providers.get(2);
        long start = System.nanoTime();

        assertThatThrownBy(() -> slow.fetch("CAI", "DXB", Duration.ofMillis(200)))
                .isInstanceOf(TimeoutException.class);

        assertThat(Duration.ofNanos(System.nanoTime() - start)).isLessThan(Duration.ofMillis(1_800));
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "origin=CAIRO&destination=DXB",
            "origin=CAI",
            "origin=CAI&destination=DXB&timeoutMs=0",
            "origin=CAI&destination=DXB&timeoutMs=10001"})
    void badInputIs400(String query) {
        assertThat(http.getForEntity("/api/quotes?" + query, String.class).getStatusCode())
                .isEqualTo(HttpStatus.BAD_REQUEST);
    }

    /** The docs page is opened from disk or another port, so the browser needs permission to read the answers. */
    @ParameterizedTest
    @ValueSource(strings = {
            "/api/quotes?origin=CAI&destination=DXB&timeoutMs=20",
            "/providers/airline-a/quotes?origin=CAI&destination=DXB"})
    void docsPageMayCallTheApi(String url) {
        var request = RequestEntity.get(url).header("Origin", "http://localhost:8765").build();

        var response = http.exchange(request, String.class);

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(response.getHeaders().getAccessControlAllowOrigin()).isEqualTo("*");
    }

    private AggregatedQuotes quotes(int timeoutMs) {
        var response = http.getForEntity(
                "/api/quotes?origin=CAI&destination=DXB&timeoutMs=" + timeoutMs, AggregatedQuotes.class);
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
        return response.getBody();
    }
}
