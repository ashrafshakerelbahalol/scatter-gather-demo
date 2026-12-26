package com.example.scattergather.providers;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.Map;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

@ConfigurationProperties("simulated")
record ProviderProperties(Map<String, Behaviour> providers) {

    /**
     * How a fake provider behaves. Rates go from 0.0 (never) to 1.0 (always).
     *
     * @param latency     fixed delay before answering
     * @param jitter      extra random delay, from zero up to this value
     * @param failureRate how often it answers with HTTP 500
     * @param emptyRate   how often it answers with no quotes
     * @param partialRate how often one of its quotes has no price
     */
    record Behaviour(@DefaultValue("0ms") Duration latency,
                     @DefaultValue("0ms") Duration jitter,
                     @DefaultValue("0") double failureRate,
                     @DefaultValue("0") double emptyRate,
                     @DefaultValue("0") double partialRate,
                     @DefaultValue("100") BigDecimal basePrice) {
    }
}
