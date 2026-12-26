package com.example.scattergather.aggregator;

/** @param speedup sequential time divided by scatter-gather time */
public record ComparisonResult(AggregatedQuotes sequential, AggregatedQuotes scatterGather, double speedup) {
}
