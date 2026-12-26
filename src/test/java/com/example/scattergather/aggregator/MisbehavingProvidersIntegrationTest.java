package com.example.scattergather.aggregator;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.util.TestSocketUtils;

/** Real HTTP again, but A answers with nothing, B with HTTP 500, and C with one unpriced quote. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.DEFINED_PORT, properties = {
        "simulated.providers.airline-a.empty-rate=1",
        "simulated.providers.airline-b.failure-rate=1",
        "simulated.providers.airline-c.partial-rate=1"})
class MisbehavingProvidersIntegrationTest {

    @DynamicPropertySource
    static void freePort(DynamicPropertyRegistry registry) {
        int port = TestSocketUtils.findAvailableTcpPort();
        registry.add("server.port", () -> port);
    }

    @Autowired
    TestRestTemplate http;

    @Test
    void emptyFailedAndPartialRepliesAreAllHandled() {
        var result = http.getForObject(
                "/api/quotes?origin=CAI&destination=DXB&timeoutMs=8000", AggregatedQuotes.class);

        assertThat(result.respondedProviders()).containsExactly("AirlineA", "AirlineC");
        assertThat(result.timedOutOrFailedProviders())
                .containsExactly(new ProviderFailure("AirlineB", ProviderFailure.Reason.ERROR, "HTTP 500"));
        assertThat(result.quotes()).extracting(Quote::flightNumber).containsExactly("C101");
    }
}
