package com.example.scattergather.aggregator;

import java.util.List;

public record AggregatedQuotes(List<Quote> quotes,
                               List<String> respondedProviders,
                               List<ProviderFailure> timedOutOrFailedProviders,
                               long elapsedMs) {
}
