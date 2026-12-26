package com.example.scattergather.aggregator;

import java.time.Duration;
import java.util.List;
import java.util.concurrent.TimeoutException;

/** One downstream source of quotes. */
public interface QuoteProvider {

    String name();

    /**
     * Blocks until the provider answers.
     *
     * @param timeout how long the call may take; implementations should give up (and free the thread) after it
     * @throws TimeoutException if the provider did not answer in time
     */
    List<Quote> fetch(String origin, String destination, Duration timeout) throws TimeoutException;
}
