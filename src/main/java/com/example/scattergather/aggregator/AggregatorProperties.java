package com.example.scattergather.aggregator;

import java.util.List;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties("aggregator")
record AggregatorProperties(int poolSize, int queueCapacity, List<Endpoint> providers) {

    record Endpoint(String name, String url) {
    }
}
