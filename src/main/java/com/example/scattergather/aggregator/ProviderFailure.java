package com.example.scattergather.aggregator;

public record ProviderFailure(String provider, Reason reason, String message) {

    public enum Reason {
        /** No answer before the deadline. */
        TIMEOUT,
        /** The provider answered with an error, or could not be reached. */
        ERROR,
        /** Never called: our own thread pool and its queue were full. */
        REJECTED
    }
}
