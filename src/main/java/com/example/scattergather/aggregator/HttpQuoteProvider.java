package com.example.scattergather.aggregator;

import java.math.BigDecimal;
import java.net.http.HttpClient;
import java.net.http.HttpTimeoutException;
import java.time.Duration;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeoutException;

import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

/** Calls a provider over HTTP. */
class HttpQuoteProvider implements QuoteProvider {

    private final String name;
    private final HttpClient httpClient;
    private final RestClient restClient;

    HttpQuoteProvider(String name, String url, HttpClient httpClient) {
        this.name = name;
        this.httpClient = httpClient;
        this.restClient = RestClient.create(url);
    }

    @Override
    public String name() {
        return name;
    }

    @Override
    public List<Quote> fetch(String origin, String destination, Duration timeout) throws TimeoutException {
        // The time left differs per request, so each call gets its own factory. Connections stay pooled in httpClient.
        var requestFactory = new JdkClientHttpRequestFactory(httpClient);
        requestFactory.setReadTimeout(timeout);

        try {
            RemoteQuote[] body = restClient.mutate().requestFactory(requestFactory).build()
                    .get()
                    .uri("/quotes?origin={origin}&destination={destination}", origin, destination)
                    .retrieve()
                    .body(RemoteQuote[].class);
            if (body == null) {
                return List.of();
            }
            return Arrays.stream(body)
                    .map(q -> new Quote(name, q.flightNumber(), origin, destination, q.price(), q.currency()))
                    .toList();
        } catch (RestClientResponseException e) {
            throw new IllegalStateException("HTTP " + e.getStatusCode().value(), e);
        } catch (RestClientException e) {
            if (isTimeout(e)) {
                throw new TimeoutException(name + " did not answer within " + timeout.toMillis() + " ms");
            }
            throw e;
        }
    }

    private static boolean isTimeout(Throwable error) {
        for (Throwable t = error; t != null; t = t.getCause()) {
            if (t instanceof HttpTimeoutException) {
                return true;
            }
        }
        return false;
    }

    /** What a provider sends. {@code price} may be missing. */
    private record RemoteQuote(String flightNumber, BigDecimal price, String currency) {
    }
}
